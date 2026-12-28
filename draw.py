"""ブラウザ上の練習欄にマウスで一文字を書く。"""
import argparse
import csv
import json
import math
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

from site_catalog import lookup

SITE = "https://mana11.app/bimoji/"
LOCAL = Path(__file__).with_name("practice.html")
DENSE = json.loads((LOCAL.parent / "profiles/dense-base.json").read_text(encoding="utf8"))
# 用紙を 100 x 100 としたときの各画の折れ点
GLYPHS = {
    **DENSE,
    "田": [[(17, 23), (19, 80)], [(18, 25), (83, 22), (80, 74)],
          [(50, 25), (50, 73)], [(19, 49), (81, 47)], [(19, 74), (82, 72)]],
    "林": [[(19, 39), (43, 37)], [(33, 18), (33, 80)],
          [(32, 39), (28, 49), (22, 60), (15, 69)], [(36, 46), (43, 55)],
          [(47, 37), (77, 35)], [(61, 16), (61, 82)],
          [(60, 38), (55, 50), (48, 62), (41, 71)],
          [(62, 38), (68, 49), (76, 60), (83, 68)]],
    "時": [[(18, 26), (19, 68)], [(19, 27), (33, 26), (32, 63)],
          [(19, 44), (32, 43)], [(19, 63), (34, 62)],
          [(44, 30), (75, 29)], [(59, 16), (59, 41)], [(38, 43), (82, 40)],
          [(40, 55), (81, 53)], [(66, 47), (67, 49), (67, 81), (55, 77)],
          [(49, 61), (56, 69)]],
    "木": [[(21, 39), (48, 37.7), (76, 36)],
          [(48, 16), (48.5, 20), (48.5, 84)],
          [(47, 39), (43, 46), (38, 52.5), (32, 59), (25, 65), (15, 72.5)],
          [(50, 38.5), (55, 45), (61, 51), (68, 57), (76, 63), (84, 68)]],
    "大": [[(17, 40), (50, 38), (82, 36)],
          [(50, 15), (49, 36), (45, 51), (37, 65), (28, 74), (15, 82)],
          [(50, 39), (57, 52), (69, 68), (84, 80)]],
    "一": [[(13, 52), (87, 48)]],
    "十": [[(12, 42), (88, 39)], [(50, 10), (50, 90)]],
    "三": [[(23, 24), (77, 21)], [(28, 50), (72, 48)], [(12, 79), (88, 76)]],
    "日": [[(25, 14), (26, 87)], [(25, 15), (75, 13), (74, 87)],
          [(26, 49), (73, 48)], [(26, 84), (74, 83)]],
}


# お手本の横断面から測った中心線。縦画を折り返す設定では左右に振り分ける。
MEASURED = [
    [(22.6, 38.7), (26, 39.25), (46, 38.2), (72, 36.7), (75.7, 37)],
    [(47.2, 17.9), (48.5, 19.8), (48.5, 82.8)],
    [(47.4, 38.7), (44, 44.5), (39, 51.4), (33, 58.7), (27, 64.8),
     (21, 70.2), (16.9, 73.1)],
    [(49.6, 39.5), (54.7, 46.5), (61, 53.4), (67, 59), (73.5, 64.5),
     (79.8, 68.8), (82.2, 69.6)],
]


ALIGNED = [
    [(22.8, 38.1), (26, 38.5), (46, 37.4), (72, 35.9), (76, 36.3)],
    [(47.1, 17.1), (48, 19), (48, 82.3), (49, 83.1), (49, 19)],
    [(47.6, 38.3), (44, 44.1), (39, 51.1), (33, 58.2), (27, 64.2),
     (21, 69.7), (16.9, 72.7)],
    [(49.5, 38.5), (55, 45.9), (61, 52.6), (67, 58.1), (74, 63.9),
     (80, 68.1), (83, 69.4)],
]

PROFILES = {
    "optimized": json.loads((LOCAL.parent / "profiles/optimized.json").read_text(encoding="utf8")),
    "fitted": [
        [(22.53, 37.9), (24.98, 38.49), (38.01, 37.72), (65.02, 36.2), (73.62, 35.42),
         (75.53, 36.41), (70.0, 36.35), (43.0, 38.09), (26.0, 38.84), (23.58, 38.54)],
        [(46.87, 17.1), (47.85, 19.23), (47.86, 76.02), (47.41, 81.56), (48.83, 82.92),
         (48.83, 18.31), (47.5, 17.51)],
        [(46.94, 38.22), (44.19, 43.61), (40.13, 49.64), (36.87, 53.77), (32.07, 59.21),
         (27.06, 64.18), (21.05, 69.36), (17.4, 71.9)],
        [(49.28, 38.67), (54.99, 46.09), (60.98, 52.32), (66.03, 57.06), (72.07, 62.01),
         (79.86, 67.38), (82.63, 68.7), (80.14, 69.11), (72.98, 63.71), (65.95, 57.81),
         (59.97, 51.83), (54.07, 44.94)],
    ],
    "measured": MEASURED,
    "wide": [
        MEASURED[0],
        [(47.2, 17.9), (48.1, 19.8), (48.1, 82.4), (48.9, 83), (48.9, 19.7)],
        *MEASURED[2:],
    ],
    "aligned": ALIGNED,
    "balanced": [
        [(22.5, 38.1), (26, 38.6), (46, 37.5), (73.3, 35.9), (76, 36.4)],
        [(46.9, 17), (48.05, 19.4), (48.05, 82.4), (49.1, 83), (49.1, 19)],
        [(47.5, 38.2), (44, 44.1), (39, 51.2), (33, 58.2), (27, 64.1),
         (21, 69.4), (16.9, 72.6)],
        [(49.4, 38.6), (55, 45.9), (61, 52.6), (67, 58.3), (74, 64.1),
         (80.2, 68.5), (83, 69.3), (80.5, 69.1), (75, 64.9)],
    ],
    "brush": [
        *ALIGNED[:2],
        [(47.6, 38.3), (44, 44.2), (39, 51.2), (33, 58.2),
         (27, 64.2), (21, 69.7), (16.5, 72.8)],
        ALIGNED[3],
    ],
    "precise": [
        [(22.8, 38.3), (26, 38.8), (46, 37.6), (72, 36.1), (76, 36.3)],
        [(47.4, 17.1), (48.3, 19), (48.3, 82.3), (49.3, 83.1), (49.3, 19)],
        [(47.6, 38.3), (44, 44.3), (39, 51.4), (33, 58.4), (27, 64.2),
         (21, 69.7), (16.9, 72.7)],
        [(49.5, 38.5), (55, 45.9), (61, 52.6), (67, 58.1), (74, 63.9),
         (80, 68.1), (83, 69.4)],
    ],
}


