from __future__ import annotations

from dataclasses import dataclass

from src.adapters.github_adapter import GitHubAdapter
from src.adapters.kubernetes_adapter import KubernetesAdapter
from src.adapters.kustomize_adapter import KustomizeAdapter
from src.adapters.prometheus_adapter import PrometheusAdapter
from src.domain.models import Policy, Recommendation, ScoreResult
from src.domain.recommendation_service import recommend
from src.domain.scoring_service import score_deployment


@dataclass(frozen=True)
class WorkflowOutput:
    recommendations: list[Recommendation]
    scores: dict[str, ScoreResult]
    patches: list[dict[str, object]]
    pr_payload: dict[str, str]


class RightSizingWorkflow:
    def __init__(
        self,
        policy: Policy,
        kubernetes: KubernetesAdapter,
        prometheus: PrometheusAdapter,
        kustomize: KustomizeAdapter,
        github: GitHubAdapter,
    ) -> None:
        self.policy = policy
        self.kubernetes = kubernetes
        self.prometheus = prometheus
        self.kustomize = kustomize
        self.github = github

    def run(self, use_cluster: bool) -> WorkflowOutput:
        if use_cluster:
            deployments = self.kubernetes.fetch_deployments()
            metrics_list = self.prometheus.build_metrics(deployments)
        else:
            metrics_list = self.prometheus.fixture_metrics()

        recommendations: list[Recommendation] = []
        scores: dict[str, ScoreResult] = {}
        patches: list[dict[str, object]] = []

        for metrics in metrics_list:
            score = score_deployment(metrics)
            key = f"{metrics.namespace}/{metrics.name}"
            scores[key] = score

            rec = recommend(metrics=metrics, score=score, policy=self.policy)
            recommendations.append(rec)
            if rec.apply_change:
                patches.append(self.kustomize.build_patch(rec))

        pr_payload = self.github.build_pr(
            recommendations=[r for r in recommendations if r.apply_change],
            scores=scores,
        )

        return WorkflowOutput(
            recommendations=recommendations,
            scores=scores,
            patches=patches,
            pr_payload=pr_payload,
        )
