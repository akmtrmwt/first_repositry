"""Search handwriting paths on a local Chromium canvas."""
import argparse
import base64
import json
import math
import random
import shutil
from pathlib import Path

import numpy as np
from playwright.sync_api import sync_playwright

from draw import GLYPHS, PROFILES
from local_score import base_width, mouse_widths, renderer, replay
from skeleton import geometry

SIDE = 344
SPEED = 225
GAP = 7


def samples(paths, speed=SPEED, spacing=GAP, side=SIDE, char="木"):
    if not all(math.isfinite(v) and v > 0 for v in (speed, spacing, side)):
        raise ValueError("速度、補間間隔、用紙サイズは正の有限値で指定してください")
    strokes = []
    elapsed = 0
    for path in paths:
        x, y = path[0]
        points = [dict(x=x/100, y=y/100, t=elapsed)]
        for a, b in zip(path, path[1:]):
            length = math.dist(a, b)*side/100
            steps = max(1, math.ceil(length/spacing))
            for j in range(1, steps+1):
                elapsed += 1000*length/steps/speed
                u, v = [(p+(q-p)*j/steps)/100 for p, q in zip(a, b)]
                if math.hypot(u-points[-1]["x"], v-points[-1]["y"]) >= .0025:
                    points.append(dict(x=u, y=v, t=elapsed))
        strokes.append(points)
    return dict(char=char, mode="full", legacy=False, strokes=strokes)


def objective(handle, char="木"):
    # Evaluate only the fixed-width path branch during search, then replay finalists.
    source = samples(GLYPHS[char], char=char)
    source["strokes"] = [mouse_widths(s, base_width(char)) for s in source["strokes"]]
    ref = handle.evaluate("(render, data) => render(data).ref", source)
    box = np.array(ref["bounds"])
    target = box * (179.2/max(box))
    mask = np.array(ref["pixels"]).reshape(128, 128)/255
    mask[mask <= .08] = 0

    def evaluate(paths):
        data = samples(paths, char=char)
        if data["strokes"][-1][-1]["t"] > 8200:
            return 0
        data["strokes"] = [mouse_widths(s, base_width(char)) for s in data["strokes"]]
        encoded, bounds, wobble = handle.evaluate("""(render, data) => {
            const {path,wobble}=render(data);
            return [btoa(String.fromCharCode(...path.pixels)),path.bounds,wobble];
        }""", data)
        pixels = np.frombuffer(base64.b64decode(encoded), dtype=np.uint8).reshape(128, 128)/255
        return geometry(mask, pixels, target, np.array(bounds), 0)*(1-wobble)
    return evaluate, target


def validate(handle, paths, char="木"):
    """Use unmodified full scores, ranking by worst case, then mean."""
    results = [replay(handle, samples(paths, speed, char=char), True)["score"]
               for speed in (180, SPEED, 280)]
    return min(results), sum(results)/len(results)


def align(paths, bounds):
    """Fit the control-point box to the glyph, allowing for round caps."""
    points = np.concatenate(paths)
    center = (points.max(axis=0) + points.min(axis=0))/2
    span = np.ptp(points, axis=0)
    desired = np.maximum(1, bounds*100/256 - 3.8)
    scale = desired / np.maximum(span, 1)
    scale[span < 1] = 1
    return [((np.array(line)-center)*scale+50).round(2).tolist() for line in paths]


def search(handle, seed, rounds, output, initial, char="木"):
    rng = random.Random(seed)
    evaluate, target = objective(handle, char)
    base = PROFILES[initial] if char == "木" else GLYPHS[char]
    start = [[list(p) for p in line] for line in base]
    if char != "木":
        start = align(start, target)
    best = evaluate(start)
    current = start
    output.parent.mkdir(parents=True, exist_ok=True)
    finalists = [start] if char == "木" else [base, start]
    for i in range(rounds):
        candidate = [[p.copy() for p in line] for line in current]
        line = rng.choice(candidate)
        center = rng.randrange(len(line))
        radius = rng.choice([1, 1, 2, 3])
        sigma = rng.choice([.12, .25, .5, .85])
        shift = [rng.gauss(0, sigma) for _ in range(2)]
        for j, point in enumerate(line):
            weight = max(0, 1-abs(j-center)/radius)
            for axis in (0, 1):
                point[axis] = round(point[axis]+weight*shift[axis], 2)
        valid = all(math.dist(p, q) <= 2.5 for a, b in zip(candidate, start)
                    for p, q in zip(a, b))
        value = evaluate(candidate) if valid else 0
        if value > best:
            current, best = candidate, value
            print(i, round(value*100, 4), flush=True)
        if (i+1) % 400 == 0 and current != finalists[-1]:
            finalists.append(current)
    if current != finalists[-1]:
        finalists.append(current)
    winner = max(finalists, key=lambda paths: validate(handle, paths, char))
    output.write_text(json.dumps(winner, ensure_ascii=False)+"\n", encoding="utf8")
    return winner


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("font", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--char", choices=GLYPHS, default="木")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--rounds", type=int, default=1200)
    parser.add_argument("--initial", choices=PROFILES, help="木の初期経路（既定は fitted）")
    args = parser.parse_args()
    if args.char != "木" and args.initial:
        parser.error("--initial is only available for 木")
    if args.rounds < 1:
        parser.error("--rounds must be positive")
    if args.output.exists():
        parser.error("choose a new output path")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        handle = renderer(browser, args.font)
        char = args.char
        paths = search(handle, args.seed, args.rounds, args.output, args.initial or "fitted", char)
        for speed in (180, SPEED, 280):
            print(speed, replay(handle, samples(paths, speed, char=char), True))
        browser.close()
