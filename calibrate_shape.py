"""Generate the per-character deformation table offline with rule 6 Windows references."""
import argparse
import base64
import json
import multiprocessing
from pathlib import Path

import joint_routes as joint
from adaptive_score import deform
from local_score import score
from optimize_ki import samples
from site_catalog import ROOT, WINDOWS_CATALOG, load_duel, route_id


def init():
    joint.init(ROOT/"runs/model.woff2", ROOT/"runs/windows/refs.zip")
    joint.models["氏"] = json.loads((ROOT/"runs/inv990/custom.json").read_text(encoding="utf8"))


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


def calibrate(row):
    scores = {0: row["score"]}

    def probe(n):
        bent = deform(row, n/1000)
        if bent:
            scores[n] = measure(bent)

    for n in (22, 55, 105, 165, 230, 300, 380, 460, 570, 700, 900, 1200):
        probe(n)
    for target in (60, 60, 65, 58, 60, 65, 58, 70):
        if min(abs(v-target) for v in scores.values()) < .35:
            continue
        items = sorted(scores.items())
        choices = [(b-a, a, x, b, y) for (a, x), (b, y) in zip(items, items[1:])
                   if (x-target)*(y-target) < 0 and b-a > 1]
        if choices:
            _, a, x, b, y = min(choices)
            probe(round(a+(b-a)*max(.2, min(.8, (target-x)/(y-x)))))
        else:
            probe(-{60: 400, 58: 510, 65: 340, 70: 290}[target])
    del scores[0]
    return row["char"], [route_id(row), sorted(scores.items())]


def refine(row, data):
    # A crossing can disappear abruptly. If interpolation misses, try the
    # opposite slant, then sample the bracket again in that direction.
    identity, pairs = data
    scores = dict(pairs)
    if all(min((abs(v-t) for v in scores.values()), default=100) <= 1.25 for t in (60, 65, 58)):
        return data

    def probe(n):
        if n in scores:
            return
        bent = deform(row, n/1000)
        if bent:
            scores[n] = measure(bent)

    for n in (-140, -250, -370, -500, -670, -900):
        probe(n)
    for target in (60, 65, 58, 60, 65, 58, 60):
        if min((abs(v-target) for v in scores.values()), default=100) <= .65:
            continue
        samples = sorted((-n, v) for n, v in scores.items() if n < 0)
        ranges = [(abs(x-y), a, x, b, y) for (a, x), (b, y) in zip(samples, samples[1:])
                  if (x-target)*(y-target) < 0 and b-a > 1]
        if ranges:
            _, a, x, b, y = min(ranges)
            probe(-round(a+(b-a)*max(.2, min(.8, (target-x)/(y-x)))))
    return [identity, sorted(scores.items())]


def close_gaps(row, data):
    identity, pairs = data
    scores = dict(pairs)
    for n in (195, -190, 260, -300, 340, -420, 420, -580, 510, 640, -800, 780, 1050):
        if all(min((abs(v-t) for v in scores.values()), default=100) <= limit
               for t, limit in ((60, 1.25), (65, 2), (58, 2))):
            break
        if n not in scores:
            bent = deform(row, n/1000)
            if bent:
                scores[n] = measure(bent)
    return [identity, sorted(scores.items())]


def fill_extremes(row, data):
    identity, pairs = data
    scores = dict(pairs)
    for target, tolerance in ((90, 5), (80, 5), (70, 4), (65, 2), (58, 2), (60, 1.25)):
        if min((abs(v-target) for v in scores.values()), default=100) <= tolerance:
            continue
        # Interpolate on both slants. A sharp score discontinuity on one
        # branch need not be present on the other.
        for sign in (-1, 1):
            branch = [(0, row["score"])]+sorted((abs(n), v) for n, v in scores.items() if n*sign > 0)
            brackets = [(abs(y-x), a, x, b, y) for (a, x), (b, y) in zip(branch, branch[1:])
                        if b-a > 2 and (x-target)*(y-target) < 0]
            if brackets:
                _, a, x, b, y = min(brackets)
                n = round(a+(b-a)*max(.2, min(.8, (target-x)/(y-x))))
            else:
                n = (100-target)*9
            for k in (n, round(n*.83), round(n*1.17)):
                if sign*k not in scores:
                    bent = deform(row, sign*k/1000)
                    if bent:
                        scores[sign*k] = measure(bent)
                if abs(scores.get(sign*k, 0)-target) <= tolerance:
                    break
            if min((abs(v-target) for v in scores.values()), default=100) <= tolerance:
                break
    return [identity, sorted(scores.items())]


def densify(row, data):
    identity, pairs = data
    scores = dict(pairs)
    for target, tolerance in ((90, 6), (80, 6), (70, 5), (58, 3), (65, 3), (60, 2)):
        for n in range(35, 1000, 35):
            if min((abs(v-target) for v in scores.values()), default=100) <= tolerance:
                break
            for k in (n, -n):
                if k not in scores:
                    bent = deform(row, k/1000)
                    if bent:
                        scores[k] = measure(bent)
    return [identity, sorted(scores.items())]


def complete(row):
    data = refine(row, calibrate(row)[1])
    return row["char"], densify(row, fill_extremes(row, close_gaps(row, data)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--output", type=Path, default=ROOT/"profiles/shape-scores.json")
    args = parser.parse_args()
    rows = load_duel(WINDOWS_CATALOG)
    cache = ROOT/"runs/shape-table"
    cache.mkdir(exist_ok=True, parents=True)
    results = {}
    todo = []
    for c, row in rows.items():
        path = cache/(route_id(row)+".json")
        if path.exists():
            results[c] = json.loads(path.read_text())
        else:
            todo.append(row)
    if todo:
        with multiprocessing.Pool(args.jobs, initializer=init) as pool:
            for c, data in pool.imap_unordered(complete, todo):
                results[c] = data
                path = cache/(data[0]+".json")
                tmp = path.with_suffix(".tmp")
                tmp.write_text(json.dumps(data))
                tmp.replace(path)
                print(len(results), c, len(data[1]), min((abs(v-60) for n, v in data[1]), default=100), flush=True)
    if not all(data[1] for data in results.values()):
        raise ValueError([c for c, data in results.items() if not data[1]])
    lines = [json.dumps(c, ensure_ascii=False)+":"+json.dumps(results[c], separators=(",", ":"))
             for c in rows]
    args.output.write_text("{\n"+",\n".join(lines)+"\n}\n", encoding="utf8")
