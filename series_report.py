"""Play the existing monthly account with one compact report per match."""
import argparse
from contextlib import redirect_stdout
from decimal import Decimal
import os
from pathlib import Path
import re
import sys

from playwright.sync_api import sync_playwright

from duel import open_profile, run_series
from duel_history import data_dir
from site_catalog import WINDOWS_CATALOG, load_duel


def scoreboard(report):
    predicted = {(r["index"], r["char"]): Decimal(str(r["predicted"]))
                 for r in report["rounds"] if "predicted" in r}
    lines = ["文字 予想 実得点 差（実得点−予想） 相手"]
    estimates = []
    for label in report.get("scores", []):
        match = re.search(r"(\d+)字目「(.)」\s*自分\s*([\d.]+)点", label or "")
        if not match:
            continue
        index, char, actual = match.groups()
        actual = Decimal(actual)
        other = re.search(r"相手\s*([\d.]+)点", label)
        opponent = f"{Decimal(other[1]):.2f}" if other else "—"
        value = predicted.get((int(index), char))
        guess = delta = "—"
        if value is not None:
            estimates.append(value)
            guess = f"{value:.2f}"
            delta = f"{actual-value:+.2f}"
        lines.append(f"{char} {guess} {actual:.2f} {delta} {opponent}")
    totals = re.search(r"自分\s*([\d.]+)\s*対\s*相手\s*([\d.]+)", report["total"])
    if totals:
        mine, opponent = map(Decimal, totals.groups())
        guess = delta = "—"
        if len(estimates) == len(report["scores"]) == len(predicted) == 5:
            guess = f"{sum(estimates):.2f}"
            delta = f"{mine-sum(estimates):+.2f}"
        lines.append(f"合計 {guess} {mine:.2f} {delta} {opponent:.2f}")
    else:
        lines.append(report["total"])
    lines.append(report["result"])
    return "\n".join(lines)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--require-name", required=True)
    p.add_argument("--initial-rating", type=int)
    p.add_argument("--matches", type=int)
    p.add_argument("--headless", action="store_true")
    p.add_argument("--catalog", type=Path, default=WINDOWS_CATALOG)
    args = p.parse_args()
    if not args.require_name.strip() or (args.matches is not None and args.matches < 1):
        p.error("名前と試合数を確認してください")
    root = data_dir()
    if not (root/"chromium").is_dir():
        p.error("既存の対戦プロフィールがありません")
    out = sys.stdout
    count = 0
    rows = {}

    def prepare(page):
        field = page.get_by_label("月間ランキング名", exact=True)
        if field.count() != 1 or field.input_value() != args.require_name:
            raise SystemExit("ランキング名が一致しないため申し込みません")
        if count == 0 and args.initial_rating is not None:
            rating = page.locator(".brush-rating strong").inner_text().strip()
            if rating != str(args.initial_rating):
                raise SystemExit("開始レートが一致しないため申し込みません")
        new = load_duel(args.catalog)
        rows.update(new)

    def announce(report):
        nonlocal count
        count += 1
        print(f"第{count}戦\n{scoreboard(report)}", file=out, flush=True)

    with sync_playwright() as pw, open(os.devnull, "w") as quiet, redirect_stdout(quiet):
        context = open_profile(pw, root, not args.headless)
        try:
            page = context.pages[0] if context.pages else context.new_page()
            run_series(page, rows, root, None, args.matches, before_match=prepare,
                       after_match=announce)
        finally:
            context.close()


if __name__ == "__main__":
    main()
