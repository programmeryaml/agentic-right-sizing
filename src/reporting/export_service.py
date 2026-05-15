from __future__ import annotations

import csv
from abc import ABC, abstractmethod
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from src.domain.models import DashboardReport

try:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import inch
    from reportlab.platypus import (
        PageBreak,
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    HAS_REPORTLAB = True
except ImportError:
    HAS_REPORTLAB = False

try:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    HAS_OPENPYXL = True
except ImportError:
    HAS_OPENPYXL = False


class ExportService(ABC):
    """Base class for report exporters."""

    @abstractmethod
    def export(self, report: DashboardReport, output_path: Path) -> None:
        """Export report to file."""
        pass


class CSVExporter(ExportService):
    """Export dashboard report to CSV format."""

    def export(self, report: DashboardReport, output_path: Path) -> None:
        """Write report as CSV with metadata header."""
        output_path.parent.mkdir(parents=True, exist_ok=True)

        with open(output_path, mode="w", newline="", encoding="utf-8") as csvfile:
            # Write metadata header
            writer = csv.writer(csvfile)
            writer.writerow(["# Generated", report.generated_at_utc])
            writer.writerow(["# Strategy", report.strategy_mode])
            writer.writerow(["# Cluster", "real" if report.use_cluster else "fixture"])
            writer.writerow(["# Records", len(report.records)])
            writer.writerow([])

            # Write table header
            headers = [
                "Namespace",
                "Deployment",
                "Status",
                "Grade",
                "Score",
                "Confidence",
                "Severity",
                "CPU P95 (m)",
                "Memory P95 (Mi)",
                "CPU Util Ratio",
                "Memory Util Ratio",
                "Current CPU Req (m)",
                "Proposed CPU Req (m)",
                "Current Memory Req (Mi)",
                "Proposed Memory Req (Mi)",
                "Current CPU Limit (m)",
                "Proposed CPU Limit (m)",
                "Current Memory Limit (Mi)",
                "Proposed Memory Limit (Mi)",
                "Current Replicas",
                "Proposed Replicas",
                "Waste Penalty",
                "Saturation Penalty",
                "Variance Penalty",
                "Total Penalty",
                "Reason",
            ]
            writer.writerow(headers)

            # Write records
            for record in report.records:
                writer.writerow(
                    [
                        record.namespace,
                        record.name,
                        record.status,
                        record.grade,
                        record.score,
                        f"{record.confidence:.2f}",
                        record.severity,
                        record.cpu_p95_millicores,
                        record.memory_p95_mib,
                        f"{record.cpu_utilization_ratio:.2f}",
                        f"{record.memory_utilization_ratio:.2f}",
                        record.current_cpu_request_millicores,
                        record.proposed_cpu_request_millicores,
                        record.current_memory_request_mib,
                        record.proposed_memory_request_mib,
                        record.current_cpu_limit_millicores,
                        record.proposed_cpu_limit_millicores,
                        record.current_memory_limit_mib,
                        record.proposed_memory_limit_mib,
                        record.current_replicas,
                        record.proposed_replicas,
                        f"{record.waste_penalty:.2f}",
                        f"{record.saturation_penalty:.2f}",
                        f"{record.variance_penalty:.2f}",
                        f"{record.total_penalty:.2f}",
                        record.reason,
                    ]
                )


class ExcelExporter(ExportService):
    """Export dashboard report to Excel format."""

    def export(self, report: DashboardReport, output_path: Path) -> None:
        """Write report as Excel workbook with multiple sheets."""
        if not HAS_OPENPYXL:
            raise ImportError("openpyxl is required for Excel export")

        output_path.parent.mkdir(parents=True, exist_ok=True)
        wb = Workbook()
        wb.remove(wb.active)

        # Summary sheet
        self._create_summary_sheet(wb, report)

        # Records sheet
        self._create_records_sheet(wb, report)

        # Pivot sheet
        self._create_pivot_sheet(wb, report)

        wb.save(output_path)

    @staticmethod
    def _create_summary_sheet(wb: Any, report: DashboardReport) -> None:
        """Create summary sheet with key metrics."""
        ws = wb.create_sheet("Summary", 0)

        grade_counts: dict[str, int] = {}
        for record in report.records:
            grade_counts[record.grade] = grade_counts.get(record.grade, 0) + 1

        changed = sum(1 for r in report.records if r.status == "changed")
        skipped = sum(1 for r in report.records if r.status == "skipped")

        ws["A1"] = "Right-Sizing Dashboard Summary"
        ws["A1"].font = Font(bold=True, size=14)

        row = 3
        ws[f"A{row}"] = "Metric"
        ws[f"B{row}"] = "Value"
        ws[f"A{row}"].font = Font(bold=True)
        ws[f"B{row}"].font = Font(bold=True)

        row += 1
        ws[f"A{row}"] = "Generated At (UTC)"
        ws[f"B{row}"] = report.generated_at_utc
        row += 1
        ws[f"A{row}"] = "Strategy Mode"
        ws[f"B{row}"] = report.strategy_mode
        row += 1
        ws[f"A{row}"] = "Cluster Type"
        ws[f"B{row}"] = "Real" if report.use_cluster else "Fixture"
        row += 1
        ws[f"A{row}"] = "Total Workloads"
        ws[f"B{row}"] = len(report.records)
        row += 1
        ws[f"A{row}"] = "Changed"
        ws[f"B{row}"] = changed
        row += 1
        ws[f"A{row}"] = "Skipped"
        ws[f"B{row}"] = skipped

        row += 2
        ws[f"A{row}"] = "Grade Distribution"
        ws[f"A{row}"].font = Font(bold=True)
        row += 1
        for grade in sorted(grade_counts.keys()):
            ws[f"A{row}"] = f"Grade {grade}"
            ws[f"B{row}"] = grade_counts[grade]
            row += 1

        ws.column_dimensions["A"].width = 25
        ws.column_dimensions["B"].width = 15

    @staticmethod
    def _create_records_sheet(wb: Any, report: DashboardReport) -> None:
        """Create detailed records sheet."""
        ws = wb.create_sheet("Records", 1)

        headers = [
            "Namespace",
            "Deployment",
            "Status",
            "Grade",
            "Score",
            "Confidence",
            "Severity",
            "CPU P95 (m)",
            "Mem P95 (Mi)",
            "CPU Util %",
            "Mem Util %",
            "Curr CPU Req",
            "Prop CPU Req",
            "Curr Mem Req",
            "Prop Mem Req",
            "Waste Penalty",
            "Saturation Penalty",
            "Variance Penalty",
            "Total Penalty",
            "Reason",
        ]

        ws.append(headers)

        # Style header row
        for cell in ws[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill(start_color="366092", end_color="366092", fill_type="solid")
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

        # Grade color mapping
        grade_colors = {
            "A": "C6EFCE",  # Green
            "B": "E8F5E9",  # Light green
            "C": "FFF9C4",  # Light yellow
            "D": "FFE0B2",  # Light orange
            "F": "FFCDD2",  # Light red
        }

        # Add data rows
        for record in report.records:
            ws.append(
                [
                    record.namespace,
                    record.name,
                    record.status,
                    record.grade,
                    record.score,
                    f"{record.confidence:.2f}",
                    record.severity,
                    record.cpu_p95_millicores,
                    record.memory_p95_mib,
                    f"{record.cpu_utilization_ratio * 100:.1f}%",
                    f"{record.memory_utilization_ratio * 100:.1f}%",
                    record.current_cpu_request_millicores,
                    record.proposed_cpu_request_millicores,
                    record.current_memory_request_mib,
                    record.proposed_memory_request_mib,
                    f"{record.waste_penalty:.2f}",
                    f"{record.saturation_penalty:.2f}",
                    f"{record.variance_penalty:.2f}",
                    f"{record.total_penalty:.2f}",
                    record.reason,
                ]
            )

            # Color code the grade column
            row_num = ws.max_row
            grade_cell = ws[f"D{row_num}"]
            color = grade_colors.get(record.grade, "FFFFFF")
            grade_cell.fill = PatternFill(start_color=color, end_color=color, fill_type="solid")

        # Auto-width columns
        for col in ws.columns:
            max_len = 0
            col_letter = col[0].column_letter
            for cell in col:
                try:
                    if len(str(cell.value)) > max_len:
                        max_len = len(str(cell.value))
                except TypeError:
                    pass
            adjusted_width = min(max_len + 2, 30)
            ws.column_dimensions[col_letter].width = adjusted_width

    @staticmethod
    def _create_pivot_sheet(wb: Any, report: DashboardReport) -> None:
        """Create pivot-friendly sheet with namespace/status cross-tab."""
        ws = wb.create_sheet("Pivot", 2)

        ws["A1"] = "Namespace / Status Cross-Tab"
        ws["A1"].font = Font(bold=True, size=12)

        # Build pivot data
        pivot: dict[str, dict[str, int]] = {}
        for record in report.records:
            ns = record.namespace
            status = record.status
            if ns not in pivot:
                pivot[ns] = {}
            pivot[ns][status] = pivot[ns].get(status, 0) + 1

        # Write headers
        statuses = sorted(set(s for ns_data in pivot.values() for s in ns_data.keys()))
        ws["A3"] = "Namespace"
        for idx, status in enumerate(statuses, start=2):
            ws.cell(row=3, column=idx).value = status
        ws["A3"].font = Font(bold=True)
        for idx in range(2, len(statuses) + 2):
            ws.cell(row=3, column=idx).font = Font(bold=True)

        # Write data
        for row_idx, namespace in enumerate(sorted(pivot.keys()), start=4):
            ws[f"A{row_idx}"] = namespace
            for col_idx, status in enumerate(statuses, start=2):
                count = pivot[namespace].get(status, 0)
                ws.cell(row=row_idx, column=col_idx).value = count

        ws.column_dimensions["A"].width = 20
        for idx in range(2, len(statuses) + 2):
            ws.column_dimensions[chr(64 + idx)].width = 12


class PDFExporter(ExportService):
    """Export dashboard report to PDF format."""

    def export(self, report: DashboardReport, output_path: Path) -> None:
        """Write report as PDF with executive summary and detailed tables."""
        if not HAS_REPORTLAB:
            raise ImportError("reportlab is required for PDF export")

        output_path.parent.mkdir(parents=True, exist_ok=True)

        doc = SimpleDocTemplate(str(output_path), pagesize=letter, topMargin=0.5 * inch)
        styles = getSampleStyleSheet()
        story: list[Any] = []

        # Title
        title_style = ParagraphStyle(
            "CustomTitle",
            parent=styles["Heading1"],
            fontSize=18,
            textColor=colors.HexColor("#0b1020"),
        )
        story.append(Paragraph("Right-Sizing Dashboard Report", title_style))
        story.append(Spacer(1, 0.2 * inch))

        # Metadata
        meta_style = ParagraphStyle(
            "Meta", parent=styles["Normal"], fontSize=9, textColor=colors.grey
        )
        meta_text = (
            f"Generated: {report.generated_at_utc} | Strategy: {report.strategy_mode} | "
            f"Cluster: {'Real' if report.use_cluster else 'Fixture'}"
        )
        story.append(Paragraph(meta_text, meta_style))
        story.append(Spacer(1, 0.15 * inch))

        # Executive Summary Section
        story.append(Paragraph("Executive Summary", styles["Heading2"]))
        summary = self._build_summary(report)
        story.append(
            Paragraph(f"Total Workloads Evaluated: <b>{len(report.records)}</b>", styles["Normal"])
        )
        story.append(Paragraph(f"Recommendations: <b>{summary['changed']}</b>", styles["Normal"]))
        story.append(
            Paragraph(
                f"Skipped (below confidence): <b>{summary['skipped']}</b>", styles["Normal"]
            )
        )
        story.append(Spacer(1, 0.1 * inch))

        # Grade distribution
        grade_counts: dict[str, int] = {}
        for record in report.records:
            grade_counts[record.grade] = grade_counts.get(record.grade, 0) + 1
        grade_items = [(g, count) for g, count in sorted(grade_counts.items())]
        grade_summary = ", ".join([f"Grade {g}: {count}" for g, count in grade_items])
        story.append(Paragraph(f"Grade Distribution: {grade_summary}", styles["Normal"]))
        story.append(Spacer(1, 0.2 * inch))

        # Detailed Records Table
        story.append(Paragraph("Detailed Workload Records", styles["Heading2"]))
        table_data: list[list[str]] = [
            [
                "Namespace",
                "Deployment",
                "Status",
                "Grade",
                "Score",
                "CPU Util",
                "Mem Util",
                "Penalties W/S/V",
            ]
        ]

        for record in report.records:
            table_data.append(
                [
                    record.namespace,
                    record.name,
                    record.status,
                    record.grade,
                    str(record.score),
                    f"{record.cpu_utilization_ratio:.2f}",
                    f"{record.memory_utilization_ratio:.2f}",
                    f"{record.waste_penalty:.1f}/{record.saturation_penalty:.1f}/"
                    f"{record.variance_penalty:.1f}",
                ]
            )

        table = Table(
            table_data,
            colWidths=[
                1.2 * inch,
                1.0 * inch,
                0.8 * inch,
                0.6 * inch,
                0.6 * inch,
                0.7 * inch,
                0.7 * inch,
                1.0 * inch,
            ],
        )
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#366092")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
                    ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, 0), 9),
                    ("BOTTOMPADDING", (0, 0), (-1, 0), 8),
                    ("BACKGROUND", (0, 1), (-1, -1), colors.beige),
                    ("GRID", (0, 0), (-1, -1), 1, colors.black),
                    ("FONTSIZE", (0, 1), (-1, -1), 8),
                ]
            )
        )
        story.append(table)

        # Scoring Legend
        story.append(PageBreak())
        story.append(Paragraph("Scoring Methodology", styles["Heading2"]))
        legend_text = (
            "Score Range: 0-100 with grades A (≥90), B (≥80), C (≥70), D (≥60), F (<60)<br/>"
            "Penalties applied for:<br/>"
            "• <b>Waste</b>: when utilization < 50%<br/>"
            "• <b>Saturation</b>: when utilization > 100%<br/>"
            "• <b>Variance</b>: high variance in usage patterns<br/>"
            "CPU/Mem Utilization = P95 usage / current request"
        )
        story.append(Paragraph(legend_text, styles["Normal"]))

        doc.build(story)

    @staticmethod
    def _build_summary(report: DashboardReport) -> dict[str, int]:
        """Build summary statistics."""
        changed = sum(1 for record in report.records if record.status == "changed")
        skipped = sum(1 for record in report.records if record.status == "skipped")
        return {"total": len(report.records), "changed": changed, "skipped": skipped}


def export_all_formats(report: DashboardReport, output_dir: Path) -> dict[str, Path]:
    """Export report to all available formats."""
    output_dir.mkdir(parents=True, exist_ok=True)
    run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")

    files = {}

    # CSV (always available)
    csv_path = output_dir / "latest.csv"
    csv_path_history = output_dir / f"run-{run_id}.csv"
    CSVExporter().export(report, csv_path)
    CSVExporter().export(report, csv_path_history)
    files["csv"] = csv_path

    # Excel (requires openpyxl)
    if HAS_OPENPYXL:
        excel_path = output_dir / "latest.xlsx"
        excel_path_history = output_dir / f"run-{run_id}.xlsx"
        ExcelExporter().export(report, excel_path)
        ExcelExporter().export(report, excel_path_history)
        files["excel"] = excel_path

    # PDF (requires reportlab)
    if HAS_REPORTLAB:
        pdf_path = output_dir / "latest.pdf"
        pdf_path_history = output_dir / f"run-{run_id}.pdf"
        PDFExporter().export(report, pdf_path)
        PDFExporter().export(report, pdf_path_history)
        files["pdf"] = pdf_path

    return files
