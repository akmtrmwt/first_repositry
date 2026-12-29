"""Raise low Windows scores with local edits followed by new inverse starts."""
import argparse
import json
import multiprocessing
from pathlib import Path
import shutil

import inverse_fast as fast
import joint_routes as j
from auto_pass import check
from inverse_batch import cohort, seeds
from site_catalog import DUEL_SPEED, WINDOWS_CATALOG, load, route_id
from windows_routes import pack

TARGET = 99.50


def targets(rows, goal):
    ordered = cohort(rows, 0, goal)
    if goal > TARGET:
        ordered.sort(key=lambda r: -r["score"])
    return ordered


def choose(handle, old, candidates):
    for cand in reversed(candidates):
        if cand["value"] < old["score"] - .05:
            break
        if cand["paths"] == old["paths"]:
            continue
        row = check(handle, old["char"], cand["paths"])
        if row and row["score"] > old["score"]:
            return row
    return old


def improve(task):
    base, args = task
    char = base["char"]
    path = args.out / (char + ".json")
    state = dict(input=route_id(base), before=base["score"], row=base, stages=[])
    if path.exists():
        state = json.loads(path.read_text(encoding="utf8"))
        if state["input"] != route_id(base) or state["before"] != base["score"]:
            raise ValueError(char)
    best = state["row"]
    stage = f"{args.goal}-{args.stage}-{args.seed}-{args.rounds}-{args.passes}-{args.align}"
    if args.patience:
        stage += f"-p{args.patience}"
    if best["score"] >= args.goal or stage in state["stages"]:
        return char, base["score"], best["score"]
    ref = json.loads(args.custom.read_text()) if j.uses_custom_model(base) else j.models[char]
    options = ([best["paths"]] if args.stage in ("local", "align", "local2") else
               [lines for _, _, lines in seeds(ref, "compact" if args.stage == "retrace" else args.stage)])
    if not options:
        raise ValueError(f"No feasible seeds for {char}")
    result = json.loads(fast.runner.evaluate("(f,d)=>f(d)", json.dumps(dict(
        char=char, ref=pack(ref), speed=DUEL_SPEED, options=options, seed=args.seed,
        rounds=args.rounds, passes=args.passes, continuous=True, target=args.goal, patience=args.patience,
        align=args.align if args.stage in ("align", "retrace") else 0))))
    h = j.bind(j.render, char, ref)
    try:
        best = choose(h, best, result["candidates"])
    finally:
        h.dispose()
    state["tried"] = result["tried"]
    state["stages"].append(stage)
    state["row"] = best
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf8")
    tmp.replace(path)
    return char, base["score"], best["score"]


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path)
    p.add_argument("--goal", type=float, choices=(99.50, 99.60, 99.70), default=TARGET)
    p.add_argument("--custom", type=Path)
    p.add_argument("--passes", type=int, default=18)
    p.add_argument("--rounds", type=int, default=160)
    p.add_argument("--align", type=int, default=1800)
    p.add_argument("--patience", type=int, default=0, help="Stop after N unproductive passes (0 disables)")
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--seed", type=int, default=90500)
    p.add_argument("--stage", choices=["local","compact","wide","standard","local2","align","retrace"], default="local")
    p.add_argument("--chars")
    args = p.parse_args()
    if min(args.workers, args.rounds, args.passes, args.align) < 1:
        p.error("workers, passes, align and rounds must be positive")
    if args.out is None:
        args.out = Path(f"runs/floor{round(10*args.goal)}")
    if args.patience < 0:
        p.error("patience cannot be negative")
    args.out.mkdir(exist_ok=True, parents=True)
    snapshot = args.out/"base.jsonl"
    if not snapshot.exists():
        shutil.copyfile(WINDOWS_CATALOG, snapshot)
    rows = targets(load(snapshot), args.goal)
    if args.chars:
        rows = [r for r in rows if r["char"] in args.chars]
    if any(j.uses_custom_model(r) for r in rows) and not args.custom:
        p.error("Provide --custom for 氏")
    with multiprocessing.Pool(args.workers, initializer=fast.init,
            initargs=(Path("runs/model.woff2"), Path("runs/windows/refs.zip"))) as pool:
        for n, result in enumerate(pool.imap_unordered(improve, [(r,args) for r in rows]),1):
            print(n, *result, flush=True)
