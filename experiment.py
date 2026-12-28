"""「木」の一変数比較。結果はネットワークを切った一時ブラウザ内で取得する。"""
import argparse
import csv
import re
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path

from draw import SITE, draw, sync_playwright, trajectory

# CSS px/s, CSS px, 倍率, 右払い終点の下方向補正（用紙高さに対する %）
CASES = {
    "base": (140, 4, 1, 0),
    "slow": (70, 4, 1, 0),
    "fast": (210, 4, 1, 0),
    "fine": (140, 2, 1, 0),
    "small": (140, 4, .97, 0),
    "sweep": (140, 4, 1, 4),
}


def metrics(text):
    patterns = {
        "score": r"([0-9]+(?:[.][0-9]+)?)\s*点\s*評価",
        "size": r"字の大きさ\s*お手本の(\d+)%",
        "offset": r"中心のずれ\s*用紙の幅の(\d+)%",
        "recall": r"お手本再現\s*(\d+)%",
        "precision": r"はみ出し少\s*(\d+)%",
        "ink": r"インク量比\s*(\d+)%",
    }
    result = {}
    for key, pattern in patterns.items():
        match = re.search(pattern, text)
        if not match:
            raise ValueError(f"結果に {key} がありません")
        result[key] = float(match[1])
    return result


def trial(page, folder, name, settings, dx=0, dy=0):
    speed, spacing, scale, sweep, *profiles = settings
    profile = profiles[0] if profiles else "base"
    if page.evaluate("navigator.onLine"):
        raise RuntimeError("オフライン試験専用です")
    paper = page.locator("canvas:visible")
    paper.wait_for()
    if not re.search(r'「木」\s*き\s*★+\s*現在\s*0画', page.locator("body").inner_text()):
        raise RuntimeError("お題または初期状態が異なります")
    strokes = trajectory("木", scale, dx, dy, sweep, profile)
    start = time.monotonic()
    draw(page, paper, strokes, spacing, speed, profile == "brush")
    elapsed = round(time.monotonic() - start, 2)
    page.get_by_text(re.compile(r"現在\s*4画")).first.wait_for()
    paper.screenshot(path=folder / f"{name}.png")
    if page.evaluate("navigator.onLine"):
        raise RuntimeError("通信が再開されたため採点を中止しました")
    page.get_by_role("button", name="採点する").click()
    page.get_by_text("インク量比", exact=True).wait_for()
    page.wait_for_timeout(1800)
    values = metrics(page.locator("body").inner_text())
    page.screenshot(path=folder / f"{name}-result.png")
    return dict(case=name, profile=profile, speed=speed, spacing=spacing, scale=scale,
                sweep=sweep, seconds=elapsed, **values)


COMBINED = {
    "combined": (140, 4, .97, 4),
    "combined_fine": (140, 2, .97, 4),
    "combined_slow": (70, 4, .97, 4),
}


ALIGNED = {
    "aligned": (90, 4, 1, 0, "aligned"),
    "aligned_slow": (55, 4, 1, 0, "aligned"),
    "aligned_fast": (160, 4, 1, 0, "aligned"),
}


PRECISE = {
    "precise": (90, 4, 1, 0, "precise"),
    "precise_slow": (55, 4, 1, 0, "precise"),
    "precise_fine": (90, 2, 1, 0, "precise"),
}


BRUSH = {
    "brush": (160, 4, 1, 0, "brush"),
    "brush_medium": (90, 4, 1, 0, "brush"),
    "brush_fast": (180, 6, 1, 0, "brush"),
}


BALANCED = {
    "balanced": (160, 4, 1, 0, "balanced"),
    "balanced_repeat": (160, 4, 1, 0, "balanced"),
    "aligned_repeat": (160, 4, 1, 0, "aligned"),
}


FITTED = {
    "fitted": (225, 7, 1, 0, "fitted"),
    "fitted_fast": (290, 8, 1, 0, "fitted"),
    "fitted_repeat": (225, 7, 1, 0, "fitted"),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    for option, cases, description in [
        ("--fitted", FITTED, "お手本との面積差を最小化した木"),
        ("--combined", COMBINED, "縮小と払いを組み合わせて比較"),
        ("--aligned", ALIGNED, "中心線と縦画の補正を比較"),
        ("--precise", PRECISE, "断面のずれを補正して比較"),
        ("--balanced", BALANCED, "右払いの終筆を太くして再測定"),
        ("--brush", BRUSH, "左払いの速度調整"),
    ]:
        group.add_argument(option, dest="cases", action="store_const", const=cases, help=description)
    cases = parser.parse_args().cases or CASES
    folder = Path("runs") / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    folder.mkdir(parents=True)
    print(folder, flush=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        context = browser.new_context(service_workers="block", viewport={"width": 950, "height": 1000})
        page = context.new_page()
        page.set_default_timeout(10000)
        page.goto(SITE, wait_until="domcontentloaded", timeout=30000)
        page.locator("canvas:visible").wait_for()
        page.evaluate("document.fonts.ready")
        context.set_offline(True)
        context.route("**/*", lambda route: route.abort())
        with (folder / "trials.csv").open("x", newline="", encoding="utf-8") as f:
            for i, (name, settings) in enumerate(cases.items()):
                if i:
                    page.get_by_role("button", name="もう一度書く").first.click()
                row = trial(page, folder, name, settings)
                if not i:
                    writer = csv.DictWriter(f, fieldnames=row.keys())
                    writer.writeheader()
                writer.writerow(row)
                f.flush()
                print(row, flush=True)
        context.close()
        browser.close()


if __name__ == "__main__":
    main()
