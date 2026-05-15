from __future__ import annotations

from dataclasses import dataclass

from src.adapters.github_adapter import GitHubAdapter
from src.adapters.kubernetes_adapter import KubernetesAdapter
from src.adapters.kustomize_adapter import KustomizeAdapter
from src.adapters.prometheus_adapter import PrometheusAdapter
from src.domain.models import DashboardRecord, Policy, Recommendation, ScoreResult, StrategyMode
from src.domain.recommendation_service import recommend, recommend_krr_simple
from src.domain.scoring_service import krr_aggregate_score, krr_severity, score_deployment


@dataclass(frozen=True)
class WorkflowOutput:
    recommendations: list[Recommendation]
    scores: dict[str, ScoreResult]
    patches: list[dict[str, object]]
    pr_payload: dict[str, str]
    dashboard_records: list[DashboardRecord]
    aggregate_score: int
    aggregate_grade: str
    strategy_mode: StrategyMode


class RightSizingWorkflow:
    def __init__(
        self,
        policy: Policy,
        kubernetes: KubernetesAdapter,
        prometheus: PrometheusAdapter,
        kustomize: KustomizeAdapter,
        github: GitHubAdapter,
        strategy_mode: StrategyMode = "legacy",
        cpu_min_millicores: int = 10,
        memory_min_mib: int = 100,
        memory_buffer_percent: int = 15,
        points_required: int = 100,
        allow_hpa: bool = False,
    ) -> None:
        self.policy = policy
        self.kubernetes = kubernetes
        self.prometheus = prometheus
        self.kustomize = kustomize
        self.github = github
        self.strategy_mode = strategy_mode
        self.cpu_min_millicores = cpu_min_millicores
        self.memory_min_mib = memory_min_mib
        self.memory_buffer_percent = memory_buffer_percent
        self.points_required = points_required
        self.allow_hpa = allow_hpa

    def run(self, use_cluster: bool) -> WorkflowOutput:
        if use_cluster:
            deployments = self.kubernetes.fetch_deployments()
            metrics_list = self.prometheus.build_metrics(deployments)
        else:
            metrics_list = self.prometheus.fixture_metrics()

        recommendations: list[Recommendation] = []
        scores: dict[str, ScoreResult] = {}
        patches: list[dict[str, object]] = []
        dashboard_records: list[DashboardRecord] = []
        severities: list[str] = []

        for metrics in metrics_list:
            score = score_deployment(metrics)
            key = f"{metrics.namespace}/{metrics.name}"
            scores[key] = score

            if self.strategy_mode == "krr-simple":
                rec = recommend_krr_simple(
                    metrics=metrics,
                    policy=self.policy,
                    cpu_min_millicores=self.cpu_min_millicores,
                    memory_min_mib=self.memory_min_mib,
                    memory_buffer_percent=self.memory_buffer_percent,
                    points_required=self.points_required,
                    allow_hpa=self.allow_hpa,
                )
            else:
                rec = recommend(metrics=metrics, score=score, policy=self.policy)
            recommendations.append(rec)
            if rec.apply_change:
                patches.append(self.kustomize.build_patch(rec))

            severity = krr_severity(
                current_cpu_m=metrics.cpu_request_millicores,
                recommended_cpu_m=rec.proposed_cpu_request_millicores,
                current_memory_mib=metrics.memory_request_mib,
                recommended_memory_mib=rec.proposed_memory_request_mib,
            )
            severities.append(severity)

            reason = rec.rationale[0] if rec.rationale else "No rationale provided"
            status = "changed" if rec.apply_change else "skipped"
            dashboard_records.append(
                DashboardRecord(
                    namespace=metrics.namespace,
                    name=metrics.name,
                    status=status,
                    reason=reason,
                    grade=score.grade,
                    score=score.score,
                    confidence=score.confidence,
                    current_replicas=metrics.current_replicas,
                    proposed_replicas=rec.proposed_replicas,
                    current_cpu_request_millicores=metrics.cpu_request_millicores,
                    proposed_cpu_request_millicores=rec.proposed_cpu_request_millicores,
                    current_memory_request_mib=metrics.memory_request_mib,
                    proposed_memory_request_mib=rec.proposed_memory_request_mib,
                    current_cpu_limit_millicores=metrics.cpu_limit_millicores,
                    proposed_cpu_limit_millicores=rec.proposed_cpu_limit_millicores,
                    current_memory_limit_mib=metrics.memory_limit_mib,
                    proposed_memory_limit_mib=rec.proposed_memory_limit_mib,
                    cpu_p95_millicores=metrics.cpu_p95_millicores,
                    memory_p95_mib=metrics.memory_p95_mib,
                    cpu_utilization_ratio=score.cpu_utilization_ratio,
                    memory_utilization_ratio=score.memory_utilization_ratio,
                    waste_penalty=score.waste_penalty,
                    saturation_penalty=score.saturation_penalty,
                    variance_penalty=score.variance_penalty,
                    total_penalty=score.total_penalty,
                    severity=severity,
                )
            )

        aggregate_score, aggregate_grade = krr_aggregate_score(severities)

        pr_payload = self.github.build_pr(
            recommendations=[r for r in recommendations if r.apply_change],
            scores=scores,
            strategy_mode=self.strategy_mode,
            aggregate_score=aggregate_score,
            aggregate_grade=aggregate_grade,
        )

        return WorkflowOutput(
            recommendations=recommendations,
            scores=scores,
            patches=patches,
            pr_payload=pr_payload,
            dashboard_records=dashboard_records,
            aggregate_score=aggregate_score,
            aggregate_grade=aggregate_grade,
            strategy_mode=self.strategy_mode,
        )
