"""
Boundary and grade-band tests for the scoring formula.

These tests prove the formula math is correct for every grade band before
touching real cluster infrastructure. They are fully offline and run in < 1s.

Formula (from src/domain/scoring_service.py):
    cpu_util = cpu_p95 / cpu_request
    mem_util = mem_p95 / mem_request
    waste_penalty     += (0.5 - util) * 30  if util < 0.5
    saturation_penalty += (util - 1.0) * 40  if util > 1.0
    variance_penalty   = min((cpu_var + mem_var) * 10, 10)
    total_penalty      = waste + saturation + variance
    score              = clamp(round(100 - total_penalty), 0, 100)
    grade              = A>=90, B>=80, C>=70, D>=60, F<60
"""
from __future__ import annotations

import pytest

from src.domain.models import DeploymentMetrics
from src.domain.scoring_service import score_deployment


def _metrics(
    *,
    cpu_request: int = 500,
    mem_request: int = 512,
    cpu_p95: int,
    mem_p95: int,
    cpu_var: float = 0.0,
    mem_var: float = 0.0,
    sample_days: int = 14,
) -> DeploymentMetrics:
    return DeploymentMetrics(
        namespace="test",
        name="test-app",
        is_stateless=True,
        has_hpa=False,
        current_replicas=2,
        cpu_request_millicores=cpu_request,
        memory_request_mib=mem_request,
        cpu_limit_millicores=cpu_request * 2,
        memory_limit_mib=mem_request * 2,
        cpu_p95_millicores=cpu_p95,
        memory_p95_mib=mem_p95,
        sample_days=sample_days,
        cpu_variance=cpu_var,
        memory_variance=mem_var,
    )


# ---------------------------------------------------------------------------
# Grade-band coverage
# ---------------------------------------------------------------------------


def test_grade_a_balanced_utilization() -> None:
    """Request sized to ~90% of P95 → no waste/saturation, minimal variance → A."""
    # cpu_util = 450/500 = 0.90, mem_util = 460/512 = 0.898, variance = 0
    # total_penalty = 0 → score = 100 → A
    result = score_deployment(_metrics(cpu_p95=450, mem_p95=460, cpu_var=0.0, mem_var=0.0))
    assert result.grade == "A"
    assert result.score >= 90
    assert result.waste_penalty == 0.0
    assert result.saturation_penalty == 0.0


def test_grade_a_with_low_variance() -> None:
    """Balanced util + small variance still stays A."""
    # cpu_util = 0.85, mem_util = 0.85 → no penalties
    # variance_penalty = (0.1 + 0.1) * 10 = 2.0
    # score = 98 → A
    result = score_deployment(_metrics(cpu_p95=425, mem_p95=435, cpu_var=0.1, mem_var=0.1))
    assert result.grade == "A"
    assert result.score >= 90
    assert result.variance_penalty == 2.0


def test_grade_b_cpu_waste_only() -> None:
    """Light CPU waste, healthy memory → B.
    cpu_util = 150/500 = 0.30 → waste = (0.5-0.30)*30 = 6.0
    mem_util = 435/512 = 0.849 → 0
    variance = 0
    total = 6 → score = 94 → A
    Need heavier waste for B; use cpu_util=0.30 + mem_util=0.30:
    waste = 6+6 = 12 → score = 88 → B
    """
    result = score_deployment(
        _metrics(cpu_p95=150, mem_p95=154, cpu_var=0.0, mem_var=0.0)  # both ~0.30
    )
    assert result.grade == "B"
    assert 80 <= result.score <= 89
    assert result.waste_penalty > 0


def test_grade_c_heavy_waste_both_dimensions() -> None:
    """Heavy CPU + memory waste → C.
    cpu_util = 50/500 = 0.10 → waste = (0.5-0.10)*30 = 12.0
    mem_util = 51/512 ≈ 0.10 → waste = 12.0
    total = 24 → score = 76 → C
    """
    result = score_deployment(_metrics(cpu_p95=50, mem_p95=51, cpu_var=0.0, mem_var=0.0))
    assert result.grade == "C"
    assert 70 <= result.score <= 79
    assert result.waste_penalty >= 20.0


def test_grade_d_cpu_saturation() -> None:
    """CPU request significantly below P95 → D.
    cpu_util = 900/500 = 1.80 → saturation = (1.80-1.0)*40 = 32.0
    mem_util = 460/512 = 0.898 → 0
    total = 32 → score = 68 → D
    """
    result = score_deployment(_metrics(cpu_p95=900, mem_p95=460, cpu_var=0.0, mem_var=0.0))
    assert result.grade == "D"
    assert 60 <= result.score <= 69
    assert result.saturation_penalty > 0


