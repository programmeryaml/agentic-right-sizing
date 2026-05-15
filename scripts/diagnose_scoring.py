#!/usr/bin/env python3
"""
Prometheus scoring diagnostic tool.

Fetches raw Prometheus metric values for a deployment and re-computes the
score step-by-step so you can verify the CLI output by hand.

Usage:
    python3 scripts/diagnose_scoring.py \\
        --prom-url http://127.0.0.1:9090 \\
        --namespace rs-test-app \\
        --deployment api \\
        --cpu-request 500 \\
        --mem-request 512 \\
        [--sample-days 14] \\
        [--bearer-token TOKEN]

Requires: Prometheus port-forwarded to --prom-url (e.g. via kubectl port-forward).
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime, timedelta
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


def _query_scalar(prom_url: str, query: str, bearer_token: str | None, timeout: int) -> float:
    encoded = urlencode({"query": query})
    url = f"{prom_url.rstrip('/')}/api/v1/query?{encoded}"
    headers = {"Accept": "application/json"}
    if bearer_token:
        headers["Authorization"] = f"Bearer {bearer_token}"

    request = Request(url=url, headers=headers)
    try:
        with urlopen(request, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
    except (URLError, TimeoutError, OSError) as exc:
        raise SystemExit(f"[ERROR] Cannot reach Prometheus at {prom_url}: {exc}") from exc

    payload = json.loads(raw)
    if payload.get("status") != "success":
        return 0.0

    results = payload.get("data", {}).get("result", [])
    if not results:
        return 0.0

    value = results[0].get("value", [])
    if len(value) < 2:
        return 0.0
    return float(value[1])


def _build_queries(
    namespace: str,
    name: str,
    sample_days: int,
) -> dict[str, str]:
    pod_re = f"{name}-.*"
    end = datetime.now(UTC)
    start = end - timedelta(days=sample_days)
    start_rfc3339 = start.strftime("%Y-%m-%dT%H:%M:%SZ")
    end_rfc3339 = end.strftime("%Y-%m-%dT%H:%M:%SZ")

    cpu_series = (
        "sum(rate(container_cpu_usage_seconds_total{"
        f'namespace="{namespace}",pod=~"{pod_re}",container!="",image!=""'
        "}[5m]))"
    )
    mem_series = (
        "sum(container_memory_working_set_bytes{"
        f'namespace="{namespace}",pod=~"{pod_re}",container!="",image!=""'
        "})"
    )

    return {
        "cpu_p95": (
            "quantile_over_time(0.95, "
            f"({cpu_series})[{sample_days}d:1h]) * 1000"
        ),
        "memory_p95": (
            f"quantile_over_time(0.95, ({mem_series})[{sample_days}d:5m])"
            " / 1024 / 1024"
        ),
        "memory_max": (
            f"max_over_time(({mem_series})[{sample_days}d:5m])"
            " / 1024 / 1024"
        ),
        "cpu_variance": (
            f"stddev_over_time(({cpu_series})[{sample_days}d:1h])"
            " / clamp_min(avg_over_time("
            f"({cpu_series})[{sample_days}d:1h]), 0.001)"
        ),
        "memory_variance": (
            f"stddev_over_time(({mem_series})[{sample_days}d:5m])"
            f" / clamp_min(avg_over_time(({mem_series})[{sample_days}d:5m]), 1)"
        ),
        "_range": f"{start_rfc3339}/{end_rfc3339}",
    }


def _grade(score: int) -> str:
    if score >= 90:
        return "A"
    if score >= 80:
        return "B"
    if score >= 70:
        return "C"
    if score >= 60:
        return "D"
    return "F"


def _compute_score(
    cpu_request: int,
    mem_request: int,
    cpu_p95: int,
    mem_p95: int,
    cpu_var: float,
    mem_var: float,
    sample_days: int,
) -> None:
    cpu_util = cpu_p95 / max(cpu_request, 1)
    mem_util = mem_p95 / max(mem_request, 1)

    waste_penalty = 0.0
    saturation_penalty = 0.0
    rationale: list[str] = []

    if cpu_util < 0.5:
        cpu_waste = (0.5 - cpu_util) * 30
        waste_penalty += cpu_waste
        rationale.append(
            f"CPU over-provisioned: cpu_util={cpu_util:.4f} < 0.5, penalty +{cpu_waste:.2f}"
        )
    elif cpu_util > 1.0:
        cpu_sat = (cpu_util - 1.0) * 40
        saturation_penalty += cpu_sat
        rationale.append(f"CPU saturated: cpu_util={cpu_util:.4f} > 1.0, penalty +{cpu_sat:.2f}")

    if mem_util < 0.5:
        mem_waste = (0.5 - mem_util) * 30
        waste_penalty += mem_waste
        rationale.append(
            f"Memory over-provisioned: mem_util={mem_util:.4f} < 0.5, penalty +{mem_waste:.2f}"
        )
    elif mem_util > 1.0:
        mem_sat = (mem_util - 1.0) * 40
        saturation_penalty += mem_sat
        rationale.append(f"Memory saturated: mem_util={mem_util:.4f} > 1.0, penalty +{mem_sat:.2f}")

    raw_var_penalty = (cpu_var + mem_var) * 10
    variance_penalty = min(raw_var_penalty, 10.0)
    if raw_var_penalty > 10:
        rationale.append(f"Variance penalty capped: {raw_var_penalty:.2f} -> 10.0")
    elif variance_penalty > 0:
        rationale.append(
            f"Variance penalty: ({cpu_var:.3f}+{mem_var:.3f})*10 = {variance_penalty:.2f}"
        )

    confidence = 1.0
    if sample_days < 7:
        confidence -= 0.3
        rationale.append(f"Short sample: {sample_days} days < 7 → confidence -0.30")
    confidence -= min(cpu_var * 0.2, 0.2)
    confidence -= min(mem_var * 0.2, 0.2)
    confidence = max(0.0, min(1.0, confidence))

    total_penalty = waste_penalty + saturation_penalty + variance_penalty
    raw_score = 100 - total_penalty
    score = max(0, min(100, round(raw_score)))
    grade = _grade(score)

    sep = "─" * 60
    print(sep)
    print("STEP-BY-STEP SCORE COMPUTATION")
    print(sep)
    print(f"  cpu_request     = {cpu_request}m")
    print(f"  cpu_p95         = {cpu_p95}m")
    print(f"  cpu_util        = {cpu_p95}/{cpu_request} = {cpu_util:.4f}")
    print()
    print(f"  mem_request     = {mem_request}MiB")
    print(f"  mem_p95         = {mem_p95}MiB")
    print(f"  mem_util        = {mem_p95}/{mem_request} = {mem_util:.4f}")
    print()
    print(f"  cpu_variance    = {cpu_var:.4f}")
    print(f"  mem_variance    = {mem_var:.4f}")
    print(f"  sample_days     = {sample_days}")
    print()
    print("PENALTIES")
    for line in rationale:
        print(f"  → {line}")
    if not rationale:
        print("  → None (resource sizing is balanced)")
    print()
    print(f"  waste_penalty       = {waste_penalty:.4f}")
    print(f"  saturation_penalty  = {saturation_penalty:.4f}")
    print(f"  variance_penalty    = {variance_penalty:.4f}")
    print(f"  total_penalty       = {total_penalty:.4f}")
    print()
    print(f"  formula: score = clamp(round(100 - {total_penalty:.4f}), 0, 100)")
    print(f"         = clamp(round({raw_score:.4f}), 0, 100)")
    print(f"         = {score}")
    print()
    print("  grade thresholds: A>=90, B>=80, C>=70, D>=60, F<60")
    print(f"  FINAL SCORE = {score}/100   GRADE = {grade}   CONFIDENCE = {confidence:.2f}")
    print(sep)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Diagnose scoring for a real Kubernetes deployment via Prometheus.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--prom-url", default="http://127.0.0.1:9090", help="Prometheus base URL")
    parser.add_argument("--namespace", required=True, help="Kubernetes namespace")
    parser.add_argument("--deployment", required=True, help="Deployment name")
    parser.add_argument(
        "--cpu-request", type=int, required=True,
        help="Current CPU request in millicores (e.g. 500 for 500m)"
    )
    parser.add_argument(
        "--mem-request", type=int, required=True,
        help="Current memory request in MiB (e.g. 512 for 512Mi)"
    )
    parser.add_argument("--sample-days", type=int, default=14, help="Lookback window in days")
    parser.add_argument("--bearer-token", default=None, help="Bearer token for Prometheus auth")
    parser.add_argument("--timeout", type=int, default=20, help="Query timeout in seconds")
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    queries = _build_queries(args.namespace, args.deployment, args.sample_days)

    print(f"Querying Prometheus at {args.prom_url}")
    print(f"Deployment: {args.namespace}/{args.deployment}  (window: {args.sample_days}d)")
    print(f"Range: {queries['_range']}")
    print()

    def q(key: str) -> float:
        val = _query_scalar(args.prom_url, queries[key], args.bearer_token, args.timeout)
        return val

    print("RAW PROMETHEUS VALUES")
    cpu_p95_raw = q("cpu_p95")
    mem_p95_raw = q("memory_p95")
    mem_max_raw = q("memory_max")
    cpu_var_raw = q("cpu_variance")
    mem_var_raw = q("memory_variance")

    cpu_p95 = max(1, round(cpu_p95_raw))
    mem_p95 = max(1, round(mem_p95_raw))
    mem_max = max(mem_p95, round(mem_max_raw))
    cpu_var = max(0.0, cpu_var_raw)
    mem_var = max(0.0, mem_var_raw)

    print(f"  cpu_p95 (raw)      = {cpu_p95_raw:.4f}m  → used: {cpu_p95}m")
    print(f"  memory_p95 (raw)   = {mem_p95_raw:.4f}MiB → used: {mem_p95}MiB")
    print(
        f"  memory_max (raw)   = {mem_max_raw:.4f}MiB → used: {mem_max}MiB"
        "  [for krr-simple mode]"
    )
    print(f"  cpu_variance (raw) = {cpu_var_raw:.4f}    → used: {cpu_var:.4f}")
    print(f"  mem_variance (raw) = {mem_var_raw:.4f}    → used: {mem_var:.4f}")

    if cpu_p95 <= 1 and mem_p95 <= 1:
        print()
        print("[WARNING] Both cpu_p95 and memory_p95 returned 0 or 1.")
        print("  This usually means Prometheus has no data for this deployment yet.")
        print("  Wait for at least one scrape interval (default 15s–1m) after deploying.")
        sys.exit(1)

    print()
    _compute_score(
        cpu_request=args.cpu_request,
        mem_request=args.mem_request,
        cpu_p95=cpu_p95,
        mem_p95=mem_p95,
        cpu_var=cpu_var,
        mem_var=mem_var,
        sample_days=args.sample_days,
    )


if __name__ == "__main__":
    main()
