"""Concentrated Windows route search from a fixed score band."""
import argparse
from copy import copy
import json
import multiprocessing
from pathlib import Path

import joint_routes as j
from auto_pass import check
from site_catalog import DUEL_SPEED, load, route_id

GOAL = 99.70


def cohort(rows, low=99.45, high=99.50):
    return sorted((r for r in rows.values() if low <= r["score"] < high and not j.uses_custom_model(r)),
                  key=lambda r: r["points"])


def select(rows, next_band):
    if not next_band:
        return cohort(rows)
    if any(r["score"] < 99.30 for r in rows.values()):
        raise ValueError("99.30 floor not reached")
    return cohort(rows, 99.50, 99.60)


def extended(args, state):
    """Grant extra passes only to routes that came close in the initial run."""
    if not args.deepen or len(state["history"]) < args.passes:
        return None
    score = state["history"][args.passes-1]
    if not 99.56 <= score < GOAL or state["row"]["score"] >= GOAL:
        return None
    extra = copy(args)
    extra.passes += 20
    extra.rounds = 350
    return extra


def optimize(task):
    base, args = task
    c = base["char"]
    goal = getattr(args, "target", GOAL)
    path = args.out / f"{c}.json"
    state = dict(input=route_id(base), before=base["score"], row=base,
                 current=base, history=[], method="keep")
    if path.exists():
        state = json.loads(path.read_text(encoding="utf8"))
        if state["input"] != route_id(base):
            raise ValueError(f"Input changed for {c}")
    h = j.bind(j.render, c, j.models[c])
    try:
        for i in range(len(state["history"]), args.passes):
            if state["row"]["score"] >= goal:
                break
            # Explore sub-cent changes on ties, but publish only strict gains.
            start = state["row"] if i % 5 == 4 else state["current"]
            dual = i % 3 == 1
            paths = h.evaluate(j.SEARCH, dict(char=c, paths=start["paths"], timed=True,
                budget=True, plateau=True, variant=getattr(args, "seed", 17001)+i, fine=True, cells=True,
                joint=True, refine=True, redraw=True, rebuild=i%3!=2, coupled=i%2==1,
                priority="auto" if dual else None, rounds=args.rounds,
                diverse=getattr(args, "diverse", False), goal=goal/100, limit=9, speed=DUEL_SPEED))
            if paths != start["paths"]:
                trial = check(h, c, paths)
                if trial and trial["score"] >= state["row"]["score"]:
                    state["current"] = trial
                    if trial["score"] > state["row"]["score"]:
                        state["method"] = "dual" if dual else "joint"
                        state["row"] = trial
            state["history"].append(state["row"]["score"])
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf8")
            tmp.replace(path)
        return state
    finally:
        h.dispose()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--refs", type=Path, default=Path("runs/windows/refs.zip"))
    p.add_argument("--font", type=Path, default=Path("runs/model.woff2"))
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--passes", type=int, default=8)
    p.add_argument("--rounds", type=int, default=260)
    p.add_argument("--chars")
    p.add_argument("--diverse", action="store_true")
    p.add_argument("--next-band", action="store_true",
                   help="Fit 99.50–99.59 only after all scores reach 99.30")
    p.add_argument("--deepen", action="store_true",
                   help="Add up to 20 passes for scores of 99.56 or higher below goal")
    args = p.parse_args()
    if min(args.rounds, args.passes, args.workers) <= 0:
        p.error("workers, passes and rounds must be positive")
    catalog = load(args.out/"base.jsonl")
    try:
        rows = select(catalog, args.next_band)
    except ValueError as exc:
        p.error(str(exc))
    if args.chars:
        rows = [r for r in rows if r["char"] in args.chars]
    with multiprocessing.Pool(args.workers, initializer=j.init, initargs=(args.font,args.refs)) as pool:
        by_char = {r["char"]: r for r in rows}
        extra_tasks = []
        for i, d in enumerate(pool.imap_unordered(optimize, [(r,args) for r in rows]), 1):
            extra = extended(args, d)
            if extra:
                extra_tasks.append((by_char[d["row"]["char"]], extra))
            print(i, len(rows), d["row"]["char"], d["before"], d["row"]["score"], d["method"], flush=True)
        for d in pool.imap_unordered(optimize, extra_tasks):
            print("extra", d["row"]["char"], d["history"][args.passes-1],
                  d["row"]["score"], len(d["history"]), flush=True)
