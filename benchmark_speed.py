"""Measure real pointer delivery on the local practice sheet under duel rules 6."""
import argparse
import csv
import math
import platform
import shutil
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

from benchmark_ki import practice_page
from diagnose_asai import font_file
from draw import draw
from local_score import renderer, replay
from optimize_ki import GAP, SIDE, samples
from site_catalog import MAX_ROUTE_SPEED, WINDOWS_CATALOG, load
from windows_routes import bind, read_refs, uses_custom_model


def compare_points(planned, actual):
    if list(map(len, planned)) != list(map(len, actual)):
        return None
    return max((SIDE * math.hypot(a["x"]-b["x"], a["y"]-b["y"])
                for p, q in zip(planned, actual) for a, b in zip(p, q)), default=0)


def trial(page, handle, row, speed):
    char = row["char"]
    expected = samples(row["paths"], speed=speed, char=char)["strokes"]
    paths = [[(x/100, y/100) for x, y in line] for line in row["paths"]]
    page.get_by_role("button").click()
    page.evaluate("window.lines = []")
    paper = page.locator("canvas")
    start = time.monotonic()
    draw(page, paper, paths, GAP, speed)
    seconds = time.monotonic()-start
    actual = page.evaluate("window.lines")
    error = compare_points(expected, actual)
    planned_score = replay(handle, dict(char=char, mode="timed", strokes=expected),
                           rebuild=True)["score"]
    complete = len(actual) == len(paths) and all(len(line) >= 2 for line in actual)
    score = None
    if complete:
        score = replay(handle, dict(char=char, mode="timed", strokes=actual), rebuild=True)["score"]
    return dict(char=char, speed=speed, seconds=round(seconds, 3),
                expected=sum(map(len, expected)), received=sum(map(len, actual)),
                max_error_px=None if error is None else round(error, 5),
                predicted=row["score"], planned_score=planned_score, score=score,
                input_delta=None if score is None else round(score-planned_score, 2),
                delta=None if score is None else round(score-row["score"], 2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chars", default="千曜山")
    parser.add_argument("--speeds", nargs="+", type=int, default=[285, 400, 570, MAX_ROUTE_SPEED])
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--refs", type=Path)
    parser.add_argument("--font", type=Path)
    parser.add_argument("--show", action="store_true")
    args = parser.parse_args()
    rows = load(WINDOWS_CATALOG)
    if not args.chars or any(c not in rows or uses_custom_model(rows[c]) for c in args.chars):
        parser.error("配布フォントの文字を指定してください（専用お手本の氏を除く）")
    if args.repeat < 1 or not all(0 < v <= MAX_ROUTE_SPEED for v in args.speeds):
        parser.error(f"速度は1～{MAX_ROUTE_SPEED}、回数は1以上で指定してください")
    refs = read_refs(args.refs)[0] if args.refs else None
    if refs is not None and not set(args.chars) <= refs.keys():
        parser.error("指定した文字のお手本がありません")
    font = font_file(args.font)
    output = Path("runs") / datetime.now().strftime("speed-%Y%m%d-%H%M%S-%f.csv")
    output.parent.mkdir(exist_ok=True)
    print(output, flush=True)
    print("文字 速度(px/秒) 所要秒 受信点/予定点 最大誤差(px) 予定点数 実測点数 入力差 対戦予測との差")
    with sync_playwright() as pw, output.open("x", encoding="utf-8-sig", newline="") as f:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"), headless=not args.show)
        render = renderer(browser, font)
        page = practice_page(browser)
        writer = None
        for c in args.chars:
            ref = refs[c] if refs else render.evaluate("""(render, char) => {
                const ref = render({char, strokes:[[{x:.5,y:.5,width:.029}]]}).ref;
                return {...ref, pixels:Array.from(ref.pixels)};
            }""", c)
            handle = bind(render, c, ref)
            for n in range(args.repeat):
                for speed in args.speeds:
                    data = trial(page, handle, rows[c], speed)
                    data.update(os=platform.system(), chromium=browser.version, run=n+1,
                                reference="Windows ZIP" if refs else "local", headed=args.show)
                    if writer is None:
                        writer = csv.DictWriter(f, fieldnames=data.keys(), lineterminator="\n")
                        writer.writeheader()
                    writer.writerow(data)
                    f.flush()
                    print(c, speed, data["seconds"], f"{data['received']}/{data['expected']}",
                          data["max_error_px"], data["planned_score"], data["score"],
                          data["input_delta"], data["delta"], flush=True)
            handle.dispose()
        browser.close()


if __name__ == "__main__":
    main()
