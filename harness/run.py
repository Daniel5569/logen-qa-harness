"""
CLI entry point.

Usage:
    python harness/run.py --url https://some-logen-app.example.com --out reports/report.html
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from checks import run_all_checks  # noqa: E402
from report import compute_score, write_report  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description="QA smoke-test harness for Logen-generated apps")
    parser.add_argument("--url", required=True, help="Base URL of the app to test")
    parser.add_argument("--out", default="reports/report.html", help="Output HTML report path")
    args = parser.parse_args()

    out_path = Path(args.out)
    screenshots_dir = out_path.parent / f"{out_path.stem}_screenshots"

    print(f"Running checks against {args.url} ...")
    result = run_all_checks(args.url, screenshots_dir)
    write_report(result, out_path)

    score = compute_score(result.findings)
    print(f"Score: {score}/100 ({len(result.findings)} findings)")
    print(f"Report written to {out_path}")


if __name__ == "__main__":
    main()
