from __future__ import annotations

from src.domain.models import DeploymentMetrics, Policy


def is_excluded(metrics: DeploymentMetrics, policy: Policy) -> tuple[bool, str]:
    if metrics.namespace in policy.exclude_namespaces:
        return True, "Namespace is excluded by policy."

    lower_name = metrics.name.lower()
    for pattern in policy.exclude_name_patterns:
        if pattern.lower() in lower_name:
            return True, "Deployment name matches exclusion pattern."

    if policy.stateless_only and not metrics.is_stateless:
        return True, "Stateful workloads are excluded by policy."

    return False, ""


def cap_downsize(current_value: int, proposed_value: int, max_downsize_percent: int) -> int:
    if proposed_value >= current_value:
        return proposed_value

    max_delta = round(current_value * max_downsize_percent / 100)
    floor_value = current_value - max_delta
    return max(proposed_value, floor_value)
