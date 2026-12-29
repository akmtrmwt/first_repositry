"""Improve rule 6 area overlap on the Windows timed catalog."""
import argparse
import json
import multiprocessing
from pathlib import Path
import shutil

import joint_routes as j
from auto_pass import check
from site_catalog import DUEL_SPEED, MAX_DUEL_STROKES, WINDOWS_CATALOG, load, route_id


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
    if args.polish:
        stage += "-polish"
    if args.compact:
        stage += "-compact"
    if args.repack:
        stage += "-repack"
    if stage not in state["stages"] and row["score"] < args.goal:
        ref = json.loads(args.custom.read_text()) if char == "氏" else j.models[char]
        h = j.bind(j.render, char, ref)
        try:
            def attempt(polish):
                current = state["row"]
                params = dict(char=char, paths=current["paths"], speed=DUEL_SPEED,
                              timed=True, cells=True, plateau=True, budget=True, limit=9,
                              pointLimit=500, strokeLimit=MAX_DUEL_STROKES, reuseCanvas=True, fillGaps=not polish,
                              polish=polish, refine=args.compact, repack=args.repack, variant=args.seed,
                              rounds=args.rounds, goal=args.goal/100)
                paths = h.evaluate(j.SEARCH, params)
                candidate = check(h, char, paths) if paths != current["paths"] else None
                if candidate and candidate["score"] > current["score"]:
                    state["row"] = candidate

            if not args.polish or (args.compact and row["ink"] < 86) or (args.repack and row["ink"] < 94):
                attempt(False)
            if args.polish and state["row"]["score"] < args.goal:
                attempt(True)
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
    p.add_argument("--polish", action="store_true", help="Adjust strokes near residual errors")
    p.add_argument("--average", type=float, help="Stop once the catalog mean reaches this score")
    p.add_argument("--repack", action="store_true", help="Recover sample budget one stroke at a time")
    p.add_argument("--compact", action="store_true", help="Simplify nearly straight segments first")
    p.add_argument("--workers", type=int, default=4)
    args = p.parse_args()
    if not 0 < args.goal <= 99.95 or min(args.rounds, args.workers, args.seed) < 1:
        p.error("Invalid goal, rounds, worker count or seed")
    args.out.mkdir(exist_ok=True, parents=True)
    snapshot = args.out/"base.jsonl"
    if not snapshot.exists():
        shutil.copyfile(WINDOWS_CATALOG, snapshot)
    base = load(snapshot)
    scores = {c: r["score"] for c, r in base.items()}
    for c in base:
        path = args.out / f"{c}.json"
        if path.exists():
            state = json.loads(path.read_text(encoding="utf8"))
            if state["input"] != route_id(base[c]) or state["before"] != base[c]["score"]:
                raise ValueError(c)
            scores[c] = state["row"]["score"]
    total = sum(round(100*v) for v in scores.values())
    target = None if args.average is None else round(100*args.average*len(scores))
    if target is not None and total >= target:
        raise SystemExit(0)
    rows = [base[c] for c in sorted(scores, key=lambda c: (scores[c], c)) if scores[c] < args.goal]
    with multiprocessing.Pool(args.workers, initializer=j.init,
            initargs=(Path("runs/model.woff2"), Path("runs/windows/refs.zip"))) as pool:
        for n, result in enumerate(pool.imap_unordered(improve, [(r,args) for r in rows]),1):
            c, _, after = result
            total += round(100*after) - round(100*scores[c])
            print(n, c, scores[c], after, round(total/len(scores)/100, 5), flush=True)
            if target is not None and total >= target:
                break
