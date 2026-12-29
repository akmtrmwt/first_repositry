"""Resume the Windows catalog's lower tail, keeping the best full replay."""
import argparse
import multiprocessing
from pathlib import Path

import joint_routes as j
from focus997 import optimize
from site_catalog import load


def cohort(rows):
    return sorted((r for r in rows.values() if r["score"] < 99.30), key=lambda r:r["score"])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=Path("runs/min993"))
    p.add_argument("--refs", type=Path, default=Path("runs/windows/refs.zip"))
    p.add_argument("--font", type=Path, default=Path("runs/model.woff2"))
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--passes", type=int, default=8)
    p.add_argument("--rounds", type=int, default=260)
    p.add_argument("--seed", type=int, default=18000)
    p.add_argument("--chars")
    p.add_argument("--diverse", action="store_true")
    args = p.parse_args()
    args.target = 99.30
    rows = cohort(load(args.out/"base.jsonl"))
    if args.chars:
        rows = [r for r in rows if r["char"] in args.chars]
    with multiprocessing.Pool(args.workers, initializer=j.init, initargs=(args.font,args.refs)) as pool:
        for i,d in enumerate(pool.imap_unordered(optimize, [(r,args) for r in rows]),1):
            print(i,len(rows),d["row"]["char"],d["before"],d["row"]["score"],len(d["history"]),flush=True)
