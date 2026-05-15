from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from src.domain.models import ClusterDeployment, DeploymentMetrics


@dataclass(frozen=True)
class PrometheusSettings:
    base_url: str
    bearer_token: str | None
    sample_days: int
    query_timeout_seconds: int


class PrometheusAdapter:
    """Fetches historical usage metrics from Prometheus for deployments."""

    def __init__(self, settings: PrometheusSettings) -> None:
        self.settings = settings

    def _query_scalar(self, query: str) -> float:
        encoded = urlencode({"query": query})
        url = f"{self.settings.base_url.rstrip('/')}/api/v1/query?{encoded}"
        headers = {"Accept": "application/json"}
        if self.settings.bearer_token:
            headers["Authorization"] = f"Bearer {self.settings.bearer_token}"

        request = Request(url=url, headers=headers)
        with urlopen(request, timeout=self.settings.query_timeout_seconds) as response:
            raw = response.read().decode("utf-8")
        payload = json.loads(raw)

        status = payload.get("status")
        if status != "success":
            raise ValueError(f"Prometheus query failed: {query}")

        data = payload.get("data")
        if not isinstance(data, dict):
            return 0.0
        results = data.get("result")
        if not isinstance(results, list) or not results:
            return 0.0

        first = results[0]
        if not isinstance(first, dict):
            return 0.0
        value = first.get("value")
        if not isinstance(value, list) or len(value) < 2:
            return 0.0

        raw_value = value[1]
        if isinstance(raw_value, str):
            return float(raw_value)
        if isinstance(raw_value, (int, float)):
            return float(raw_value)
        return 0.0

    @staticmethod
    def _pod_regex(name: str) -> str:
        return f"{name}-.*"

    def _build_queries(self, deployment: ClusterDeployment) -> dict[str, str]:
        namespace = deployment.namespace
        pod_re = self._pod_regex(deployment.name)
        end = datetime.now(UTC)
        start = end - timedelta(days=self.settings.sample_days)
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
                f"({cpu_series})[{self.settings.sample_days}d:1h]) * 1000"
            ),
            "memory_p95": (
                f"quantile_over_time(0.95, ({mem_series})[{self.settings.sample_days}d:5m])"
                " / 1024 / 1024"
            ),
            "memory_max": (
                f"max_over_time(({mem_series})[{self.settings.sample_days}d:5m])"
                " / 1024 / 1024"
            ),
            "cpu_variance": (
                f"stddev_over_time(({cpu_series})[{self.settings.sample_days}d:1h])"
                " / clamp_min(avg_over_time("
                f"({cpu_series})[{self.settings.sample_days}d:1h]), 0.001)"
            ),
            "memory_variance": (
                f"stddev_over_time(({mem_series})[{self.settings.sample_days}d:5m])"
                f" / clamp_min(avg_over_time(({mem_series})[{self.settings.sample_days}d:5m]), 1)"
            ),
            "sample_days": (
                "((time() - timestamp(max_over_time(up"
                f'{{namespace="{namespace}"}}[1h]))) / 86400)'
            ),
            "range_hint": f"{start_rfc3339}/{end_rfc3339}",
        }

    def build_metrics(self, deployments: list[ClusterDeployment]) -> list[DeploymentMetrics]:
        metrics: list[DeploymentMetrics] = []
        for item in deployments:
            queries = self._build_queries(item)

            try:
                cpu_p95 = max(1, round(self._query_scalar(queries["cpu_p95"])))
                memory_p95 = max(1, round(self._query_scalar(queries["memory_p95"])))
                memory_max = max(memory_p95, round(self._query_scalar(queries["memory_max"])))
                cpu_var = max(0.0, self._query_scalar(queries["cpu_variance"]))
                mem_var = max(0.0, self._query_scalar(queries["memory_variance"]))
            except (URLError, TimeoutError, ValueError, OSError):
                # Preserve safety by skipping speculative downsizing when data is unavailable.
                cpu_p95 = item.cpu_request_millicores
                memory_p95 = item.memory_request_mib
                memory_max = item.memory_request_mib
                cpu_var = 1.0
                mem_var = 1.0

            metrics.append(
                DeploymentMetrics(
                    namespace=item.namespace,
                    name=item.name,
                    is_stateless=item.is_stateless,
                    has_hpa=item.has_hpa,
                    current_replicas=item.current_replicas,
                    cpu_request_millicores=item.cpu_request_millicores,
                    memory_request_mib=item.memory_request_mib,
                    cpu_limit_millicores=item.cpu_limit_millicores,
                    memory_limit_mib=item.memory_limit_mib,
                    cpu_p95_millicores=cpu_p95,
                    memory_p95_mib=memory_p95,
                    sample_days=self.settings.sample_days,
                    cpu_variance=cpu_var,
                    memory_variance=mem_var,
                    memory_max_mib=memory_max,
                )
            )

        return metrics

    def fixture_metrics(self) -> list[DeploymentMetrics]:
        return [
            DeploymentMetrics(
                namespace="checkout",
                name="checkout-api",
                is_stateless=True,
                has_hpa=False,
                current_replicas=3,
                cpu_request_millicores=500,
                memory_request_mib=512,
                cpu_limit_millicores=750,
                memory_limit_mib=768,
                cpu_p95_millicores=280,
                memory_p95_mib=310,
                sample_days=self.settings.sample_days,
                cpu_variance=0.25,
                memory_variance=0.20,
                memory_max_mib=360,
            ),
            DeploymentMetrics(
                namespace="payments",
                name="payments-api",
                is_stateless=True,
                has_hpa=True,
                current_replicas=4,
                cpu_request_millicores=400,
                memory_request_mib=512,
                cpu_limit_millicores=600,
                memory_limit_mib=768,
                cpu_p95_millicores=460,
                memory_p95_mib=540,
                sample_days=self.settings.sample_days,
                cpu_variance=0.18,
                memory_variance=0.22,
                memory_max_mib=620,
            ),
            DeploymentMetrics(
                namespace="kube-system",
                name="cluster-dns",
                is_stateless=True,
                has_hpa=False,
                current_replicas=2,
                cpu_request_millicores=150,
                memory_request_mib=200,
                cpu_limit_millicores=300,
                memory_limit_mib=300,
                cpu_p95_millicores=120,
                memory_p95_mib=160,
                sample_days=self.settings.sample_days,
                cpu_variance=0.1,
                memory_variance=0.1,
                memory_max_mib=180,
            ),
        ]

