from __future__ import annotations

import argparse
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

import yaml

from src.adapters.github_adapter import GitHubAdapter
from src.adapters.kubernetes_adapter import KubernetesAdapter, KubernetesSettings
from src.adapters.kustomize_adapter import KustomizeAdapter
from src.adapters.prometheus_adapter import PrometheusAdapter, PrometheusSettings
from src.domain.models import DashboardReport, Policy, PolicyConfig, StrategyMode
from src.domain.scoring_service import score_breakdown_lines
from src.reporting.dashboard import write_dashboard_artifacts
from src.workflows.right_sizing_workflow import RightSizingWorkflow


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run right-sizing workflow")
    parser.add_argument("--policy", default="config/policy.yaml", help="Path to policy file")
    parser.add_argument(
        "--manifest-root",
        default="manifests/overlays",
        help="Root directory for kustomize overlays",
    )
    parser.add_argument(
        "--dashboard-dir",
        default="artifacts/dashboard",
        help="Output directory for dashboard artifacts",
    )
    parser.add_argument(
        "--prom-url",
        default=os.getenv("RS_PROM_URL", "http://localhost:9090"),
        help="Prometheus base URL",
    )
    parser.add_argument(
        "--prom-token",
        default=os.getenv("RS_PROM_BEARER_TOKEN"),
        help="Prometheus bearer token",
    )
    parser.add_argument(
        "--sample-days",
        default=14,
        type=int,
        help="Number of lookback days represented by metrics",
    )
    parser.add_argument(
        "--strategy",
        choices=["legacy", "krr-simple"],
        default="legacy",
        help="Recommendation strategy mode",
    )
    parser.add_argument(
        "--krr-cpu-min",
        type=int,
        default=10,
        help="Minimum CPU request in millicores for krr-simple mode",
    )
    parser.add_argument(
        "--krr-mem-min",
        type=int,
        default=100,
        help="Minimum memory request in MiB for krr-simple mode",
    )
    parser.add_argument(
        "--krr-memory-buffer-percent",
        type=int,
        default=15,
        help="Memory buffer percent for krr-simple mode",
    )
    parser.add_argument(
        "--krr-points-required",
        type=int,
        default=100,
        help="Minimum data points required for krr-simple mode",
    )
    parser.add_argument(
        "--krr-allow-hpa",
        action="store_true",
        help="Allow krr-simple recommendations when HPA is enabled",
    )
    parser.add_argument(
        "--kube-context",
        default=os.getenv("RS_KUBE_CONTEXT"),
        help="kubectl context to target; defaults to active context",
    )
    parser.add_argument(
        "--real-cluster",
        action="store_true",
        help="Use kubectl + Prometheus data from the target cluster",
    )
    parser.add_argument(
        "--write-patches",
        action="store_true",
        help="Write recommended patches into kustomize overlays",
    )
    parser.add_argument(
        "--open-pr",
        action="store_true",
        help="Create branch, commit changes, and open a GitHub PR",
    )
    parser.add_argument(
        "--base-branch",
        default="main",
        help="Target branch for opened PR",
    )
    parser.add_argument(
        "--reviewer",
        dest="reviewers",
        action="append",
        default=[],
        help="GitHub reviewer handle, can be repeated",
    )
    parser.add_argument(
        "--allowed-repo",
        dest="allowed_repos",
        action="append",
        default=[],
        help="Permitted GitHub repo URL for PR operations; can be repeated",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print results instead of creating PR",
    )
    return parser.parse_args()


def _load_policy(path: str) -> Policy:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Policy file must contain a YAML object.")
    return Policy.from_dict(cast(PolicyConfig, raw))


def _resolve_allowed_repos(cli_repos: list[str]) -> list[str]:
    env_repos = [
        part.strip()
        for part in os.getenv("RS_ALLOWED_REPOS", "").split(",")
        if part.strip()
    ]
    merged = [*cli_repos, *env_repos]
    return [repo for repo in merged if repo.strip()]


