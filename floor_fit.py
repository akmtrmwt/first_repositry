"""Improve sub-99 Windows routes by local edits or a fresh skeleton trace."""
import argparse
import json
import multiprocessing
from pathlib import Path

import joint_routes as j
from auto_pass import check, search
from site_catalog import DUEL_SPEED, WINDOWS_CATALOG, load


def work(task):
    row, args = task
    c = row["char"]
    if args.rebuild:
        result = search(row)
        print(c, result["reconstructed"], result["row"]["score"], flush=True)
        (args.out/f"{c}.json").write_text(json.dumps(result, ensure_ascii=False), encoding="utf8")
        return
    h = j.bind(j.render, c, j.models[c])
    try:
        progress = []
        for i in range(args.passes):
            if row["score"] >= 99:
                break
            paths = h.evaluate(j.SEARCH, dict(char=c, paths=row["paths"], timed=True,
                budget=True, plateau=True, variant=args.seed+i, fine=True, cells=True,
                joint=True, refine=True, redraw=True, rebuild=i%2==0, coupled=i%3==1,
                rounds=args.rounds, goal=args.goal/100, limit=9, speed=DUEL_SPEED))
            if paths != row["paths"]:
                trial = check(h, c, paths)
                if trial and trial["score"] >= row["score"]:
                    row = trial
            progress.append(row["score"])
            (args.out/f"{c}.json").write_text(json.dumps(dict(row=row, progress=progress),
                                                       ensure_ascii=False), encoding="utf8")
            print(c,i,row["score"],flush=True)
    finally:
        h.dispose()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--catalog", type=Path, default=WINDOWS_CATALOG)
    p.add_argument("--refs", type=Path, default=Path("runs/windows/refs.zip"))
    p.add_argument("--font", type=Path, default=Path("runs/model.woff2"))
    p.add_argument("--out", type=Path, default=Path("runs/floor"))
    p.add_argument("--input", type=Path, default=Path("runs/dual"))
    p.add_argument("--goal", type=float, default=99.95, help="Internal search threshold before full rescoring")
    p.add_argument("--passes", type=int, default=7)
    p.add_argument("--rounds", type=int, default=340)
    p.add_argument("--seed", type=int, default=2800)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--chars")
    p.add_argument("--rebuild", action="store_true")
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    rows = load(args.catalog)
    targets = []
    for c, row in rows.items():
        if row["score"] >= 99 or (args.chars and c not in args.chars):
            continue
        f = args.input/f"{c}.json"
        if f.is_file() and not args.rebuild:
            candidate = json.loads(f.read_text(encoding="utf8"))["row"]
            if candidate["char"] != c:
                raise ValueError(f"Wrong route for {c}")
            row = max(row, candidate, key=lambda r:r["score"])
        if row["score"] < 99:
            targets.append((row,args))
    with multiprocessing.Pool(args.workers, initializer=j.init, initargs=(args.font,args.refs)) as pool:
        list(pool.imap_unordered(work, sorted(targets, key=lambda t:-t[0]["score"])))
