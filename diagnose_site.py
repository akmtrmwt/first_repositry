"""Recalculate saved timed predictions and export scoring losses in points."""
import argparse
import csv
import shutil
from pathlib import Path

from playwright.sync_api import sync_playwright

from local_score import renderer
from site_catalog import CATALOG, check_font, load
from site_routes import measure


def diagnose(handle, row):
    report = {}
    result = measure(handle, row["char"], row["paths"], report=report)
    if result["score"] != row["score"]:
        raise ValueError(f"{row['char']} predicted {row['score']}, replayed {result['score']}")
    return dict(char=row["char"], score=row["score"], source=row["source"],
                **{k: round(float(v), 4) if isinstance(v, float) else v
                   for k, v in report.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("font", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--catalog", type=Path, default=CATALOG)
    parser.add_argument("--limit", type=float, default=95)
    args = parser.parse_args()
    check_font(args.font)
    rows = sorted(load(args.catalog).values(), key=lambda row: row["score"])
    with sync_playwright() as pw, args.output.open("x", encoding="utf8", newline="") as out:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        handle = renderer(browser, args.font)
        writer = None
        for row in rows:
            if row["score"] > args.limit:
                break
            record = diagnose(handle, row)
            if writer is None:
                writer = csv.DictWriter(out, fieldnames=list(record), lineterminator="\n")
                writer.writeheader()
            writer.writerow(record)
            out.flush()
        browser.close()
