from pathlib import Path

from src.domain.models import DashboardRecord, DashboardReport
from src.reporting.dashboard import write_dashboard_artifacts


def _sample_report() -> DashboardReport:
    """Create a sample report for testing."""
    records = [
        DashboardRecord(
            namespace="rs-test-app",
            name="api",
            status="changed",
            reason="Recommendation generated from P95 usage.",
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
    ]
    return DashboardReport(
        generated_at_utc="2026-05-13T00:00:00Z",
        use_cluster=True,
        policy_path="config/policy.yaml",
        base_branch="main",
        reviewers=["dummy"],
        allowed_repos=["https://github.com/test/repo.git"],
        pr_url="https://github.com/test/repo/pull/1",
        records=records,
    )


def test_write_dashboard_artifacts_creates_html_json(tmp_path: Path) -> None:
    """Test that write_dashboard_artifacts creates HTML and JSON files."""
    report = _sample_report()

    latest_html, history_html = write_dashboard_artifacts(report, tmp_path)

    assert latest_html.exists()
    assert history_html.exists()
    assert (tmp_path / "latest.json").exists()
    assert (tmp_path / "latest.html").exists()


def test_write_dashboard_artifacts_creates_exports(tmp_path: Path) -> None:
    """Test that exports are created."""
    report = _sample_report()

    write_dashboard_artifacts(report, tmp_path)

    # CSV is always created
    assert (tmp_path / "latest.csv").exists()
    csv_content = (tmp_path / "latest.csv").read_text(encoding="utf-8")
    assert "Namespace,Deployment" in csv_content or "Namespace" in csv_content

    # Try Excel if available
    try:
        import openpyxl  # noqa: F401

        assert (tmp_path / "latest.xlsx").exists()
    except ImportError:
        pass

    # Try PDF if available
    try:
        import reportlab  # noqa: F401

        assert (tmp_path / "latest.pdf").exists()
    except ImportError:
        pass


def test_write_dashboard_artifacts_html_includes_download_buttons(tmp_path: Path) -> None:
    """Test that HTML includes download buttons."""
    report = _sample_report()

    write_dashboard_artifacts(report, tmp_path)

    html_content = (tmp_path / "latest.html").read_text(encoding="utf-8")

    assert "./latest.pdf" in html_content
    assert "./latest.xlsx" in html_content
    assert "./latest.csv" in html_content
    assert "Downloads" in html_content
    assert "PDF" in html_content
    assert "Excel" in html_content
    assert "CSV" in html_content


def test_write_dashboard_artifacts_creates_timestamped_files(tmp_path: Path) -> None:
    """Test that timestamped export files are created."""
    report = _sample_report()

    write_dashboard_artifacts(report, tmp_path)

    # Check for timestamped CSV (always created)
    run_files = list(tmp_path.glob("run-*.csv"))
    assert len(run_files) >= 1

    # All timestamped files should have same timestamp
    run_timestamps = set(f.stem.split("-", 1)[1] for f in run_files)
    assert len(run_timestamps) <= 1
