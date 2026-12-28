"""Replay a string of site glyphs in an offline browser and report local scores."""
import argparse
import json
import shutil
from pathlib import Path

from playwright.sync_api import sync_playwright

from benchmark_ki import practice_page, run
from local_score import renderer
from site_catalog import check_font, duel_catalog, load


def practice(font, rows, chars, save=None, show=False):
    check_font(font)
    missing = sorted(set(chars)-rows.keys())
    if missing or not chars:
        raise ValueError("配布フォントの対象文字を指定してください " + "".join(missing))
    if save:
        save.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"), headless=not show)
        handle = renderer(browser, font)
        page = practice_page(browser)
        for i, char in enumerate(chars):
            row = rows[char]
            path = save/f"{i:04d}-{char}.json" if save else None
            result = run(page, handle, row["paths"], row["speed"], path, char, mode="timed")
            yield dict(char=char, predicted=row["score"], **result)
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("font", type=Path)
    parser.add_argument("chars", help="1文字ずつ描画する漢字列")
    parser.add_argument("--save", type=Path)
    parser.add_argument("--show", action="store_true")
    args = parser.parse_args()
    try:
        for result in practice(args.font, load(duel_catalog()), args.chars, args.save, args.show):
            print(json.dumps(result, ensure_ascii=False), flush=True)
    except (ValueError, OSError) as error:
        parser.error(str(error))
