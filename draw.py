"""ブラウザ上の練習欄にマウスで一文字を書く。"""
import argparse
import csv
import math
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

SITE = "https://mana11.app/bimoji/"
LOCAL = Path(__file__).with_name("practice.html")
# 用紙を 100 x 100 としたときの各画の折れ点
GLYPHS = {
    "木": [[(21, 39), (48, 37.7), (76, 36)],
          [(48, 16), (48.5, 20), (48.5, 84)],
          [(47, 39), (43, 46), (38, 52.5), (32, 59), (25, 65), (15, 72.5)],
          [(50, 38.5), (55, 45), (61, 51), (68, 57), (76, 63), (84, 68)]],
    "一": [[(13, 52), (87, 48)]],
    "十": [[(12, 42), (88, 39)], [(50, 10), (50, 90)]],
    "三": [[(23, 24), (77, 21)], [(28, 50), (72, 48)], [(12, 79), (88, 76)]],
    "日": [[(25, 14), (26, 87)], [(25, 15), (75, 13), (74, 87)],
          [(26, 49), (73, 48)], [(26, 84), (74, 83)]],
}


def trajectory(char, scale, dx, dy, sweep=0):
    if not math.isfinite(scale) or scale <= 0:
        raise ValueError("倍率には正の有限値を指定してください")
    strokes = []
    if sweep and char != "木":
        raise ValueError("払いの補正は木のみ対応")
    for i, stroke in enumerate(GLYPHS[char]):
        points = []
        for x, y in stroke:
            if i == 3 and char == "木":
                y += sweep * (x - 50) / 34
            u = (50 + (x - 50) * scale + dx) / 100
            v = (50 + (y - 50) * scale + dy) / 100
            if not (0 < u < 1 and 0 < v < 1):
                raise ValueError("描画範囲を超えています")
            points.append((u, v))
        strokes.append(points)
    return strokes


def draw(page, paper, strokes, spacing, speed=0):
    if speed < 0 or not math.isfinite(speed):
        raise ValueError("速度は0以上の有限値を指定してください")
    paper.scroll_into_view_if_needed(timeout=5000)
    box = paper.bounding_box()
    if not box or not math.isfinite(spacing) or spacing < 0.5:
        raise ValueError("描画欄または補間間隔を確認してください")
    mouse = page.mouse
    for stroke in strokes:
        start, *rest = [(box["x"] + u * box["width"], box["y"] + v * box["height"])
                        for u, v in stroke]
        mouse.move(*start)
        mouse.down()
        try:
            deadline = time.monotonic()
            for end in rest:
                steps = max(1, math.ceil(math.dist(start, end) / spacing))
                if speed:
                    interval = math.dist(start, end) / steps / speed
                    for j in range(1, steps + 1):
                        deadline += interval
                        time.sleep(max(0, deadline - time.monotonic()))
                        mouse.move(*(a + (b-a)*j/steps for a, b in zip(start, end)))
                else:
                    mouse.move(*end, steps=steps)
                start = end
        finally:
            mouse.up()


def record(args, paper):
    folder = Path("runs")
    folder.mkdir(exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    paper.screenshot(path=folder / f"{stamp}.png")
    score = ""
    if args.practice:
        score = input("画面で手動採点後、得点を入力（未採点は空欄）: ").strip()
        if score:
            score = float(score)
    with (folder / "drawings.csv").open("a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if f.tell() == 0:
            writer.writerow(["utc", "mode", "char", "scale", "dx", "dy", "spacing", "speed", "sweep", "score"])
        writer.writerow([stamp, "practice" if args.practice else "local", args.char,
                         args.scale, args.dx, args.dy, args.spacing, args.speed, args.sweep, score])
    print(folder / f"{stamp}.png")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("char", choices=GLYPHS, nargs="?", default="日")
    for name, default in dict(scale=1, dx=0, dy=0, spacing=4, speed=0, sweep=0).items():
        parser.add_argument("--" + name, type=float, default=default)
    parser.add_argument("--practice", action="store_true", help="サイトを開き、手動で採点欄を指定")
    parser.add_argument("--show", action="store_true")
    args = parser.parse_args()
    strokes = trajectory(args.char, args.scale, args.dx, args.dy, args.sweep)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"),
                                     headless=not (args.show or args.practice))
        page = browser.new_page()
        if not args.practice:
            page.set_content(LOCAL.read_text(encoding="utf-8"))
        if args.practice:
            page.goto(SITE, wait_until="domcontentloaded")
            input("個人練習の採点ページを開き、入力欄を空にして Enter: ")
            if urlsplit(page.url).hostname != "mana11.app" or urlsplit(page.url).scheme != "https":
                raise SystemExit("対象サイト外です")
            for i, canvas in enumerate(page.locator("canvas").all()):
                print(i, canvas.bounding_box())
            index = input("練習用 canvas の番号を入力すると描画します（空欄で終了）: ")
            if not index.isdecimal():
                return
            paper = page.locator("canvas").nth(int(index))
        else:
            paper = page.locator("canvas")
        draw(page, paper, strokes, args.spacing, args.speed)
        if not args.practice:
            page.get_by_text(str(len(strokes)), exact=True).wait_for(timeout=3000)
        record(args, paper)
        if args.show:
            input("Enter で終了")
        browser.close()


if __name__ == "__main__":
    main()
