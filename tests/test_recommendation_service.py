from src.domain.models import DeploymentMetrics, Policy, ScoreResult
from src.domain.recommendation_service import recommend, recommend_krr_simple


def test_recommendation_respects_confidence_threshold() -> None:
    metrics = DeploymentMetrics(
        namespace="checkout",
        name="checkout-api",
        is_stateless=True,
        has_hpa=False,
        current_replicas=3,
        cpu_request_millicores=500,
        memory_request_mib=512,
        cpu_limit_millicores=750,
        memory_limit_mib=768,
        cpu_p95_millicores=200,
        memory_p95_mib=200,
        sample_days=3,
        cpu_variance=0.9,
        memory_variance=0.9,
    )
    score = ScoreResult(score=70, grade="C", confidence=0.4, rationale=["unstable"])
    policy = Policy(
        max_downsize_percent=20,
        min_confidence=0.6,
        exclude_namespaces=["kube-system"],
        exclude_name_patterns=["db"],
        stateless_only=True,
    )

    rec = recommend(metrics, score, policy)

    assert rec.apply_change is False
    assert "Confidence below policy threshold." in rec.rationale


def test_recommendation_caps_downsize_to_policy_limit() -> None:
    metrics = DeploymentMetrics(
        namespace="checkout",
        name="checkout-api",
        is_stateless=True,
        has_hpa=False,
        current_replicas=2,
        cpu_request_millicores=1000,
        memory_request_mib=1000,
        cpu_limit_millicores=1500,
        memory_limit_mib=1500,
        cpu_p95_millicores=100,
        memory_p95_mib=100,
        sample_days=14,
        cpu_variance=0.1,
        memory_variance=0.1,
    )
    score = ScoreResult(score=90, grade="A", confidence=0.9, rationale=["ok"])
    policy = Policy(
        max_downsize_percent=20,
        min_confidence=0.6,
        exclude_namespaces=["kube-system"],
        exclude_name_patterns=["db"],
        stateless_only=True,
    )

    rec = recommend(metrics, score, policy)

    assert rec.proposed_cpu_request_millicores == 800
    assert rec.proposed_memory_request_mib == 800


def test_krr_simple_uses_p95_and_memory_max_with_buffer() -> None:
    metrics = DeploymentMetrics(
        namespace="checkout",
        name="checkout-api",
        is_stateless=True,
        has_hpa=False,
        current_replicas=2,
        cpu_request_millicores=500,
        memory_request_mib=512,
        cpu_limit_millicores=750,
        memory_limit_mib=768,
        cpu_p95_millicores=280,
        memory_p95_mib=300,
        sample_days=14,
        cpu_variance=0.2,
        memory_variance=0.2,
        memory_max_mib=360,
    )
    policy = Policy(
        max_downsize_percent=20,
        min_confidence=0.6,
        exclude_namespaces=["kube-system"],
        exclude_name_patterns=["db"],
        stateless_only=True,
    )

    rec = recommend_krr_simple(metrics=metrics, policy=policy, memory_buffer_percent=15)

    assert rec.proposed_cpu_request_millicores == 280
    assert rec.proposed_memory_request_mib == 414
    assert rec.apply_change is True


def test_krr_simple_skips_when_hpa_present_by_default() -> None:
    metrics = DeploymentMetrics(
        namespace="payments",
        name="payments-api",
        is_stateless=True,
        has_hpa=True,
        current_replicas=2,
        cpu_request_millicores=500,
        memory_request_mib=512,
        cpu_limit_millicores=750,
        memory_limit_mib=768,
        cpu_p95_millicores=280,
        memory_p95_mib=300,
        sample_days=14,
        cpu_variance=0.2,
        memory_variance=0.2,
        memory_max_mib=360,
    )
    policy = Policy(
        max_downsize_percent=20,
        min_confidence=0.6,
        exclude_namespaces=["kube-system"],
        exclude_name_patterns=["db"],
        stateless_only=True,
    )

    rec = recommend_krr_simple(metrics=metrics, policy=policy)

    assert rec.apply_change is False
    assert "HPA detected; skipping krr-simple recommendation." in rec.rationale