def main() -> None:
    args = _parse_args()
    strategy_mode = cast(StrategyMode, args.strategy)
    policy = _load_policy(args.policy)
    repo_path = Path.cwd()
    manifest_root = Path(args.manifest_root)
    dashboard_dir = Path(args.dashboard_dir)
    allowed_repos = _resolve_allowed_repos(args.allowed_repos)

    prometheus = PrometheusAdapter(
        PrometheusSettings(
            base_url=args.prom_url,
            bearer_token=args.prom_token,
            sample_days=args.sample_days,
            query_timeout_seconds=20,
        )
    )
    kubernetes = KubernetesAdapter(KubernetesSettings(context=args.kube_context))
    kustomize = KustomizeAdapter()
    github = GitHubAdapter()

    workflow = RightSizingWorkflow(
        policy=policy,
        kubernetes=kubernetes,
        prometheus=prometheus,
        kustomize=kustomize,
        github=github,
        strategy_mode=strategy_mode,
        cpu_min_millicores=args.krr_cpu_min,
        memory_min_mib=args.krr_mem_min,
        memory_buffer_percent=args.krr_memory_buffer_percent,
        points_required=args.krr_points_required,
        allow_hpa=args.krr_allow_hpa,
    )

    output = workflow.run(use_cluster=args.real_cluster)

    summary = {
        "total": len(output.recommendations),
        "changes": len(output.patches),
        "skipped": len([r for r in output.recommendations if not r.apply_change]),
    }

    print("Run summary:")
    print(json.dumps(summary, indent=2))
    print(
        "Strategy: "
        f"{output.strategy_mode}; "
        f"aggregate score={output.aggregate_score}/100 ({output.aggregate_grade})"
    )

    print("\nScore breakdown by deployment:")
    for key in sorted(output.scores.keys()):
        score = output.scores[key]
        print(
            f"- {key}: grade={score.grade}, "
            f"score={score.score}/100, confidence={score.confidence}"
        )
        for breakdown_line in score_breakdown_lines(score):
            print(f"  - {breakdown_line}")

    changed = [r for r in output.recommendations if r.apply_change]
    pr_url: str | None = None

    if args.write_patches and changed:
        for rec in changed:
            kustomize.write_patch_file(manifest_root=manifest_root, rec=rec)
        print(f"Wrote {len(changed)} patch files under {manifest_root}.")

    if args.dry_run:
        print("\nPR title:")
        print(output.pr_payload["title"])
        print("\nPR body:\n")
        print(output.pr_payload["body"])
        print("\nPatches:\n")
        print(json.dumps(output.patches, indent=2))
    if args.open_pr and not args.dry_run:
        if not args.write_patches:
            raise ValueError("--open-pr requires --write-patches to create file changes.")
        branch_suffix = datetime.now(UTC).strftime("%Y%m%d%H%M%S")
        branch_name = f"right-sizing/{branch_suffix}"
        pr_url = github.create_pull_request(
            repo_path=repo_path,
            branch_name=branch_name,
            base_branch=args.base_branch,
            title=output.pr_payload["title"],
            body=output.pr_payload["body"],
            reviewers=args.reviewers,
            allowed_repos=allowed_repos,
        )
        print(f"PR result: {pr_url}")

    report = DashboardReport(
        generated_at_utc=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        use_cluster=args.real_cluster,
        policy_path=args.policy,
        base_branch=args.base_branch,
        reviewers=args.reviewers,
        allowed_repos=allowed_repos,
        pr_url=pr_url,
        records=output.dashboard_records,
        strategy_mode=output.strategy_mode,
    )
    latest_html, history_html = write_dashboard_artifacts(report=report, output_dir=dashboard_dir)
    print(f"Dashboard latest: {latest_html}")
    print(f"Dashboard run: {history_html}")


if __name__ == "__main__":
    main()
