"""Optimize edge geometry and smooth recorded paths against Windows references."""
import argparse
import json
import math
from pathlib import Path

import numpy as np

import joint_routes as j
from auto_pass import check
from edge_fit import graph_groups
from site_catalog import DUEL_SPEED, WINDOWS_CATALOG, load, route_id
from skeleton import thin


def roughness(paths):
    """Sum local detours over three consecutive knots in CSS px at 344px."""
    return 3.44 * sum(math.dist(a, b) + math.dist(b, c) - math.dist(a, c)
                      for line in paths for a, b, c in zip(line, line[1:], line[2:]))


def fit(h, base, ref, args):
    _, edges = graph_groups(thin(np.asarray(ref["pixels"]).reshape(128, 128)/255))
    best = base
    history = []
    path = args.out / f"{base['char']}.json"
    initial = roughness(base["paths"])
    for i in range(args.passes):
        modes = ["mixed" if args.mixed else "joint" if i % 3 == 2 else "shape"]
        if i == 0:
            modes = ["smooth", "whole"] + modes
        if i % 4 == 3 or i == args.passes-1:
            modes.append("smooth")
        for kind in modes:
            paths = h.evaluate(j.SEARCH, dict(
                char=base["char"], paths=best["paths"],
                graph=dict(kind="shape" if kind == "whole" else kind, groups=edges),
                timed=True, cells=True, fine=True, joint=kind in ("shape", "joint", "mixed"),
                diverse=True, refine=True, redraw=True, plateau=True, variant=args.seed+i,
                rounds=args.rounds, budget=True, speed=DUEL_SPEED, limit=9, goal=.9995))
            trial = check(h, base["char"], paths) if paths != best["paths"] else None
            if trial and (trial["score"], -roughness(paths)) > (best["score"], -roughness(best["paths"])):
                best = trial
            history.append((kind, best["score"], round(roughness(best["paths"]), 3)))
            print(i, *history[-1], flush=True)
            data = dict(input=route_id(base), before=base["score"], row=best, history=history)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf8")
            tmp.replace(path)
        if best["score"] >= 99.30 and roughness(best["paths"]) < initial:
            break
    return best


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("char", nargs="?", default="利")
    p.add_argument("--out", type=Path, default=Path("runs/param"))
    p.add_argument("--seed", type=int, default=49000)
    p.add_argument("--passes", type=int, default=24)
    p.add_argument("--rounds", type=int, default=300)
    p.add_argument("--start", type=Path)
    p.add_argument("--mixed", action="store_true", help="Combine shape, residual and local edits")
    args = p.parse_args()
    if min(args.passes, args.rounds) < 1 or args.seed < 7:
        p.error("passes and rounds must be positive and seed must be >= 7")
    args.out.mkdir(exist_ok=True, parents=True)
    base = (json.loads(args.start.read_text(encoding="utf8"))["row"]
            if args.start else load(WINDOWS_CATALOG)[args.char])
    if base["char"] != args.char or j.uses_custom_model(base):
        p.error("invalid reference")
    print(base["score"], roughness(base["paths"]), flush=True)
    j.init(Path("runs/model.woff2"), Path("runs/windows/refs.zip"))
    try:
        fit(j.bind(j.render, args.char, j.models[args.char]), base, j.models[args.char], args)
    finally:
        j.browser.close()
        j.pw.stop()
