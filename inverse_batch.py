"""Inverse normalization and joint refinement of a frozen Windows cohort."""
import argparse
import json
import math
import multiprocessing
from pathlib import Path

import numpy as np

import joint_routes as j
from auto_pass import check
from inverse_ri import project
from site_catalog import DUEL_SPEED, load, route_id
from site_routes import reduce_line
from skeleton import thin


def cohort(rows):
    return sorted((r for r in rows.values() if r["score"] < 99.30),
                  key=lambda r: (r["score"], r["char"]))


def compact(paths, tolerance):
    # Preserve endpoints, including the short strokes that set the bounds.
    valid = [line for line in paths if max(math.dist(line[0], p) for p in line) >= .25]
    if not tolerance:
        return valid
    result = []
    for line in valid:
        reduced = reduce_line(np.asarray(line), tolerance)
        if max(math.dist(reduced[0], p) for p in reduced) < .25:
            result.append(line)
        else:
            result.append([p.tolist() for p in reduced])
    return result


def seeds(ref):
    mask = thin(np.array(ref["pixels"]).reshape(128, 128)/255)
    bounds = np.asarray(ref["bounds"])
    for span in range(171, 189):
        box = np.rint(bounds*span/max(bounds)).astype(int)
        center = np.floor(128-box/2)+box/2
        paths = project(mask, box, center, True)
        for tolerance in (0, .01, .22, .42, .7):
            lines = compact(paths, tolerance)
            points = sum(1+sum(math.ceil(math.dist(a,b)*3.44/7)
                              for a,b in zip(line,line[1:])) for line in lines)
            if points <= 480:
                yield span, tolerance, lines
                break


def optimize(task):
    base, args = task
    char = base["char"]
    file = args.out/f"{char}.json"
    if file.exists():
        state = json.loads(file.read_text(encoding="utf8"))
        if state["input"] != route_id(base):
            raise ValueError(char)
        return state
    if j.uses_custom_model(base):
        raise ValueError("Custom reference required")
    ref = j.models[char]
    h = j.bind(j.render, char, ref)
    try:
        options = list(seeds(ref))
        if not options:
            raise ValueError(f"No feasible span for {char}")
        rank = h.evaluate("""(render, data) => {
            const search = (""" + j.SEARCH + """);
            return data.map(d=>search(render,d));
        }""", [dict(char=char, paths=lines, timed=True, cells=True, plateau=True,
                    inspect=True, variant=68200, speed=DUEL_SPEED)
               for _,_,lines in options])
        for k in sorted(range(len(rank)), key=lambda i: -rank[i]):
            span, tolerance, paths = options[k]
            best = check(h, char, paths)
            if best:
                break
        if not best:
            raise ValueError(f"No valid trace for {char}")
        history = [best["score"]]
        for i in range(args.passes):
            if best["score"] >= 99.70:
                break
            paths = h.evaluate(j.SEARCH, dict(char=char, paths=best["paths"], timed=True,
                cells=True, plateau=True, budget=True, fine=True, joint=True, diverse=True,
                refine=True, redraw=True, rebuild=i%3==2, coupled=i%2==0,
                variant=68200+i, speed=DUEL_SPEED, rounds=args.rounds, limit=9, goal=.9995))
            if paths != best["paths"]:
                trial = check(h, char, paths)
                if trial and trial["score"] > best["score"]:
                    best = trial
            history.append(best["score"])
        state = dict(input=route_id(base), before=base["score"], row=best, history=history,
                     span=span, tolerance=tolerance, candidates=len(options))
        tmp = file.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf8")
        tmp.replace(file)
        return state
    finally:
        h.dispose()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=Path("runs/inv101"))
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--passes", type=int, default=16)
    p.add_argument("--rounds", type=int, default=360)
    p.add_argument("--chars")
    args = p.parse_args()
    rows = cohort(load(args.out/"base.jsonl"))
    if args.chars:
        rows = [r for r in rows if r["char"] in args.chars]
    with multiprocessing.Pool(args.workers, initializer=j.init,
            initargs=(Path("runs/model.woff2"), Path("runs/windows/refs.zip"))) as pool:
        for i, state in enumerate(pool.imap_unordered(optimize, [(r,args) for r in rows]), 1):
            print(i, len(rows), state["row"]["char"], state["before"], state["span"],
                  state["tolerance"], state["history"][0], state["row"]["score"],
                  len(state["history"])-1, flush=True)
