import yaml

from src.adapters.github_adapter import GitHubAdapter
from src.adapters.kubernetes_adapter import KubernetesAdapter, KubernetesSettings
from src.adapters.kustomize_adapter import KustomizeAdapter
from src.adapters.prometheus_adapter import PrometheusAdapter, PrometheusSettings
from src.domain.models import Policy
from src.workflows.right_sizing_workflow import RightSizingWorkflow


def test_workflow_generates_pr_payload() -> None:
    raw_policy = {
        "max_downsize_percent": 20,
        "min_confidence": 0.6,
        "exclude_namespaces": ["kube-system", "ingress"],
        "exclude_name_patterns": ["db", "postgres"],
        "stateless_only": True,
    }
    policy = Policy.from_dict(raw_policy)

    workflow = RightSizingWorkflow(
        policy=policy,
        kubernetes=KubernetesAdapter(KubernetesSettings(context=None)),
        prometheus=PrometheusAdapter(
            PrometheusSettings(
                base_url="http://localhost:9090",
                bearer_token=None,
                sample_days=14,
                query_timeout_seconds=20,
            )
        ),
        kustomize=KustomizeAdapter(),
        github=GitHubAdapter(),
    )

    output = workflow.run(use_cluster=False)

    assert len(output.recommendations) >= 1
    assert "title" in output.pr_payload
    assert "body" in output.pr_payload
    assert isinstance(output.patches, list)
    assert "Score Breakdown:" in output.pr_payload["body"]
    assert len(output.dashboard_records) >= 1
    assert output.dashboard_records[0].total_penalty >= 0
    assert output.dashboard_records[0].cpu_utilization_ratio >= 0
    assert output.strategy_mode == "legacy"


def test_workflow_supports_krr_simple_strategy() -> None:
    raw_policy = {
        "max_downsize_percent": 20,
        "min_confidence": 0.6,
        "exclude_namespaces": ["kube-system", "ingress"],
        "exclude_name_patterns": ["db", "postgres"],
        "stateless_only": True,
    }
    policy = Policy.from_dict(raw_policy)

    workflow = RightSizingWorkflow(
        policy=policy,
        kubernetes=KubernetesAdapter(KubernetesSettings(context=None)),
        prometheus=PrometheusAdapter(
            PrometheusSettings(
                base_url="http://localhost:9090",
                bearer_token=None,
                sample_days=14,
                query_timeout_seconds=20,
            )
        ),
        kustomize=KustomizeAdapter(),
        github=GitHubAdapter(),
        strategy_mode="krr-simple",
    )

    output = workflow.run(use_cluster=False)

    assert output.strategy_mode == "krr-simple"
    assert output.aggregate_score >= 0
    assert output.aggregate_grade in {"A", "B", "C", "D", "F"}
    assert "Strategy: krr-simple" in output.pr_payload["body"]


def test_policy_yaml_matches_model_shape() -> None:
    with open("config/policy.yaml", encoding="utf-8") as f:
        raw = yaml.safe_load(f)

    policy = Policy.from_dict(raw)
    assert policy.max_downsize_percent == 20