TA_PROFILES = json.loads((LOCAL.parent / "profiles/ta.json").read_text(encoding="utf8"))


def trajectory(char, scale, dx, dy, sweep=0, profile="base"):
    glyph = GLYPHS.get(char)
    if profile == "site":
        glyph = lookup(char)["paths"]
    elif glyph is None:
        raise ValueError("この字は --profile site で描画してください")
    elif profile == "ta":
        if char != "田":
            raise ValueError("ta は田専用です")
        glyph = TA_PROFILES["double"]["paths"]
    elif profile == "optimized" and char != "木":
        for filename in ("others.json", "complex.json", "dense.json"):
            profiles = json.loads((LOCAL.parent / "profiles" / filename).read_text(encoding="utf8"))
            if char in profiles:
                glyph = profiles[char]
                break
        else:
            raise ValueError(f"{char} の最適化済み経路がありません")
    elif profile != "base":
        if char != "木" or sweep or profile not in PROFILES:
            raise ValueError("この文字・払い補正の組み合わせには未対応です")
        glyph = PROFILES[profile]
    if not math.isfinite(scale) or scale <= 0:
        raise ValueError("倍率には正の有限値を指定してください")
    strokes = []
    if sweep and char != "木":
        raise ValueError("払いの補正は木のみ対応")
    for i, stroke in enumerate(glyph):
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


def draw(page, paper, strokes, spacing, speed=0, taper=False):
    speeds = speed if isinstance(speed, list) else [speed]*len(strokes)
    if len(speeds) != len(strokes) or any(v < 0 or not math.isfinite(v) for v in speeds):
        raise ValueError("速度は0以上の有限値を指定してください")
    paper.scroll_into_view_if_needed(timeout=5000)
    box = paper.bounding_box()
    if not box or not math.isfinite(spacing) or spacing < 0.5:
        raise ValueError("描画欄または補間間隔を確認してください")
    mouse = page.mouse
    for index, stroke in enumerate(strokes):
        speed = speeds[index]
        start, *rest = [(box["x"] + u * box["width"], box["y"] + v * box["height"])
                        for u, v in stroke]
        mouse.move(*start)
        mouse.down()
        try:
            deadline = time.monotonic()
            for segment, end in enumerate(rest):
                # 左払いの最後だけ速く動かし、筆先を細くする。
                flick = taper and index == 2 and segment >= len(rest) - 2
                gap = 12 if flick else spacing
                steps = max(1, math.ceil(math.dist(start, end) / gap))
                if speed and not flick:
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
    if args.profile != "base":
        stamp += "-" + args.profile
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
    parser.add_argument("char", nargs="?", default="日", help="漢字1文字")
    for name, default in dict(scale=1, dx=0, dy=0, spacing=None, speed=None, sweep=0).items():
        parser.add_argument("--" + name, type=float, default=default)
    parser.add_argument("--profile", choices=["base", "site", "ta", *PROFILES], default="base")
    parser.add_argument("--practice", action="store_true", help="サイトを開き、手動で採点欄を指定")
    parser.add_argument("--show", action="store_true")
    args = parser.parse_args()
    if args.profile == "site":
        try:
            plan = lookup(args.char)
        except ValueError as exc:
            parser.error(str(exc))
        if args.speed is None:
            args.speed = plan["speed"]
    elif args.char not in GLYPHS:
        parser.error("この字は --profile site で描画してください")
    if args.spacing is None:
        args.spacing = 7 if args.profile in ("optimized", "ta", "site") else 4
    if args.speed is None:
        args.speed = 0
        if args.profile == "optimized":
            args.speed = 300 if args.char in DENSE else 225
        if args.profile == "ta":
            args.speed = TA_PROFILES["double"]["speeds"]
    strokes = trajectory(args.char, args.scale, args.dx, args.dy, args.sweep, args.profile)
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
        if args.profile in ("optimized", "ta", "site") and not args.practice:
            paper.evaluate("canvas => canvas.style.width = '344px'")
        draw(page, paper, strokes, args.spacing, args.speed, args.profile == "brush")
        if not args.practice:
            page.get_by_text(str(len(strokes)), exact=True).wait_for(timeout=3000)
        record(args, paper)
        if args.show:
            input("Enter で終了")
        browser.close()


if __name__ == "__main__":
    main()
