"""Fit Windows paths by connected component and unmerged centerline edge."""
import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np
from scipy.ndimage import label

import joint_routes as j
from auto_pass import check
from site_catalog import DUEL_SPEED, WINDOWS_CATALOG, load, route_id
from site_routes import skeleton_edges
from skeleton import thin


def graph_groups(pixels):
    labels, count = label(pixels, np.ones((3, 3)))
    components = [np.flatnonzero(labels == k).tolist() for k in range(1, count+1)]
    lines = skeleton_edges(pixels)
    degree = Counter(p for line in lines for p in (line[0], line[-1]))
    edges = []
    for line in lines:
        # Pin a small neighborhood around junctions. Keep free ends and loops.
        lo = 3 if degree[line[0]] > 2 else 0
        hi = len(line) - (3 if degree[line[-1]] > 2 else 0)
        if hi-lo >= 3:
            edges.append([int(y*128+x) for x,y in line[lo:hi]])
    return components, edges


def fit(h, base, ref, passes, rounds):
    pixels = thin(np.asarray(ref["pixels"]).reshape(128,128)/255)
    components, edges = graph_groups(pixels)
    print(base["char"], len(components), "components", len(edges), "edges", flush=True)
    best = base
    history = []
    for i in range(passes):
        for kind, groups in (("component", components), ("edge", edges), ("joint", edges)):
            if not groups or (i and kind != "joint"):
                continue
            paths = h.evaluate(j.SEARCH, dict(char=base["char"], paths=best["paths"],
                graph=dict(kind=kind, groups=groups), timed=True, cells=True, fine=True,
                joint=kind == "joint", diverse=True, refine=True, redraw=True,
                plateau=True, variant=36000+i, rounds=rounds, budget=True, speed=DUEL_SPEED,
                limit=9, goal=.997))
            trial = check(h, base["char"], paths) if paths != best["paths"] else None
            if trial and trial["score"] > best["score"]:
                best = trial
            history.append((kind, best["score"]))
            print(i, kind, best["score"], flush=True)
            if best["score"] >= 99.70:
                return best, history
    return best, history


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("chars", nargs="?", default="利")
    p.add_argument("--out", type=Path, default=Path("runs/edges"))
    p.add_argument("--passes", type=int, default=4)
    p.add_argument("--rounds", type=int, default=180)
    args = p.parse_args()
    if min(args.passes, args.rounds) < 1:
        p.error("passes and rounds must be positive")
    args.out.mkdir(exist_ok=True, parents=True)
    rows = load(WINDOWS_CATALOG)
    j.init(Path("runs/model.woff2"), Path("runs/windows/refs.zip"))
    try:
        for c in args.chars:
            if j.uses_custom_model(rows[c]):
                raise ValueError("専用のお手本が必要です")
            h = j.bind(j.render, c, j.models[c])
            row, history = fit(h, rows[c], j.models[c], args.passes, args.rounds)
            h.dispose()
            data = dict(input=route_id(rows[c]), before=rows[c]["score"], row=row, history=history)
            (args.out/f"{c}.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf8")
    finally:
        j.browser.close()
        j.pw.stop()
