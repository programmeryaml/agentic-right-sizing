from __future__ import annotations

from src.domain.models import DeploymentMetrics, ScoreResult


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

    raw_score = 100 - waste_penalty - saturation_penalty - variance_penalty
    score = max(0, min(100, round(raw_score)))
    grade = _grade_from_score(score)

    if not rationale:
        rationale.append("Resource sizing is balanced against historical P95 usage.")

    return ScoreResult(
        score=score,
        grade=grade,
        confidence=round(confidence, 2),
        rationale=rationale,
    )
