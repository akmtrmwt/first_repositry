"""Measure single-pass handwriting against the Windows rule 6 references."""
import argparse
import base64
import json
import multiprocessing
from pathlib import Path

import numpy as np
import joint_routes as joint
from adaptive_score import handwriting
from local_score import score
from optimize_ki import samples
from site_catalog import ROOT, CHARS
from site_routes import trace


def init():
    joint.init(ROOT/"runs/model.woff2", ROOT/"runs/windows/refs.zip")
    joint.models["氏"] = json.loads((ROOT/"runs/inv990/custom.json").read_text(encoding="utf8"))


def outline(char):
    mask = np.array(joint.models[char]["pixels"]).reshape(128, 128)/255
    lines = trace(mask, 1.6)
    result = []
    for line in lines:
        x, y = line[0]
        dx, dy = line[-1][0]-x, line[-1][1]-y
        horizontal = abs(dx) > 3*abs(dy)
        if (horizontal and dx < 0) or (not horizontal and dy < 0):
            line.reverse()
        result.append(line)
    if char in "一二三十":
        # Keep simple horizontal and vertical strokes on axis, with enough
        # intermediate controls for a smooth arc rather than a sharp elbow.
        axes = []
        for line in result:
            xs, ys = zip(*line)
            horizontal = max(xs)-min(xs) > max(ys)-min(ys)
            major, minor = (xs, ys) if horizontal else (ys, xs)
            middle = (min(minor)+max(minor))/2
            points = np.linspace(min(major), max(major), 9).round(3).tolist()
            axes.append([[v, middle] if horizontal else [middle, v] for v in points])
        return sorted(axes, key=lambda line: (line[0][0], line[0][1]) if char == "十"
                      else (line[0][1], line[0][0]))
    return sorted(result, key=lambda line: (line[0][1], line[0][0]))


def measure(row):
    char = row["char"]
    strokes = samples(row["paths"], row["speed"], char=char)["strokes"]
    # Rule 6 uses the fixed-width path for both masks.
    path, wobble = joint.render.evaluate("""(render, text) => {
        const {path,wobble}=render(JSON.parse(text));
        path.pixels=btoa(String.fromCharCode(...path.pixels));
        return [path,wobble];
    }""", json.dumps(dict(char=char, strokes=strokes, pathOnly=True)))
    path["pixels"] = list(base64.b64decode(path["pixels"]))
    return score(dict(char=char, duel_rules=6, ref=joint.models[char], path=path, wobble=wobble))["score"]


def calibrate(char):
    lines = outline(char)
    scores = {}

    def probe(style):
        if style not in scores:
            row = handwriting(char, lines, style)
            if row:
                scores[style] = measure(row)

    for style in (0, 350, 620, -620, 820, -820, 1000, -1000):
        probe(style)
    if not scores:
        raise ValueError(f"{char} の経路が描画制限を超えました")
    for target in (60, 60, 65, 58, 60, 65, 58, 70, 80, 90, 60):
        if min(abs(s-target) for s in scores.values()) <= (1 if target <= 65 else 3):
            continue
        choices = []
        for sign in (1, -1):
            branch = sorted((abs(k), s) for k, s in scores.items() if k*sign >= 0)
            for (a, x), (b, y) in zip(branch, branch[1:]):
                if b-a <= 1 or (x-target)*(y-target) > 0:
                    continue
                n = round(a+(b-a)*max(.2, min(.8, (target-x)/(y-x))))
                choices.append((abs(x-y), a, sign*min(b-1, max(a+1, n))))
        if choices:
            probe(min(choices)[2])
    return char, fill_gaps(char, [lines, sorted(scores.items())])


def fill_gaps(char, data):
    """Try nearby proportions when a small change breaks a crossing."""
    lines, pairs = data
    scores = dict(pairs)
    for target, tolerance in ((60, 1.25), (58, 2), (65, 2)):
        for step in (30, -30, 75, -75, 135, -135, 12, -12):
            nearest = min(sorted(scores), key=lambda n: abs(scores[n]-target))
            if abs(scores[nearest]-target) <= tolerance:
                break
            style = nearest+step
            if style in scores or abs(style) > 1000:
                continue
            row = handwriting(char, lines, style)
            if row:
                scores[style] = measure(row)
    return [lines, sorted(scores.items())]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--output", type=Path, default=ROOT/"profiles/shape-scores.json")
    args = parser.parse_args()
    cache = ROOT/"runs/hand-cache-v2"
    cache.mkdir(exist_ok=True, parents=True)
    results = {}
    todo = []
    for c in CHARS:
        path = cache/(c+".json")
        if path.exists():
            results[c] = json.loads(path.read_text(encoding="utf8"))
        else:
            todo.append(c)
    if todo:
        with multiprocessing.Pool(args.jobs, initializer=init) as pool:
            for c, data in pool.imap_unordered(calibrate, todo):
                results[c] = data
                path = cache/(c+".json")
                tmp = path.with_suffix(".tmp")
                tmp.write_text(json.dumps(data), encoding="utf8")
                tmp.replace(path)
                print(len(results), c, len(data[0]), min(abs(v-60) for n,v in data[1]), flush=True)
    lines = [json.dumps(c, ensure_ascii=False)+":"+json.dumps(results[c], separators=(",", ":"))
             for c in CHARS]
    tmp = args.output.with_suffix(".tmp")
    tmp.write_text("{\n"+",\n".join(lines)+"\n}\n", encoding="utf8")
    tmp.replace(args.output)
