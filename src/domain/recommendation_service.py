from __future__ import annotations

from src.domain.models import DeploymentMetrics, Policy, Recommendation, ScoreResult
from src.domain.policy_engine import cap_downsize, is_excluded


def _request_target(usage_p95: int) -> int:
    # Keep 30% buffer above P95 to limit noise-driven changes.
    return max(1, round(usage_p95 * 1.3))


def recommend(metrics: DeploymentMetrics, score: ScoreResult, policy: Policy) -> Recommendation:
    excluded, reason = is_excluded(metrics, policy)
    rationale: list[str] = []

    if excluded:
        return Recommendation(
            namespace=metrics.namespace,
            name=metrics.name,
            apply_change=False,
            proposed_cpu_request_millicores=metrics.cpu_request_millicores,
            proposed_memory_request_mib=metrics.memory_request_mib,
            proposed_cpu_limit_millicores=metrics.cpu_limit_millicores,
            proposed_memory_limit_mib=metrics.memory_limit_mib,
            proposed_replicas=metrics.current_replicas,
            rationale=[reason],
        )

    if score.confidence < policy.min_confidence:
        return Recommendation(
            namespace=metrics.namespace,
            name=metrics.name,
            apply_change=False,
            proposed_cpu_request_millicores=metrics.cpu_request_millicores,
            proposed_memory_request_mib=metrics.memory_request_mib,
            proposed_cpu_limit_millicores=metrics.cpu_limit_millicores,
            proposed_memory_limit_mib=metrics.memory_limit_mib,
            proposed_replicas=metrics.current_replicas,
            rationale=["Confidence below policy threshold."],
        )

    cpu_request = _request_target(metrics.cpu_p95_millicores)
    mem_request = _request_target(metrics.memory_p95_mib)

    cpu_request = cap_downsize(
        metrics.cpu_request_millicores,
        cpu_request,
        policy.max_downsize_percent,
    )
    mem_request = cap_downsize(
        metrics.memory_request_mib,
        mem_request,
        policy.max_downsize_percent,
    )

    cpu_limit = max(cpu_request, round(cpu_request * 1.5))
    mem_limit = max(mem_request, round(mem_request * 1.5))

    proposed_replicas = metrics.current_replicas
    cpu_util = metrics.cpu_p95_millicores / max(metrics.cpu_request_millicores, 1)
    if not metrics.has_hpa:
        if cpu_util > 1.1:
            proposed_replicas += 1
            rationale.append("CPU saturation suggests one additional replica.")
        if cpu_util < 0.35 and metrics.current_replicas > 1:
            proposed_replicas -= 1
            rationale.append("Low CPU utilization allows one fewer replica.")
    else:
        rationale.append("Replica recommendation skipped because HPA is enabled.")

    changed = any(
        [
            cpu_request != metrics.cpu_request_millicores,
            mem_request != metrics.memory_request_mib,
            cpu_limit != metrics.cpu_limit_millicores,
            mem_limit != metrics.memory_limit_mib,
            proposed_replicas != metrics.current_replicas,
        ]
    )

    if changed:
        rationale.insert(0, "Recommendation generated from P95 usage and policy guardrails.")
    else:
        rationale.insert(0, "No safe change identified under current policy bounds.")

    return Recommendation(
        namespace=metrics.namespace,
        name=metrics.name,
        apply_change=changed,
        proposed_cpu_request_millicores=cpu_request,
        proposed_memory_request_mib=mem_request,
        proposed_cpu_limit_millicores=cpu_limit,
        proposed_memory_limit_mib=mem_limit,
        proposed_replicas=proposed_replicas,
        rationale=rationale,
    )
