"""Windows用のルール6経路をオフラインで再描画し、保存値と得点一覧を照合する。"""
import argparse
import csv
import json
from pathlib import Path
import shutil
import statistics

from playwright.sync_api import sync_playwright

from auto_pass import check
from local_score import renderer
from site_catalog import ROOT, WINDOWS_CATALOG, check_font, load, route_id
from windows_routes import bind, read_refs


def verify_listing(rows, sheet):
    if list(rows) != [entry["char"] for entry in sheet]:
        raise ValueError("得点一覧の文字または並び順が一致しません")
    for entry in sheet:
        char = entry["char"]
        row = rows[char]
        if (entry["route_id"] != route_id(row) or float(entry["after"]) != row["score"]
                or float(entry["seconds"]) != row["seconds"]):
            raise ValueError(f"{char} の得点一覧が経路と一致しません")


def replay(render, refs, row):
    char = row["char"]
    handle = bind(render, char, refs[char])
    try:
        measured = check(handle, char, row["paths"])
    finally:
        handle.dispose()
    if measured is None:
        raise ValueError(f"{char} の経路が対戦の制限を満たしません")
    for key in ("score", "speed", "seconds", "lines", "points"):
        if measured[key] != row[key]:
            raise ValueError(f"{char} {key} 保存値 {row[key]} 再計算 {measured[key]}")
    return measured["score"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--font", type=Path, default=ROOT/"runs/model.woff2")
    parser.add_argument("--refs", type=Path, default=ROOT/"runs/windows/refs.zip")
    parser.add_argument("--custom", type=Path, default=ROOT/"runs/inv990/custom.json")
    parser.add_argument("--chars", help="再描画する文字。省略時は全文字")
    parser.add_argument("--goal", type=float, default=99.80)
    args = parser.parse_args()
    if not 0 <= args.goal <= 99.95:
        parser.error("目標点は0〜99.95で指定してください")
    check_font(args.font)
    refs, _ = read_refs(args.refs)
    refs["氏"] = json.loads(args.custom.read_text(encoding="utf8"))
    rows = load(WINDOWS_CATALOG)
    listing = ROOT/"docs/windows-scores.csv"
    with listing.open(encoding="utf-8-sig") as f:
        sheet = list(csv.DictReader(f))
    verify_listing(rows, sheet)
    chars = list(rows) if args.chars is None else list(dict.fromkeys(args.chars))
    if not chars or not set(chars) <= rows.keys() & refs.keys():
        parser.error("対象文字が空か、経路またはお手本がありません")
    scores = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        try:
            render = renderer(browser, args.font)
            for c in chars:
                scores[c] = replay(render, refs, rows[c])
                print(c, route_id(rows[c]), f"{scores[c]:.2f}", flush=True)
        finally:
            browser.close()
    # A long audit can overlap a catalog update. Never certify different inputs.
    latest = load(WINDOWS_CATALOG)
    with listing.open(encoding="utf-8-sig") as f:
        verify_listing(latest, list(csv.DictReader(f)))
    if any(latest[c] != rows[c] for c in chars):
        raise SystemExit("再描画中に対象経路が更新されました")
    below = sum(v < args.goal for v in scores.values())
    print(f"再描画 {len(scores)}/{len(rows)}字 平均 {statistics.mean(scores.values()):.3f} "
          f"最低 {min(scores.values()):.2f} 目標 {args.goal:.2f} 未達 {below}字")
    if below:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
