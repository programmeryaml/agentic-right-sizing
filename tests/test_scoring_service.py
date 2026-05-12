from src.domain.models import DeploymentMetrics
from src.domain.scoring_service import score_deployment


def test_score_returns_grade_and_confidence() -> None:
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
        cpu_p95_millicores=250,
        memory_p95_mib=300,
        sample_days=14,
        cpu_variance=0.2,
        memory_variance=0.2,
    )

    result = score_deployment(metrics)

    assert 0 <= result.score <= 100
    assert result.grade in {"A", "B", "C", "D", "F"}
    assert 0.0 <= result.confidence <= 1.0
    assert len(result.rationale) >= 1