def test_grade_f_both_saturated_with_variance() -> None:
    """Extreme saturation on CPU and memory with high variance → F.
    cpu_util = 1000/500 = 2.0 → saturation = 1.0*40 = 40
    mem_util = 768/512 = 1.50 → saturation = 0.5*40 = 20
    variance = min((0.5+0.5)*10, 10) = 10
    total = 70 → score = max(0, 30) = 30 → F
    """
    result = score_deployment(
        _metrics(cpu_p95=1000, mem_p95=768, cpu_var=0.5, mem_var=0.5)
    )
    assert result.grade == "F"
    assert result.score < 60
    assert result.saturation_penalty > 0


# ---------------------------------------------------------------------------
# Boundary conditions
# ---------------------------------------------------------------------------


def test_boundary_cpu_util_exactly_half_no_waste_penalty() -> None:
    """cpu_util = exactly 0.5 must NOT trigger waste penalty (condition is strict <)."""
    # cpu_p95 = 250, cpu_request = 500 → util = 0.5 exactly
    result = score_deployment(_metrics(cpu_p95=250, mem_p95=460, cpu_var=0.0, mem_var=0.0))
    assert result.cpu_utilization_ratio == 0.5
    assert result.waste_penalty == 0.0


def test_boundary_mem_util_exactly_half_no_waste_penalty() -> None:
    """mem_util = exactly 0.5 must NOT trigger waste penalty."""
    # mem_p95 = 256, mem_request = 512 → util = 0.5 exactly
    result = score_deployment(_metrics(cpu_p95=450, mem_p95=256, cpu_var=0.0, mem_var=0.0))
    assert result.memory_utilization_ratio == 0.5
    assert result.waste_penalty == 0.0


def test_boundary_cpu_util_exactly_one_no_saturation_penalty() -> None:
    """cpu_util = exactly 1.0 must NOT trigger saturation penalty (condition is strict >)."""
    # cpu_p95 = 500, cpu_request = 500 → util = 1.0 exactly
    result = score_deployment(_metrics(cpu_p95=500, mem_p95=460, cpu_var=0.0, mem_var=0.0))
    assert result.cpu_utilization_ratio == 1.0
    assert result.saturation_penalty == 0.0


def test_boundary_mem_util_exactly_one_no_saturation_penalty() -> None:
    """mem_util = exactly 1.0 must NOT trigger saturation penalty."""
    # mem_p95 = 512, mem_request = 512 → util = 1.0 exactly
    result = score_deployment(_metrics(cpu_p95=450, mem_p95=512, cpu_var=0.0, mem_var=0.0))
    assert result.memory_utilization_ratio == 1.0
    assert result.saturation_penalty == 0.0


def test_boundary_cpu_util_just_below_half_triggers_waste() -> None:
    """cpu_util = 0.49 (< 0.5) must trigger waste penalty."""
    # cpu_p95 = 245, cpu_request = 500 → util = 0.49
    result = score_deployment(_metrics(cpu_p95=245, mem_p95=460, cpu_var=0.0, mem_var=0.0))
    assert result.cpu_utilization_ratio < 0.5
    assert result.waste_penalty > 0.0


def test_boundary_cpu_util_just_above_one_triggers_saturation() -> None:
    """cpu_util = 1.01 (> 1.0) must trigger saturation penalty."""
    # cpu_p95 = 505, cpu_request = 500 → util = 1.01
    result = score_deployment(_metrics(cpu_p95=505, mem_p95=460, cpu_var=0.0, mem_var=0.0))
    assert result.cpu_utilization_ratio > 1.0
    assert result.saturation_penalty > 0.0


# ---------------------------------------------------------------------------
# Variance and confidence
# ---------------------------------------------------------------------------


def test_variance_penalty_capped_at_ten() -> None:
    """Variance penalty is capped at 10 regardless of how high variance is."""
    # Extremely high variance: cpu_var=2.0, mem_var=2.0
    # (2.0+2.0)*10 = 40 → capped at 10
    result = score_deployment(
        _metrics(cpu_p95=450, mem_p95=460, cpu_var=2.0, mem_var=2.0)
    )
    assert result.variance_penalty == 10.0


def test_short_sample_reduces_confidence() -> None:
    """sample_days < 7 reduces confidence by 0.3."""
    result = score_deployment(
        _metrics(cpu_p95=450, mem_p95=460, cpu_var=0.0, mem_var=0.0, sample_days=3)
    )
    assert result.confidence <= 0.7
    assert "Less than 7 days of data available." in result.rationale


