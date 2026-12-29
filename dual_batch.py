"""Rank Windows routes by concentrated layout losses and refine both scores."""
import argparse
import json
import multiprocessing
from pathlib import Path

import joint_routes as j
from dual_fit import assess, improves
from auto_pass import check
from site_catalog import DUEL_SPEED, WINDOWS_CATALOG, load, route_id
from windows_routes import uses_custom_model


def scan(row):
    c = row["char"]
    h = j.bind(j.render, c, j.models[c])
    try:
        m = assess(h, j.models[c], row)
        focus = sum(sorted(m["cells"], reverse=True)[:4])
        return dict(char=c, route_id=route_id(row), before=row["score"], focus=focus,
                    share=focus/max(1e-9, sum(m["cells"])), **m)
    finally:
        h.dispose()


def selected(m):
    return (m["score"] == m["before"] and m["score"] < 99.50 and
            m["share"] >= .55 and m["focus"] >= .28 and
            abs(m["layout"]-m["agreement"]) <= .05)


def refine(task):
    row, start, args = task
    c = row["char"]
    if start["route_id"] != route_id(row):
        raise ValueError(f"stale scan for {c}")
    ref = j.models[c]
    h = j.bind(j.render, c, ref)
    try:
        history = [start]
        for i in range(args.offset, args.offset + args.passes):
            if history[-1]["score"] >= 99.50:
                break
            cells = history[-1]["cells"]
            priority = sorted(range(16), key=lambda k: -cells[k])[:4]
            paths = h.evaluate(j.SEARCH, dict(char=c, paths=row["paths"], timed=True,
                budget=True, plateau=True, variant=1400+i, priority=priority,
                fine=True, cells=True, joint=True, refine=True, redraw=True,
                rebuild=i%2==0, coupled=i%3==0, rounds=args.rounds, goal=.9995,
                limit=9, speed=DUEL_SPEED))
            if paths == row["paths"]:
                continue
            trial = check(h, c, paths)
            if trial:
                m = assess(h, ref, trial)
                if improves(m, history[-1]):
                    row = trial
                    history.append(dict(step=i+1, priority=priority, **m))
        return dict(row=row, history=history)
    finally:
        h.dispose()


def extend(args, pool):
    tasks = []
    for c in args.extend:
        data = json.loads((args.out/f"{c}.json").read_text(encoding="utf8"))
        row = data["row"]
        start = dict(data["history"][-1], route_id=route_id(row))
        if row["score"] < 99.50:
            tasks.append((row, start, args))
    for result in pool.imap_unordered(refine, tasks):
        c = result["row"]["char"]
        (args.out/f"{c}-extra.json").write_text(json.dumps(result, ensure_ascii=False), encoding="utf8")
        print(c, result["history"][0]["score"], result["row"]["score"], flush=True)


def batch(args, rows, pool):
    scans = [json.loads(line) for line in (args.out/"scan.jsonl").read_text(encoding="utf8").splitlines()]
    if {m["char"] for m in scans} != {c for c,r in rows.items() if not uses_custom_model(r)}:
        raise ValueError("incomplete scan")
    targets = sorted(filter(selected, scans), key=lambda m: -m["focus"])
    tasks = [(rows[m["char"]], m, args) for m in targets]
    for i, result in enumerate(pool.imap_unordered(refine, tasks), 1):
        c = result["row"]["char"]
        (args.out/f"{c}.json").write_text(json.dumps(result, ensure_ascii=False), encoding="utf8")
        print(i, len(tasks), c, rows[c]["score"], result["row"]["score"], flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--catalog", type=Path, default=WINDOWS_CATALOG)
    p.add_argument("--refs", type=Path, default=Path("runs/windows/refs.zip"))
    p.add_argument("--font", type=Path, default=Path("runs/model.woff2"))
    p.add_argument("--out", type=Path, default=Path("runs/dual"))
    p.add_argument("--refine", action="store_true")
    p.add_argument("--passes", type=int, default=3)
    p.add_argument("--rounds", type=int, default=140)
    p.add_argument("--extend", help="Continue selected characters from a batch")
    p.add_argument("--offset", type=int, default=0)
    p.add_argument("--workers", type=int, default=4)
    args = p.parse_args()
    rows = load(args.catalog)
    args.out.mkdir(parents=True, exist_ok=True)
    with multiprocessing.Pool(args.workers, initializer=j.init, initargs=(args.font,args.refs)) as pool:
        if args.extend:
            return extend(args, pool)
        if args.refine:
            return batch(args, rows, pool)
        with (args.out/"scan.jsonl").open("w", encoding="utf8") as f:
            for m in pool.imap_unordered(scan, [r for r in rows.values() if not uses_custom_model(r)]):
                print(json.dumps(m, ensure_ascii=False), file=f, flush=True)


if __name__ == "__main__":
    main()
