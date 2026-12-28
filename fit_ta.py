"""Fit 田 from cross sections of the scoring font and search mouse paths."""
import argparse
import base64
import json
import random
import shutil
from pathlib import Path

import numpy as np
from playwright.sync_api import sync_playwright

from draw import LOCAL
from local_score import base_width, mouse_widths, renderer, score
from optimize_ki import samples


def sections(mask):
    """Measure three separated bands, excluding crossings and flared ends."""
    rows = []
    for i, row in enumerate(mask):
        edges = np.flatnonzero(np.diff(np.r_[False, row >= 128, False]))
        if len(edges) != 6:
            continue
        bands = edges.reshape(3, 2)
        widths = bands[:, 1]-bands[:, 0]
        if np.all((widths >= 4) & (widths <= 12)):
            rows.append([i+.5, *bands.mean(axis=1), *widths])
    if len(rows) < 20:
        raise ValueError("田の断面が不足しています")
    data = np.array(rows)
    lines = np.polyfit(data[:, 0], data[:, 1:4], 1).T
    return lines, np.median(data[:, 4:], axis=0)*70/104


def measure(mask):
    vertical, vw = sections(mask)
    horizontal, hw = sections(mask.T)

    def point(i, j):
        a, b = vertical[i]
        c, d = horizontal[j]
        y = (c*b+d)/(1-a*c)
        return np.round(50+(np.array([a*y+b, y])-64)*70/104, 2).tolist()

    grid = [[(0, 0), (0, 2)], [(0, 0), (2, 0), (2, 2)], [(1, 0), (1, 2)],
            [(0, 1), (2, 1)], [(0, 2), (2, 2)]]
    paths = [[point(i, j) for i, j in line] for line in grid]
    # The left vertical extends below the lower bar.
    bottom = np.nonzero(mask[:, :40] >= 128)[0].max()+1
    paths[0][-1][1] = round(50+(bottom-64)*70/104-1.9, 2)
    return paths, [vw[0], (hw[0]+vw[2])/2, vw[1], hw[1], hw[2]]


def evaluate(handle, paths, speeds, char="田"):
    data = samples(paths, char=char)
    elapsed = 0
    for i, (line, speed) in enumerate(zip(data["strokes"], speeds, strict=True)):
        start = line[0]["t"]
        for p in line:
            p["t"] = elapsed+(p["t"]-start)*225/speed
        elapsed = line[-1]["t"]
        data["strokes"][i] = mouse_widths(line, base_width(char))
    images = handle.evaluate("""(render,data) => {
        const out = render(data);
        for (const k of ['ref','ink','path'])
            out[k].pixels=btoa(String.fromCharCode(...out[k].pixels));
        return out;
    }""", data)
    for key in ("ref", "ink", "path"):
        images[key]["pixels"] = np.frombuffer(base64.b64decode(images[key]["pixels"]), dtype='uint8')
    return dict(seconds=elapsed/1000, **score(images, details=True))


def search(handle, rounds):
    old = json.loads((LOCAL.parent/"profiles/complex.json").read_text())["田"]
    data = samples(old, char="田")
    data["strokes"] = list(map(mouse_widths, data["strokes"]))
    pixels = handle.evaluate("(render,data)=>render(data).ref.pixels", data)
    paths, widths = measure(np.array(pixels).reshape(128, 128))
    print("widths", widths, flush=True)
    uniform = [225]*5
    speeds = [round(175*min(widths)/w) for w in widths]
    stages = {}
    def trial(label, route, rates):
        result = evaluate(handle, route, rates)
        if label:
            print(label, result, flush=True)
            stages[label] = dict(paths=route, speeds=rates)
        return result

    trial("previous", old, uniform)
    trial("center", paths, uniform)
    trial("speed", paths, speeds)
    rng = random.Random(7)
    for label, rates in [("single", speeds), ("double", uniform)]:
        route = [line.copy() for line in paths]
        if label == "double":
            for i in (0, 1, 2):
                (x, y), (u, v) = route[i][-2:]
                route[i][-2:] = [[x-.95, y], [u-.95, v], [u+.95, v], [x+.95, y]]
        anchor = np.array(sum(route, []))
        best = anchor.copy()
        def unpack(points):
            return [line.tolist() for line in np.split(points, np.cumsum(list(map(len, route)))[:-1])]
        def value(points):
            result = trial(None, unpack(points), rates)
            if result["seconds"] > 8.2:
                return -1
            return result["score"] + 10*result["area"]
        high = value(best)
        for _ in range(rounds):
            candidate = best.copy()
            i = rng.randrange(len(candidate))
            candidate[i, rng.randrange(2)] += rng.gauss(0, .48)
            candidate = candidate.round(2)
            if np.linalg.norm(candidate[i]-anchor[i]) <= 2:
                merit = value(candidate)
                if merit > high:
                    best, high = candidate, merit
        trial(label, unpack(best), rates)
    return stages


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("font", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--rounds", type=int, default=160)
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        stages = search(renderer(browser, args.font), args.rounds)
        args.output.write_text(json.dumps(stages, ensure_ascii=False)+"\n")
        browser.close()
