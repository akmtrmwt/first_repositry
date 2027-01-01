"""Build offline mouse routes for the pinned site font."""
import argparse
import base64
import copy
import json
import math
import random
import shutil
from pathlib import Path

import numpy as np
from playwright.sync_api import sync_playwright
from scipy.ndimage import shift

from draw import GLYPHS, trajectory
from local_score import mouse_widths, renderer, score
from optimize_ki import samples
from site_catalog import CHARS, TIMED_WIDTH, MAX_ROUTE_SPEED, check_font, route_length, validate
from skeleton import thin


def skeleton_edges(pixels):
    """Trace maximal chains without merging across a junction, including cycles."""
    dots = set(zip(*np.nonzero(pixels.T)))
    edges = {}
    for x, y in dots:
        edges[x, y] = {(x+i, y+j) for i in (-1, 0, 1) for j in (-1, 0, 1)
                       if (i or j) and (x+i, y+j) in dots
                       and not (i and j and ((x+i, y) in dots or (x, y+j) in dots))}
    nodes = {p for p in dots if len(edges[p]) != 2}
    lines = []
    for p in sorted(dots, key=lambda v: (v not in nodes, v[1], v[0])):
        while edges[p]:
            line = [p]
            while edges[line[-1]]:
                a = line[-1]
                b = min(edges[a])
                edges[a].remove(b)
                edges[b].remove(a)
                line.append(b)
                if b in nodes:
                    break
            lines.append(line)
    return lines


def chains(mask):
    """Split the skeleton at branch points, then join through straight crossings."""
    lines = skeleton_edges(thin(mask))
    # Collapse short links between junctions so both axes of a cross can continue.
    junctions = {}
    for line in lines:
        for p in (line[0], line[-1]):
            junctions[p] = junctions.get(p, 0)+1
    groups = {p: {p} for p in junctions}
    for line in lines:
        a, b = line[0], line[-1]
        if len(line) <= 4 and min(junctions[a], junctions[b]) >= 3:
            group = groups[a] | groups[b]
            for p in group:
                groups[p] = group
    lines = [line for line in lines if len(line) >= 4 and
             (len(line) > 4 or groups[line[0]] != groups[line[-1]])]
    for i, line in enumerate(lines):
        if not line:
            continue
        for end in (0, -1):
            while True:
                line = lines[i]
                p = line[end]
                v = np.subtract(line[min(6, len(line)-1) if end == 0 else -min(7, len(line))], p)
                options = []
                for j, other in enumerate(lines):
                    if not other or i == j:
                        continue
                    for k in (0, -1):
                        if other[k] in groups[p]:
                            w = np.subtract(other[min(6, len(other)-1) if k == 0 else -min(7, len(other))], other[k])
                            cosine = np.dot(v, w)/max(1, np.linalg.norm(v)*np.linalg.norm(w))
                            if cosine < -.55:
                                options.append((cosine, j, k))
                if not options:
                    break
                _, j, k = min(options)
                other = lines[j] if k != end else lines[j][::-1]
                lines[i] = other+line if end == 0 else line+other
                lines[j] = []
    return [line for line in lines if line]


def reduce_line(pts, tolerance):
    a, b = pts[0], pts[-1]
    d = b-a
    t = np.clip((pts-a)@d/max(d@d, 1e-8), 0, 1)
    dist = np.linalg.norm(pts-a-t[:, None]*d, axis=1)
    i = dist.argmax()
    if dist[i] <= tolerance:
        return [a, b]
    return reduce_line(pts[:i+1], tolerance)[:-1]+reduce_line(pts[i:], tolerance)


def trace(mask, tolerance=1.15):
    routes = []
    for line in chains(mask):
        pts = np.array(line, dtype=float)
        pts[1:-1] = (pts[:-2]+2*pts[1:-1]+pts[2:])/4
        simple = np.array(reduce_line(pts, tolerance))
        if len(simple) == 2 and math.dist(*simple) < 2:
            continue
        if sum(simple[-1]) < sum(simple[0]):
            simple = simple[::-1]
        routes.append(((simple-63.5)*70/104+50).round(2).tolist())
    if not routes:
        raise ValueError("empty skeleton")
    return routes


def estimate(paths, *, limit=7.3, speed=None):
    if not 0 < limit <= 9:
        raise ValueError("描画時間の上限は9秒です")
    length = route_length(paths)
    if speed is None:
        speed = max(285, math.ceil(length/max(4, limit-.05*len(paths))))
    elif not 0 < speed <= MAX_ROUTE_SPEED:
        raise ValueError("描画速度が範囲外です")
    return speed, length/speed + .05*len(paths)


def measure(handle, char, routes, *, report=None, limit=7.3, speed=None):
    speed, seconds = estimate(routes, limit=limit, speed=speed)
    data = samples(routes, speed=speed, char=char)
    data["mode"] = "timed"
    data["strokes"] = [mouse_widths(line, TIMED_WIDTH) for line in data["strokes"]]
    payload = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    images = handle.evaluate("""(render, text) => {
        const data = JSON.parse(text);
        const out = render(data);
        for (const k of ['ref','ink','path'])
            out[k].pixels=btoa(String.fromCharCode(...out[k].pixels));
        return out;
    }""", payload)
    for k in ("ref", "ink", "path"):
        images[k]["pixels"] = np.frombuffer(base64.b64decode(images[k]["pixels"]), dtype=np.uint8)
    result = score(images, report=report)
    return dict(speed=speed, seconds=round(seconds, 3), lines=len(routes),
                points=sum(map(len, data["strokes"])), **result)


