"""Try independent centerline traces at different paper sizes before joint fitting."""
import argparse
import json
from pathlib import Path
import multiprocessing

import joint_routes as j
from auto_strokes import extract
from auto_pass import check
from multi_start import sample_guides
from site_catalog import DUEL_SPEED, load, route_id
from min993 import cohort


def trace(task):
    row, args = task
    c = row["char"]
    target = args.out/f"{c}.json"
    if target.is_file():
        return json.loads(target.read_text())
    ref = j.models[c]
    h = j.bind(j.render, c, ref)
    guides = extract(ref)
    try:
        choices = []
        for step, gap in enumerate([0, .4, .7, .95]):
            for span in [178, 184, 172, 188]:
                box = [round(v*span/max(ref["bounds"])) for v in ref["bounds"]]
                paths = sample_guides(guides, box, gap)
                if not paths:
                    continue
                trial = h.evaluate(j.SEARCH, dict(char=c, paths=paths, timed=True,
                    inverse=dict(box=box), variant=7+step, speed=DUEL_SPEED, rounds=0))
                paths = trial["paths"]
                value = h.evaluate(j.SEARCH, dict(char=c, paths=paths, timed=True, inspect=True,
                    variant=80, plateau=True, speed=DUEL_SPEED))
                choices.append((value, paths))
        best = row
        progress = []
        for raw, paths in sorted(choices, key=lambda t:-t[0])[:args.starts]:
            chain = [round(raw, 3)]
            for i in range(args.passes):
                paths = h.evaluate(j.SEARCH, dict(char=c, paths=paths, timed=True,
                    budget=True, plateau=True, variant=20300+i, fine=True, cells=True,
                    joint=True, refine=True, redraw=True, rebuild=i%2==0, coupled=i%3==1,
                    rounds=args.rounds, goal=.993, limit=9, speed=DUEL_SPEED))
                trial = check(h, c, paths)
                if not trial:
                    break
                chain.append(trial["score"])
                if trial["score"] > best["score"]:
                    best = trial
                if best["score"] >= 99.30:
                    break
            progress.append(chain)
            if best["score"] >= 99.30:
                break
        d = dict(row=best, input=route_id(row), before=row["score"], progress=progress)
        target.write_text(json.dumps(d, ensure_ascii=False))
        return d
    finally:
        h.dispose()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base", type=Path, default=Path("runs/min993/base.jsonl"))
    p.add_argument("--out", type=Path, default=Path("runs/traced"))
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--passes", type=int, default=5)
    p.add_argument("--starts", type=int, default=1)
    p.add_argument("--rounds", type=int, default=180)
    p.add_argument("--chars")
    args = p.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    rows = cohort(load(args.base))
    if args.chars:
        rows = [r for r in rows if r["char"] in args.chars]
    with multiprocessing.Pool(args.workers, initializer=j.init,
            initargs=(Path("runs/model.woff2"),Path("runs/windows/refs.zip"))) as pool:
        for d in pool.imap_unordered(trace, [(r,args) for r in rows]):
            print(d["row"]["char"],d["before"],d["row"]["score"],d["progress"],flush=True)
