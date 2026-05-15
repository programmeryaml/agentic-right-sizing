from pathlib import Path

from src.domain.models import DashboardRecord, DashboardReport
from src.reporting.export_service import CSVExporter, export_all_formats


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
        allowed_repos=["https://github.com/test/repo.git"],
        pr_url="https://github.com/test/repo/pull/1",
        records=records,
    )


def test_csv_export_creates_file(tmp_path: Path) -> None:
    """Test CSV export creates a valid file."""
    report = _sample_report()
    csv_path = tmp_path / "test.csv"

    CSVExporter().export(report, csv_path)

    assert csv_path.exists()
    content = csv_path.read_text(encoding="utf-8")
    assert "# Generated" in content
    assert "# Strategy" in content
    assert "Namespace" in content
    assert "rs-test-app" in content
    assert "api" in content
    assert "payments-api" in content


def test_csv_export_contains_all_records(tmp_path: Path) -> None:
    """Test CSV export contains all workload records."""
    report = _sample_report()
    csv_path = tmp_path / "test.csv"

    CSVExporter().export(report, csv_path)

    content = csv_path.read_text(encoding="utf-8")
    lines = content.split("\n")
    # 4 metadata lines + 1 header + 2 records = 7 non-empty lines
    assert len([line for line in lines if line.strip()]) >= 7

    assert "C,70" in content  # Grade C, Score 70
    assert "B,84" in content  # Grade B, Score 84
    assert "0.56" in content  # CPU util ratio
    assert "0.88" in content  # Another CPU util ratio


def test_export_all_formats_creates_csv_always(tmp_path: Path) -> None:
    """Test export_all_formats creates CSV regardless of dependencies."""
    report = _sample_report()

    files = export_all_formats(report, tmp_path)

    assert "csv" in files
    assert files["csv"].exists()
    assert (tmp_path / "latest.csv").exists()
    # Also check for timestamped version
    run_files = list(tmp_path.glob("run-*.csv"))
    assert len(run_files) == 1


def test_export_all_formats_creates_excel_if_available(tmp_path: Path) -> None:
    """Test Excel export is created if openpyxl is available."""
    try:
        import openpyxl  # noqa: F401

        report = _sample_report()

        files = export_all_formats(report, tmp_path)

        assert "excel" in files
        assert files["excel"].exists()
        assert (tmp_path / "latest.xlsx").exists()
        run_files = list(tmp_path.glob("run-*.xlsx"))
        assert len(run_files) == 1
    except ImportError:
        # Skip if openpyxl not available
        pass


def test_export_all_formats_creates_pdf_if_available(tmp_path: Path) -> None:
    """Test PDF export is created if reportlab is available."""
    try:
        import reportlab  # noqa: F401

        report = _sample_report()

        files = export_all_formats(report, tmp_path)

        assert "pdf" in files
        assert files["pdf"].exists()
        assert (tmp_path / "latest.pdf").exists()
        run_files = list(tmp_path.glob("run-*.pdf"))
        assert len(run_files) == 1
    except ImportError:
        # Skip if reportlab not available
        pass


def test_export_all_formats_creates_both_latest_and_history(tmp_path: Path) -> None:
    """Test export creates both latest and timestamped versions."""
    report = _sample_report()

    export_all_formats(report, tmp_path)

    # CSV is always created
    assert (tmp_path / "latest.csv").exists()
    assert len(list(tmp_path.glob("run-*.csv"))) == 1

    # Check that latest files exist
    latest_files = [f.name for f in tmp_path.glob("latest.*")]
    assert any(f.startswith("latest") for f in latest_files)
