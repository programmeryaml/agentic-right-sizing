from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, TypedDict

StrategyMode = Literal["legacy", "krr-simple"]


class PolicyConfig(TypedDict):
    max_downsize_percent: int
    min_confidence: float
    exclude_namespaces: list[str]
    exclude_name_patterns: list[str]
    stateless_only: bool


@dataclass(frozen=True)
class DeploymentMetrics:
    namespace: str
    name: str
    is_stateless: bool
    has_hpa: bool
    current_replicas: int
    cpu_request_millicores: int
    memory_request_mib: int
    cpu_limit_millicores: int
    memory_limit_mib: int
    cpu_p95_millicores: int
    memory_p95_mib: int
    sample_days: int
    cpu_variance: float
    memory_variance: float
    memory_max_mib: int = 0


@dataclass(frozen=True)
class ClusterDeployment:
    namespace: str
    name: str
    is_stateless: bool
    has_hpa: bool
    current_replicas: int
    cpu_request_millicores: int
    memory_request_mib: int
    cpu_limit_millicores: int
    memory_limit_mib: int


@dataclass(frozen=True)
class ScoreResult:
    score: int
    grade: str
    confidence: float
    rationale: list[str]
    cpu_utilization_ratio: float = 0.0
    memory_utilization_ratio: float = 0.0
    waste_penalty: float = 0.0
    saturation_penalty: float = 0.0
    variance_penalty: float = 0.0
    total_penalty: float = 0.0


@dataclass(frozen=True)
class Recommendation:
    namespace: str
    name: str
    apply_change: bool
    proposed_cpu_request_millicores: int
    proposed_memory_request_mib: int
    proposed_cpu_limit_millicores: int
    proposed_memory_limit_mib: int
    proposed_replicas: int
    rationale: list[str]


@dataclass(frozen=True)
class DashboardRecord:
    namespace: str
    name: str
    status: str
    reason: str
    grade: str
    score: int
    confidence: float
    current_replicas: int
    proposed_replicas: int
    current_cpu_request_millicores: int
    proposed_cpu_request_millicores: int
    current_memory_request_mib: int
    proposed_memory_request_mib: int
    current_cpu_limit_millicores: int
    proposed_cpu_limit_millicores: int
    current_memory_limit_mib: int
    proposed_memory_limit_mib: int
    cpu_p95_millicores: int
    memory_p95_mib: int
    cpu_utilization_ratio: float = 0.0
    memory_utilization_ratio: float = 0.0
    waste_penalty: float = 0.0
    saturation_penalty: float = 0.0
    variance_penalty: float = 0.0
    total_penalty: float = 0.0
    severity: str = "UNKNOWN"


@dataclass(frozen=True)
class DashboardReport:
    generated_at_utc: str
    use_cluster: bool
    policy_path: str
    base_branch: str
    reviewers: list[str]
    allowed_repos: list[str]
    pr_url: str | None
    records: list[DashboardRecord]
    strategy_mode: StrategyMode = "legacy"


@dataclass(frozen=True)
class Policy:
    max_downsize_percent: int
    min_confidence: float
    exclude_namespaces: list[str]
    exclude_name_patterns: list[str]
    stateless_only: bool

    @staticmethod
    def from_dict(raw: PolicyConfig) -> Policy:
        return Policy(
            max_downsize_percent=raw["max_downsize_percent"],
            min_confidence=raw["min_confidence"],
            exclude_namespaces=raw["exclude_namespaces"],
            exclude_name_patterns=raw["exclude_name_patterns"],
            stateless_only=raw["stateless_only"],
        )
