from pathlib import Path

from src.domain.models import DashboardRecord, DashboardReport
from src.reporting.dashboard import render_dashboard_html, write_dashboard_artifacts


def _sample_report() -> DashboardReport:
    records = [
        DashboardRecord(
            namespace="rs-test-app",
            name="api",
            status="changed",
            reason="Recommendation generated from P95 usage and policy guardrails.",
            grade="C",
            score=70,
            confidence=0.7,
            current_replicas=2,
            proposed_replicas=1,
            current_cpu_request_millicores=500,
            proposed_cpu_request_millicores=400,
            current_memory_request_mib=512,
            proposed_memory_request_mib=410,
            current_cpu_limit_millicores=1000,
            proposed_cpu_limit_millicores=600,
            current_memory_limit_mib=1024,
            proposed_memory_limit_mib=615,
            cpu_p95_millicores=280,
            memory_p95_mib=300,
            cpu_utilization_ratio=0.56,
            memory_utilization_ratio=0.58,
            waste_penalty=3.5,
            saturation_penalty=0.0,
            variance_penalty=2.0,
            total_penalty=5.5,
        ),
        DashboardRecord(
            namespace="payments",
            name="payments-api",
            status="skipped",
            reason="Confidence below policy threshold.",
            grade="B",
            score=84,
            confidence=0.52,
            current_replicas=3,
            proposed_replicas=3,
            current_cpu_request_millicores=400,
            proposed_cpu_request_millicores=400,
            current_memory_request_mib=512,
            proposed_memory_request_mib=512,
            current_cpu_limit_millicores=600,
            proposed_cpu_limit_millicores=600,
            current_memory_limit_mib=768,
            proposed_memory_limit_mib=768,
            cpu_p95_millicores=350,
            memory_p95_mib=430,
            cpu_utilization_ratio=0.88,
            memory_utilization_ratio=0.84,
            waste_penalty=0.0,
            saturation_penalty=0.0,
            variance_penalty=1.6,
            total_penalty=1.6,
        ),
    ]
    return DashboardReport(
        generated_at_utc="2026-05-13T00:00:00Z",
        use_cluster=True,
        policy_path="config/policy.yaml",
        base_branch="main",
        reviewers=["dummy"],
        allowed_repos=["https://github.com/programmeryaml/agentic-right-sizing.git"],
        pr_url="https://github.com/programmeryaml/agentic-right-sizing/pull/3",
        records=records,
    )


def test_render_dashboard_html_contains_key_sections() -> None:
    html = render_dashboard_html(_sample_report())

    assert "Right-Sizing Dashboard" in html
    assert "Strategy: legacy" in html
    assert "Cluster Condition + PR Changes" in html
    assert "Score Legend" in html
    assert "Penalty W/S/V/T" in html
    assert "Severity" in html
    assert "rs-test-app" in html
    assert "payments-api" in html
    assert "3.50/0.00/2.00/5.50" in html


def test_write_dashboard_artifacts_creates_latest_and_history(tmp_path: Path) -> None:
    latest_html, history_html = write_dashboard_artifacts(_sample_report(), tmp_path)

    assert latest_html.exists()
    assert history_html.exists()
    assert (tmp_path / "latest.json").exists()
    assert (tmp_path / "latest.html").exists()