def reference(handle, char):
    encoded = handle.evaluate("""(render,char) => btoa(String.fromCharCode(...render({
        char,strokes:[[{x:.5,y:.5,width:.029}]]}).ref.pixels))""", char)
    return np.frombuffer(base64.b64decode(encoded), dtype=np.uint8).reshape(128, 128)/255


def refine(handle, row):
    """Try a different thinning threshold and simplify at a different scale."""
    if row["score"] >= 90:
        return row
    char = row["char"]
    mask = reference(handle, char)
    for threshold, tolerance in ((.28, .85), (.62, 1.35), (.5, .65), (.75, 1.05)):
        paths = trace(mask >= threshold, tolerance)
        result = measure(handle, char, paths)
        if result["score"] > row["score"]:
            row = dict(char=char, source=f"trace-{threshold}", paths=paths, **result)
        if row["score"] >= 93:
            break
    return row


def tune(handle, row):
    """Rescale and perturb weak routes, retaining only improvements."""
    if row["score"] >= 90:
        return row
    rng = random.Random(7)
    for step in range(28):
        if step < 3:
            points = np.concatenate(row["paths"])
            middle = (points.min(axis=0)+points.max(axis=0))/2
            scale = (1, 1.025, 1.05)[step]
            trial = [((np.array(line)-middle)*scale+50).round(2).tolist()
                     for line in row["paths"]]
        else:
            trial = copy.deepcopy(row["paths"])
            line = rng.choice(trial)
            point = rng.choice(line)
            axis = rng.randrange(2)
            point[axis] = round(point[axis]+rng.gauss(0, .5), 2)
        result = measure(handle, row["char"], trial)
        if result["score"] > row["score"]:
            row = dict(char=row["char"], source="tuned", paths=trial, **result)
        if row["score"] >= 92:
            break
    return row


def adjust(handle, row):
    """Compare small changes in aspect ratio for remaining low scores."""
    if row["score"] >= 90:
        return row
    original = row["paths"]
    for x, y in ((1.02, 1), (1, 1.02), (1.04, 1.04), (.98, 1.02), (1.03, .98),
                 (.975, .975), (1.05, 1.025), (1.025, 1.05), (1.06, 1.06)):
        trial = [((np.array(line)-50)*[x, y]+50).round(2).tolist() for line in original]
        result = measure(handle, row["char"], trial)
        if result["score"] > row["score"]:
            row = dict(char=row["char"], source="scaled", paths=trial, **result)
        if row["score"] >= 92:
            break
    return row


def polish(handle, row):
    """Retry borderline crossings with the sampling grid shifted by half a pixel."""
    if row["score"] >= 90:
        return row
    mask = reference(handle, row["char"])
    for dx, dy in ((.5, .5), (.5, 0), (0, .5), (0, 0)):
        shifted = shift(mask, (dy, dx), order=1)
        for threshold in (.45, .65, .3, .8):
            for tol in (.95, 1.65):
                paths = trace(shifted >= threshold, tol)
                trial = [((np.array(line)-[dx*70/104, dy*70/104]-50)*1.025+50).round(2).tolist()
                         for line in paths]
                result = measure(handle, row["char"], trial)
                if result["score"] > row["score"]:
                    row = dict(char=row["char"], source="resampled", paths=trial, **result)
                if row["score"] >= 91:
                    return row
    return row


def ichi_return(handle, gap=2.65, rounds=500):
    """Trace both edges of 一 with one continuous press on the timed sheet."""
    center = [(17, 51.55), (19, 51.7), (30, 51.2), (45, 50.6),
              (57, 50), (71, 49.2), (81, 48.75), (83, 49)]
    upper = [[x, round(y-gap/2, 2)] for x, y in center]
    lower = [[x, round(y+gap/2, 2)] for x, y in reversed(center)]
    search = Path(__file__).with_name("search_site.js").read_text(encoding="utf8")
    return handle.evaluate(search, dict(char="一", paths=[upper+lower], rounds=rounds))


def build(handle, chars, output):
    with output.open("x", encoding="utf8") as f:
        for n, char in enumerate(chars):
            mask = reference(handle, char)
            options = {"auto": trace(mask)}
            if char == "一":
                options["return"] = ichi_return(handle)
            if char in GLYPHS:
                for profile in (["optimized", "ta"] if char == "田" else ["optimized"]):
                    options[profile] = [[[round(x*100, 2), round(y*100, 2)] for x, y in line]
                                        for line in trajectory(char, 1, 0, 0, profile=profile)]
            best = None
            for name, paths in options.items():
                row = measure(handle, char, paths)
                if best is None or row["score"] > best["score"]:
                    best = dict(char=char, source=name, paths=paths, **row)
            best = adjust(handle, tune(handle, refine(handle, best)))
            best = polish(handle, best)
            validate(best)
            f.write(json.dumps(best, ensure_ascii=False)+"\n")
            f.flush()
            if n % 50 == 0:
                print(n, char, best["score"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("font", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--chars", default=CHARS)
    args = parser.parse_args()
    check_font(args.font)
    if not args.chars or len(set(args.chars)) != len(args.chars) or set(args.chars)-set(CHARS):
        parser.error("配布フォントまたは対象字を確認してください")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        build(renderer(browser, args.font), args.chars, args.output)
        browser.close()
