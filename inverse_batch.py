"""Inverse normalization and joint refinement of a frozen Windows cohort."""
import argparse
import json
import math
import multiprocessing
import shutil
from pathlib import Path

import numpy as np

import joint_routes as j
from auto_pass import check
from inverse_ri import project
from site_catalog import DUEL_SPEED, WINDOWS_CATALOG, load, route_id
from site_routes import reduce_line
from skeleton import thin


def cohort(rows, low=0, high=99.30):
    return sorted((r for r in rows.values() if low <= r["score"] < high),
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


# First try exact pixel centers. The alternate settings change how many
# intermediate knots are kept and the margin for the round brush caps.
PRESETS = {
    "standard": (171, 189, 4.15, (0, .01, .22, .42, .7), 68200),
    "compact": (171, 189, 3.95, (.33, .51, .7), 73500),
    "wide": (166, 188, 4.35, (.52, .71, .9), 78100),
}


def seeds(ref, preset="standard"):
    start, stop, margin, tolerances, _ = PRESETS[preset]
    mask = thin(np.array(ref["pixels"]).reshape(128, 128)/255)
    bounds = np.asarray(ref["bounds"])
    for span in range(start, stop):
        box = np.rint(bounds*span/max(bounds)).astype(int)
        center = np.floor(128-box/2)+box/2
        paths = project(mask, box, center, True, margin=margin)
        for tolerance in tolerances:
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
        if args.custom is None:
            raise ValueError("Custom reference required")
        ref = json.loads(args.custom.read_text(encoding="utf8"))
    else:
        ref = j.models[char]
    h = j.bind(j.render, char, ref)
    try:
        options = list(seeds(ref, args.preset))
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
                variant=PRESETS[args.preset][-1]+i, wide=args.preset != 'standard',
                speed=DUEL_SPEED, rounds=args.rounds, limit=9, goal=.9995))
            if paths != best["paths"]:
                trial = check(h, char, paths)
                if trial and trial["score"] > best["score"]:
                    best = trial
            history.append(best["score"])
        state = dict(input=route_id(base), before=base["score"], row=best, history=history,
                     span=span, tolerance=tolerance, candidates=len(options), preset=args.preset)
        tmp = file.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf8")
        tmp.replace(file)
        return state
    finally:
        h.dispose()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path)
    p.add_argument("--fast", action="store_true", help="Keep candidate search in Chromium")
    p.add_argument("--band", action="store_true", help="Select 99.30 through 99.69")
    p.add_argument("--custom", type=Path, help="Dedicated normalized reference JSON for 氏")
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--passes", type=int, default=16)
    p.add_argument("--rounds", type=int, default=360)
    p.add_argument("--chars")
    p.add_argument("--preset", choices=PRESETS, default="standard")
    args = p.parse_args()
    if min(args.workers, args.passes, args.rounds) < 1:
        p.error("workers, passes and rounds must be positive")
    if args.out is None:
        args.out = Path("runs/inv990" if args.band else "runs/inv101")
    args.out.mkdir(parents=True, exist_ok=True)
    snapshot = args.out/"base.jsonl"
    if not snapshot.exists():
        shutil.copyfile(WINDOWS_CATALOG, snapshot)
    rows = cohort(load(snapshot), 99.30, 99.70) if args.band else cohort(load(snapshot))
    if args.chars:
        rows = [r for r in rows if r["char"] in args.chars]
    if any(j.uses_custom_model(r) for r in rows) and not args.custom:
        p.error("Provide --custom for 氏")
    initializer, worker = j.init, optimize
    if args.fast:
        if args.preset != "standard":
            p.error("--fast requires the standard preset")
        import inverse_fast
        initializer, worker = inverse_fast.init, inverse_fast.optimize
    with multiprocessing.Pool(args.workers, initializer=initializer,
            initargs=(Path("runs/model.woff2"), Path("runs/windows/refs.zip"))) as pool:
        for i, state in enumerate(pool.imap_unordered(worker, [(r,args) for r in rows]), 1):
            print(i, len(rows), state["row"]["char"], state["before"], state["span"],
                  state["tolerance"], state["history"][0], state["row"]["score"],
                  len(state["history"])-1, flush=True)
