"""One resumable search across a frozen cohort of Windows duel routes."""
import argparse
import json
import multiprocessing
from pathlib import Path

import joint_routes as j
from auto_pass import check
from auto_strokes import extract
from multi_start import sample_guides
from site_catalog import DUEL_SPEED, load, route_id
from windows_routes import uses_custom_model


def cohort(rows):
    return sorted((r for r in rows.values() if r["score"] < 99.5 and not uses_custom_model(r)),
                  key=lambda r: r["score"])


def fit(task):
    base, args = task
    c = base["char"]
    out = args.out / f"{c}.json"
    if out.exists():
        cached = json.loads(out.read_text(encoding="utf8"))
        if cached["input"] != route_id(base):
            raise ValueError(f"Stale result for {c}")
        return cached
    ref = j.models[c]
    h = j.bind(j.render, c, ref)
    best = base
    method = "keep"

    def adopt(paths, label):
        nonlocal best, method
        if paths != best["paths"]:
            trial = check(h, c, paths)
            if trial and trial["score"] > best["score"]:
                best, method = trial, label
            return trial
        return best

    def edit(row, seed, rounds, priority):
        return h.evaluate(j.SEARCH, dict(char=c, paths=row["paths"], timed=True,
            budget=True, plateau=True, variant=seed, fine=True, cells=True, joint=True,
            refine=True, redraw=True, rebuild=True, coupled=bool(priority),
            priority=priority, rounds=rounds, goal=.995, limit=9, speed=DUEL_SPEED))

    try:
        previous = args.band / f"{c}.json" if args.band else None
        if previous and previous.is_file():
            data = json.loads(previous.read_text(encoding="utf8"))
            for k in ("row", "baseline"):
                if data[k]["char"] == c and data[k]["score"] > best["score"]:
                    adopt(data[k]["paths"], "band")
        if base["score"] < 99.10 and best["score"] < 99.50:
            guides = extract(ref)
            box = [round(v*182/max(ref["bounds"])) for v in ref["bounds"]]
            seed = sample_guides(guides, box, .65)
            if seed:
                trial = h.evaluate(j.SEARCH, dict(char=c, paths=seed, timed=True,
                    inverse=dict(box=box, tips=False, patch=False), speed=DUEL_SPEED,
                    variant=2, rounds=100))
                fresh = adopt(trial["paths"], "trace")
                if fresh and fresh["score"] >= 97 and best["score"] < 99.50:
                    adopt(edit(fresh, 9400, 180, None), "trace-fit")
        for i, priority in enumerate(("auto", None)):
            if best["score"] >= 99.50:
                break
            adopt(edit(best, 9600+i, args.rounds, priority), "dual" if priority else "joint")
        result = dict(input=route_id(base), before=base["score"], method=method, row=best)
        tmp = out.with_suffix(".tmp")
        tmp.write_text(json.dumps(result, ensure_ascii=False), encoding="utf8")
        tmp.replace(out)
        return result
    finally:
        h.dispose()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--band", type=Path)
    p.add_argument("--refs", type=Path, default=Path("runs/windows/refs.zip"))
    p.add_argument("--font", type=Path, default=Path("runs/model.woff2"))
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--rounds", type=int, default=140)
    args = p.parse_args()
    rows = cohort(load(args.out/"base.jsonl"))
    with multiprocessing.Pool(args.workers, initializer=j.init, initargs=(args.font,args.refs)) as pool:
        for i, d in enumerate(pool.imap_unordered(fit, [(r,args) for r in rows]), 1):
            print(i, len(rows), d["row"]["char"], d["before"], d["row"]["score"], d["method"], flush=True)
