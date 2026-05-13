from __future__ import annotations

import json
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from src.domain.models import DashboardReport


def _build_summary(report: DashboardReport) -> dict[str, int]:
    changed = sum(1 for record in report.records if record.status == "changed")
    skipped = sum(1 for record in report.records if record.status == "skipped")
    return {
        "total": len(report.records),
        "changed": changed,
        "skipped": skipped,
    }


def render_dashboard_html(report: DashboardReport) -> str:
    summary = _build_summary(report)

    rows = []
    for record in report.records:
        rows.append(
            f"<tr data-namespace=\"{record.namespace}\" data-status=\"{record.status}\">"
            f"<td>{record.namespace}</td><td>{record.name}</td><td>{record.status}</td>"
            f"<td>{record.grade} ({record.score})</td><td>{record.confidence}</td>"
            f"<td>{record.current_cpu_request_millicores}->"
            f"{record.proposed_cpu_request_millicores}</td>"
            f"<td>{record.current_memory_request_mib}->"
            f"{record.proposed_memory_request_mib}</td>"
            f"<td>{record.current_cpu_limit_millicores}->"
            f"{record.proposed_cpu_limit_millicores}</td>"
            f"<td>{record.current_memory_limit_mib}->"
            f"{record.proposed_memory_limit_mib}</td>"
            f"<td>{record.current_replicas}->{record.proposed_replicas}</td>"
            f"<td>{record.reason}</td></tr>"
        )

    namespaces = sorted({record.namespace for record in report.records})
    namespace_options = ["<option value='all'>all</option>"]
    namespace_options.extend(
        [f"<option value='{namespace}'>{namespace}</option>" for namespace in namespaces]
    )

    pr_url = report.pr_url or "not-created"

    cards_css = (
        ".cards { display: grid; "
        "grid-template-columns: repeat(4, minmax(140px, 1fr)); "
        "gap: 10px; margin: 12px 0; }"
    )

    status_options = (
        "<option value=\"all\">all</option>"
        "<option value=\"changed\">changed</option>"
        "<option value=\"skipped\">skipped</option>"
    )

    table_headers = (
        "<th>Namespace</th><th>Deployment</th><th>Status</th><th>Grade</th>"
        "<th>Confidence</th><th>CPU Req m</th><th>Mem Req Mi</th>"
        "<th>CPU Lim m</th><th>Mem Lim Mi</th><th>Replicas</th><th>Reason</th>"
    )

    return f"""<!doctype html>
<html lang=\"en\">
<head>
<meta charset=\"utf-8\" />
<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\" />
<title>Right-Sizing Dashboard</title>
<style>
body {{ font-family: ui-sans-serif, system-ui, sans-serif; margin: 20px; color: #0b1020; }}
header {{ margin-bottom: 18px; }}
{cards_css}
.card {{ border: 1px solid #dde3f0; border-radius: 10px; padding: 10px; background: #f8fbff; }}
.filters {{ display: flex; gap: 10px; margin: 14px 0; }}
select {{ padding: 6px; }}
table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
th, td {{ border: 1px solid #e5e9f3; padding: 8px; text-align: left; }}
th {{ background: #f1f5ff; }}
.small {{ color: #55607a; font-size: 12px; }}
</style>
</head>
<body>
<header>
<h1>Right-Sizing Dashboard</h1>
<div class=\"small\">Generated at: {report.generated_at_utc} UTC</div>
<div class=\"small\">PR URL: {pr_url}</div>
</header>
<section class=\"cards\">
<div class=\"card\"><strong>Total Workloads</strong><div>{summary['total']}</div></div>
<div class=\"card\"><strong>Changed</strong><div>{summary['changed']}</div></div>
<div class=\"card\"><strong>Skipped</strong><div>{summary['skipped']}</div></div>
<div class=\"card\"><strong>Use Cluster</strong><div>{report.use_cluster}</div></div>
</section>
<section>
<h2>Filters</h2>
<div class=\"filters\">
<label>Namespace <select id=\"namespaceFilter\">{''.join(namespace_options)}</select></label>
<label>Status <select id=\"statusFilter\">{status_options}</select></label>
</div>
</section>
<section>
<h2>Cluster Condition + PR Changes</h2>
<table id=\"records\">
<thead>
<tr>{table_headers}</tr>
</thead>
<tbody>
{''.join(rows)}
</tbody>
</table>
</section>
<script>
const nsFilter = document.getElementById('namespaceFilter');
const statusFilter = document.getElementById('statusFilter');
const rowsEl = document.querySelectorAll('#records tbody tr');
function applyFilters() {{
  const ns = nsFilter.value;
  const status = statusFilter.value;
  rowsEl.forEach((row) => {{
    const rowNs = row.getAttribute('data-namespace');
    const rowStatus = row.getAttribute('data-status');
    const nsOk = ns === 'all' || ns === rowNs;
    const statusOk = status === 'all' || status === rowStatus;
    row.style.display = nsOk && statusOk ? '' : 'none';
  }});
}}
nsFilter.addEventListener('change', applyFilters);
statusFilter.addEventListener('change', applyFilters);
</script>
</body>
</html>
"""


def write_dashboard_artifacts(report: DashboardReport, output_dir: Path) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")

    latest_json = output_dir / "latest.json"
    latest_html = output_dir / "latest.html"
    history_json = output_dir / f"run-{run_id}.json"
    history_html = output_dir / f"run-{run_id}.html"

    payload = asdict(report)
    payload["summary"] = _build_summary(report)

    json_text = json.dumps(payload, indent=2)
    html_text = render_dashboard_html(report)

    latest_json.write_text(json_text, encoding="utf-8")
    latest_html.write_text(html_text, encoding="utf-8")
    history_json.write_text(json_text, encoding="utf-8")
    history_html.write_text(html_text, encoding="utf-8")

    return latest_html, history_html
