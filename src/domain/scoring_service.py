from __future__ import annotations

from src.domain.models import DeploymentMetrics, ScoreResult


def grade_thresholds_text() -> str:
    return "A>=90, B>=80, C>=70, D>=60, F<60"


def score_breakdown_lines(score: ScoreResult) -> list[str]:
    return [
        (
            "Utilization (P95/request): "
            f"cpu={score.cpu_utilization_ratio:.2f}, mem={score.memory_utilization_ratio:.2f}"
        ),
        (
            "Penalties: "
            f"waste={score.waste_penalty:.2f}, "
            f"saturation={score.saturation_penalty:.2f}, "
            f"variance={score.variance_penalty:.2f}, "
            f"total={score.total_penalty:.2f}"
        ),
        f"Formula: score = clamp(round(100 - total_penalty), 0, 100) = {score.score}",
        f"Grade thresholds: {grade_thresholds_text()}",
    ]


def _grade_from_score(score: int) -> str:
    if score >= 90:
        return "A"
    if score >= 80:
        return "B"
    if score >= 70:
        return "C"
    if score >= 60:
        return "D"
    return "F"


def score_deployment(metrics: DeploymentMetrics) -> ScoreResult:
    rationale: list[str] = []

    cpu_util = metrics.cpu_p95_millicores / max(metrics.cpu_request_millicores, 1)
    mem_util = metrics.memory_p95_mib / max(metrics.memory_request_mib, 1)

    waste_penalty = 0.0
    saturation_penalty = 0.0

    if cpu_util < 0.5:
        waste_penalty += (0.5 - cpu_util) * 30
        rationale.append("CPU request appears over-provisioned at P95 usage.")
    elif cpu_util > 1.0:
        saturation_penalty += (cpu_util - 1.0) * 40
        rationale.append("CPU request is below P95 usage and risks throttling.")

    if mem_util < 0.5:
        waste_penalty += (0.5 - mem_util) * 30
        rationale.append("Memory request appears over-provisioned at P95 usage.")
    elif mem_util > 1.0:
        saturation_penalty += (mem_util - 1.0) * 40
        rationale.append("Memory request is below P95 usage and risks OOM pressure.")

    variance_penalty = min((metrics.cpu_variance + metrics.memory_variance) * 10, 10)
    if variance_penalty > 0:
        rationale.append("Usage variance reduces recommendation confidence.")

    confidence = 1.0
    if metrics.sample_days < 7:
        confidence -= 0.3
        rationale.append("Less than 7 days of data available.")
    confidence -= min(metrics.cpu_variance * 0.2, 0.2)
    confidence -= min(metrics.memory_variance * 0.2, 0.2)
    confidence = max(0.0, min(1.0, confidence))

    total_penalty = waste_penalty + saturation_penalty + variance_penalty
    raw_score = 100 - total_penalty
    score = max(0, min(100, round(raw_score)))
    grade = _grade_from_score(score)

    if not rationale:
        rationale.append("Resource sizing is balanced against historical P95 usage.")

    return ScoreResult(
        score=score,
        grade=grade,
        confidence=round(confidence, 2),
        rationale=rationale,
        cpu_utilization_ratio=round(cpu_util, 4),
        memory_utilization_ratio=round(mem_util, 4),
        waste_penalty=round(waste_penalty, 4),
        saturation_penalty=round(saturation_penalty, 4),
        variance_penalty=round(variance_penalty, 4),
        total_penalty=round(total_penalty, 4),
    )


def krr_severity(
    current_cpu_m: int,
    recommended_cpu_m: int,
    current_memory_mib: int,
    recommended_memory_mib: int,
) -> str:
    cpu_diff = abs(current_cpu_m - recommended_cpu_m) / 1000
    mem_diff = abs(current_memory_mib - recommended_memory_mib)

    cpu_sev = (
        "CRITICAL"
        if cpu_diff >= 0.5
        else "WARNING" if cpu_diff >= 0.25 else "OK" if cpu_diff >= 0.1 else "GOOD"
    )
    mem_sev = (
        "CRITICAL"
        if mem_diff >= 500
        else "WARNING" if mem_diff >= 250 else "OK" if mem_diff >= 100 else "GOOD"
    )
    order = {"CRITICAL": 4, "WARNING": 3, "OK": 2, "GOOD": 1}
    return cpu_sev if order[cpu_sev] >= order[mem_sev] else mem_sev


def krr_score_letter(score: int) -> str:
    if score < 30:
        return "F"
    if score < 55:
        return "D"
    if score < 70:
        return "C"
    if score < 90:
        return "B"
    return "A"


def krr_aggregate_score(severities: list[str]) -> tuple[int, str]:
    if not severities:
        return 0, "F"
    cost = 0.0
    for sev in severities:
        if sev == "CRITICAL":
            cost += 1.0
        elif sev == "WARNING":
            cost += 0.7
    score = int((len(severities) - cost) / len(severities) * 100)
    return score, krr_score_letter(score)
