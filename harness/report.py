"""
Turns a RunResult (list of Finding) into a single self-contained HTML report:
overall score, findings grouped by category, severity badges, embedded
screenshots (base64, so the report is one file you can email/attach).
"""
import base64
import html
from pathlib import Path

from checks import Finding, RunResult

SEVERITY_WEIGHT = {"high": 15, "medium": 7, "low": 3, "info": 0}
SEVERITY_COLOR = {"high": "#e5484d", "medium": "#f5a524", "low": "#f0c000", "info": "#3aa675"}


def compute_score(findings: list[Finding]) -> int:
    score = 100
    for f in findings:
        score -= SEVERITY_WEIGHT[f.severity]
    return max(0, score)


def _embed_image(path: str | None) -> str:
    if not path or not Path(path).exists():
        return ""
    data = base64.b64encode(Path(path).read_bytes()).decode()
    return f'<img class="shot" src="data:image/png;base64,{data}" alt="screenshot" />'


def render_html(result: RunResult) -> str:
    score = compute_score(result.findings)
    by_category: dict[str, list[Finding]] = {}
    for f in result.findings:
        by_category.setdefault(f.category, []).append(f)

    counts = {"high": 0, "medium": 0, "low": 0, "info": 0}
    for f in result.findings:
        counts[f.severity] += 1

    sections = []
    for category, findings in by_category.items():
        rows = []
        for f in findings:
            rows.append(f"""
            <div class="finding sev-{f.severity}">
              <div class="finding-head">
                <span class="badge" style="background:{SEVERITY_COLOR[f.severity]}">{f.severity.upper()}</span>
                <span class="finding-title">{html.escape(f.title)}</span>
              </div>
              <pre class="finding-detail">{html.escape(f.detail)}</pre>
              {_embed_image(f.screenshot)}
            </div>
            """)
        sections.append(f"""
        <section>
          <h2>{html.escape(category)}</h2>
          {"".join(rows)}
        </section>
        """)

    return f"""<!doctype html>
<html>
<head>
<meta charset="utf-8" />
<title>QA Harness Report - {html.escape(result.url)}</title>
<style>
  body {{ font-family: -apple-system, Segoe UI, Roboto, sans-serif; background: #0f1115; color: #e7e9ee; margin: 0; padding: 32px; }}
  .container {{ max-width: 900px; margin: 0 auto; }}
  .score {{ font-size: 3rem; font-weight: 700; }}
  .score.good {{ color: #3aa675; }}
  .score.warn {{ color: #f5a524; }}
  .score.bad {{ color: #e5484d; }}
  .summary {{ display: flex; gap: 16px; margin: 16px 0 32px; flex-wrap: wrap; }}
  .summary .pill {{ padding: 6px 12px; border-radius: 999px; font-size: 0.85rem; background: #1b1e27; border: 1px solid #2c3140; }}
  h2 {{ border-bottom: 1px solid #2c3140; padding-bottom: 6px; }}
  .finding {{ background: #161922; border: 1px solid #22262f; border-left-width: 4px; border-radius: 6px; padding: 12px 14px; margin: 10px 0; }}
  .finding.sev-high {{ border-left-color: #e5484d; }}
  .finding.sev-medium {{ border-left-color: #f5a524; }}
  .finding.sev-low {{ border-left-color: #f0c000; }}
  .finding.sev-info {{ border-left-color: #3aa675; }}
  .finding-head {{ display: flex; align-items: center; gap: 10px; margin-bottom: 6px; }}
  .badge {{ font-size: 0.7rem; font-weight: 700; padding: 2px 8px; border-radius: 4px; color: #0f1115; }}
  .finding-title {{ font-weight: 600; }}
  .finding-detail {{ white-space: pre-wrap; font-size: 0.85rem; color: #b7bcc7; margin: 4px 0; }}
  .shot {{ max-width: 100%; border-radius: 6px; border: 1px solid #2c3140; margin-top: 8px; }}
  a {{ color: #7aa2ff; }}
</style>
</head>
<body>
  <div class="container">
    <h1>QA Harness Report</h1>
    <p>Target: <a href="{html.escape(result.url)}">{html.escape(result.url)}</a></p>
    <div class="score {'good' if score >= 80 else 'warn' if score >= 50 else 'bad'}">{score}/100</div>
    <div class="summary">
      <span class="pill">{counts['high']} high</span>
      <span class="pill">{counts['medium']} medium</span>
      <span class="pill">{counts['low']} low</span>
      <span class="pill">{counts['info']} info</span>
    </div>
    {"".join(sections)}
  </div>
</body>
</html>"""


def write_report(result: RunResult, out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(render_html(result), encoding="utf-8")
