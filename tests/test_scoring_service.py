from src.domain.models import DeploymentMetrics
from src.domain.scoring_service import krr_aggregate_score, krr_severity, score_deployment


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

    assert result.score == 96
    assert result.grade == "A"
    assert result.confidence == 0.92
    assert result.cpu_utilization_ratio == 0.5
    assert result.memory_utilization_ratio == 0.5859
    assert result.waste_penalty == 0.0
    assert result.saturation_penalty == 0.0
    assert result.variance_penalty == 4.0
    assert result.total_penalty == 4.0
    assert "Usage variance reduces recommendation confidence." in result.rationale


def test_score_applies_waste_and_sample_day_penalties() -> None:
    metrics = DeploymentMetrics(
        namespace="payments",
        name="payments-api",
        is_stateless=True,
        has_hpa=False,
        current_replicas=2,
        cpu_request_millicores=1000,
        memory_request_mib=1000,
        cpu_limit_millicores=1500,
        memory_limit_mib=1500,
        cpu_p95_millicores=200,
        memory_p95_mib=200,
        sample_days=3,
        cpu_variance=0.1,
        memory_variance=0.1,
    )

    result = score_deployment(metrics)

    assert result.waste_penalty == 18.0
    assert result.saturation_penalty == 0.0
    assert result.variance_penalty == 2.0
    assert result.total_penalty == 20.0
    assert result.score == 80
    assert result.grade == "B"
    assert result.confidence == 0.66
    assert "Less than 7 days of data available." in result.rationale


def test_krr_severity_thresholds() -> None:
    assert krr_severity(500, 1000, 512, 512) == "CRITICAL"
    assert krr_severity(500, 760, 512, 512) == "WARNING"
    assert krr_severity(500, 610, 512, 512) == "OK"
    assert krr_severity(500, 520, 512, 520) == "GOOD"


def test_krr_aggregate_score_mapping() -> None:
    score, grade = krr_aggregate_score(["CRITICAL", "WARNING", "GOOD", "GOOD"])
    assert score == 57
    assert grade == "C"
