"""Benchmark actual pointer events on the local practice sheet, without network access."""
import argparse
import json
import shutil
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

from draw import DENSE, GLYPHS, LOCAL, PROFILES, draw
from local_score import renderer, replay
from optimize_ki import GAP, SIDE, SPEED


def run(page, handle, paths, speed, save=None, char="木", details=False, mode="full"):
    page.get_by_role("button").click()
    paper = page.locator("canvas")
    page.evaluate("window.lines = []")
    normalized = [[(x/100, y/100) for x, y in line] for line in paths]
    start = time.monotonic()
    draw(page, paper, normalized, GAP, speed)
    seconds = time.monotonic()-start
    strokes = page.evaluate("window.lines")
    if len(strokes) != len(paths) or any(len(line) < 2 for line in strokes):
        raise RuntimeError("Incomplete drawing")
    data = dict(mode=mode, legacy=False, char=char, strokes=strokes)
    if save:
        save.write_text(json.dumps(data, ensure_ascii=False), encoding="utf8")
    result = replay(handle, data, rebuild=True, details=details)
    return dict(speed=speed, seconds=round(seconds, 3), points=sum(map(len, strokes)), **result)


def practice_page(browser):
    page = browser.new_page(offline=True, viewport={"width": 950, "height": 1000})
    page.set_content(LOCAL.read_text(encoding="utf8"))
    page.locator("canvas").evaluate("""(paper, side) => {
        paper.style.width = side+'px';
        function record(e) {
            const r = paper.getBoundingClientRect();
            const x = (e.clientX-r.left)/r.width, y = (e.clientY-r.top)/r.height;
            const line = window.lines.at(-1), last = line.at(-1);
            if (!last || Math.hypot(last.x-x,last.y-y) >= .0025)
                line.push({x,y,t:performance.now()});
        }
        paper.addEventListener('pointerdown', e => {window.lines.push([]);record(e)});
        paper.addEventListener('pointermove', e => {if (e.buttons & 1) record(e)});
    }""", SIDE)
    return page


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("font", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--save", type=Path, help="保存するローカル入力記録のフォルダ")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--ta", action="store_true", help="田の中心線・速度・探索結果を比較")
    group.add_argument("--batch", action="store_true", help="文字別の軌跡を初期値と比較")
    parser.add_argument("--char", choices=GLYPHS, help="--batch の対象を1文字に限定")
    args = parser.parse_args()
    if args.char and not args.batch:
        parser.error("--char requires --batch")
    if args.save:
        args.save.mkdir(exist_ok=True, parents=True)
    paths = json.loads(args.candidate.read_text())
    if args.char:
        if args.char not in paths:
            parser.error("candidate does not contain the selected character")
        paths = {args.char: paths[args.char]}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        handle = renderer(browser, args.font)
        page = practice_page(browser)
        if args.ta:
            for name, stage in paths.items():
                save = args.save / f"ta-{Path(name).name}.json" if args.save else None
                result = run(page, handle, stage["paths"], stage["speeds"], save, "田", True)
                print(json.dumps(dict(profile=name, **result)), flush=True)
            browser.close()
            return
        if args.batch:
            cases = [(char, 300 if char in DENSE else SPEED, GLYPHS[char], route)
                     for char, route in paths.items()]
        else:
            cases = [("木", speed, PROFILES["fitted"], paths) for speed in (SPEED, 180, 280)]
        for char, speed, baseline, candidate in cases:
            base_name = "base" if args.batch else "fitted"
            prefix = char + "-" if args.batch else ""
            for name, route in ((base_name, baseline), ("candidate", candidate)):
                save = args.save / f"{prefix}{name}-{speed}.json" if args.save else None
                result = run(page, handle, route, speed, save, char, details=char in DENSE)
                row = dict(profile=name, **result)
                if args.batch:
                    row = dict(char=char, **row)
                print(json.dumps(row, ensure_ascii=False), flush=True)
        browser.close()


if __name__ == "__main__":
    main()
