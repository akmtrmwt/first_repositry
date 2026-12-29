"""Improve rule 6 area overlap on the Windows timed catalog."""
import argparse
import json
import multiprocessing
from pathlib import Path
import shutil

import joint_routes as j
from auto_pass import check
from site_catalog import DUEL_SPEED, WINDOWS_CATALOG, load, route_id


def improve(task):
    base, args = task
    char = base["char"]
    dest = args.out / f"{char}.json"
    state = dict(input=route_id(base), before=base["score"], row=base, stages=[])
    if dest.exists():
        state = json.loads(dest.read_text(encoding="utf8"))
        if state["input"] != route_id(base) or state["before"] != base["score"]:
            raise ValueError(char)
    row = state["row"]
    stage = f"fill-{args.seed}-{args.rounds}-{args.goal}"
    if args.compact:
        stage += "-compact"
    if stage not in state["stages"] and row["score"] < args.goal:
        ref = json.loads(args.custom.read_text()) if char == "氏" else j.models[char]
        h = j.bind(j.render, char, ref)
        try:
            paths = h.evaluate(j.SEARCH, dict(char=char, paths=row["paths"], speed=DUEL_SPEED,
                timed=True, cells=True, plateau=True, budget=True, limit=9, pointLimit=500,
                reuseCanvas=True, fillGaps=True, refine=args.compact, variant=args.seed, rounds=args.rounds, goal=args.goal/100))
            candidate = check(h, char, paths) if paths != row["paths"] else None
            if candidate and candidate["score"] > row["score"]:
                state["row"] = candidate
        finally:
            h.dispose()
        state["stages"].append(stage)
        tmp = dest.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf8")
        tmp.replace(dest)
    return char, base["score"], state["row"]["score"]


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--custom", type=Path, required=True)
    p.add_argument("--rounds", type=int, default=200)
    p.add_argument("--goal", type=float, default=99.25)
    p.add_argument("--seed", type=int, default=12345)
    p.add_argument("--compact", action="store_true", help="Simplify nearly straight segments first")
    p.add_argument("--workers", type=int, default=4)
    args = p.parse_args()
    if not 0 < args.goal <= 99.95 or min(args.rounds, args.workers, args.seed) < 1:
        p.error("Invalid goal, rounds, worker count or seed")
    args.out.mkdir(exist_ok=True, parents=True)
    snapshot = args.out/"base.jsonl"
    if not snapshot.exists():
        shutil.copyfile(WINDOWS_CATALOG, snapshot)
    rows = [r for r in load(snapshot).values() if r["score"] < args.goal]
    rows.sort(key=lambda r: r["score"])
    with multiprocessing.Pool(args.workers, initializer=j.init,
            initargs=(Path("runs/model.woff2"), Path("runs/windows/refs.zip"))) as pool:
        for n, result in enumerate(pool.imap_unordered(improve, [(r,args) for r in rows]),1):
            print(n, *result, flush=True)