def test_minimum_sample_days_confidence_with_variance() -> None:
    """Short sample + variance should reduce confidence further below 0.7."""
    result = score_deployment(
        _metrics(cpu_p95=450, mem_p95=460, cpu_var=0.3, mem_var=0.3, sample_days=3)
    )
    # confidence = 1.0 - 0.3 (short) - 0.06 (cpu_var) - 0.06 (mem_var) = 0.58
    assert result.confidence < 0.7


# ---------------------------------------------------------------------------
# Score bounds
# ---------------------------------------------------------------------------


def test_score_never_negative() -> None:
    """Extreme penalties must produce score = 0, never negative."""
    # cpu_util = 3.0 → saturation = 2.0*40 = 80
    # mem_util = 3.0 → saturation = 2.0*40 = 80
    # variance = 10
    # total = 170 → clamped to 0
    result = score_deployment(
        _metrics(
            cpu_request=100, mem_request=100,
            cpu_p95=300, mem_p95=300,
            cpu_var=1.0, mem_var=1.0,
        )
    )
    assert result.score == 0


def test_score_never_above_hundred() -> None:
    """Perfect utilization must never exceed 100."""
    # cpu_util = 1.0, mem_util = 1.0, no variance → penalty = 0 → score = 100
    result = score_deployment(
        _metrics(cpu_p95=500, mem_p95=512, cpu_var=0.0, mem_var=0.0)
    )
    assert result.score == 100


# ---------------------------------------------------------------------------
# Formula transparency fields
# ---------------------------------------------------------------------------


def test_score_result_exposes_penalty_breakdown() -> None:
    """ScoreResult must expose all penalty components for transparency."""
    result = score_deployment(
        _metrics(cpu_p95=250, mem_p95=256, cpu_var=0.1, mem_var=0.1)
    )
    # cpu_util=0.5 (no waste), mem_util=0.5 (no waste), variance=2.0
    assert result.cpu_utilization_ratio == 0.5
    assert result.memory_utilization_ratio == 0.5
    assert result.waste_penalty == 0.0
    assert result.saturation_penalty == 0.0
    assert result.variance_penalty == 2.0
    assert result.total_penalty == 2.0
    assert result.score == 98


def test_penalty_components_sum_to_total() -> None:
    """waste + saturation + variance must equal total_penalty."""
    result = score_deployment(
        _metrics(cpu_p95=800, mem_p95=300, cpu_var=0.3, mem_var=0.2)
    )
    expected_total = round(
        result.waste_penalty + result.saturation_penalty + result.variance_penalty, 4
    )
    assert result.total_penalty == expected_total


def test_score_matches_formula() -> None:
    """score must equal clamp(round(100 - total_penalty), 0, 100)."""
    result = score_deployment(
        _metrics(cpu_p95=200, mem_p95=200, cpu_var=0.15, mem_var=0.15)
    )
    expected_score = max(0, min(100, round(100 - result.total_penalty)))
    assert result.score == expected_score


# ---------------------------------------------------------------------------
# Parametrize: grade band sweep
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "cpu_p95,mem_p95,cpu_var,mem_var,expected_grade,expected_score_range",
    [
        # A: balanced, low variance
        (450, 460, 0.0, 0.0, "A", (90, 100)),
        # B: moderate cpu waste only
        (150, 154, 0.0, 0.0, "B", (80, 89)),
        # C: heavy waste both dimensions
        (50, 51, 0.0, 0.0, "C", (70, 79)),
        # D: cpu saturation
        (900, 460, 0.0, 0.0, "D", (60, 69)),
        # F: extreme saturation + variance
        (1000, 768, 0.5, 0.5, "F", (0, 59)),
    ],
)
def test_grade_bands_parametrized(
    cpu_p95: int,
    mem_p95: int,
    cpu_var: float,
    mem_var: float,
    expected_grade: str,
    expected_score_range: tuple[int, int],
) -> None:
    result = score_deployment(
        _metrics(
            cpu_p95=cpu_p95,
            mem_p95=mem_p95,
            cpu_var=cpu_var,
            mem_var=mem_var,
        )
    )
    lo, hi = expected_score_range
    assert result.grade == expected_grade, (
        f"Expected grade {expected_grade}, got {result.grade} "
        f"(score={result.score}, total_penalty={result.total_penalty})"
    )
    assert lo <= result.score <= hi, (
        f"Score {result.score} not in expected range [{lo},{hi}] "
        f"(penalty breakdown: waste={result.waste_penalty}, "
        f"sat={result.saturation_penalty}, var={result.variance_penalty})"
    )
