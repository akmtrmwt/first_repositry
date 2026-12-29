"""Offline finite-displacement inversion for the Windows scoring raster."""
import argparse
import json
from pathlib import Path

import joint_routes as j
from auto_pass import check
from site_catalog import DUEL_SPEED, WINDOWS_CATALOG, load
from site_routes import measure
from staged_fit import image, skeleton


def metrics(h, row, target):
    actual = skeleton(image(h, row))
    report = {}
    result = measure(h, row["char"], row["paths"], speed=DUEL_SPEED, report=report)
    return dict(score=result["score"], missing=int((target & ~actual).sum()),
                extra=int((actual & ~target).sum()), errors=int((actual ^ target).sum()),
                layout=round(report["layout"], 5), agreement=round(report["agreement"], 5))


def solve(h, row, target, steps):
    history = [metrics(h, row, target)]
    print(history[0], flush=True)
    for i, step in enumerate(steps):
        paths = h.evaluate(j.SEARCH, dict(char=row["char"], paths=row["paths"],
            timed=True, budget=True, plateau=True, variant=920+i, pixelStep=step,
            limit=9, speed=DUEL_SPEED))
        trial = check(h, row["char"], paths)
        if trial:
            m = metrics(h, trial, target)
            if m["score"] >= history[-1]["score"] and m["errors"] < history[-1]["errors"]:
                row = trial
                history.append(dict(iteration=i+1, step=step, **m))
        print(i+1, step, history[-1], flush=True)
    return dict(row=row, history=history)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--char", default="停")
    p.add_argument("--input", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--refs", type=Path, default=Path("runs/windows/refs.zip"))
    p.add_argument("--font", type=Path, default=Path("runs/model.woff2"))
    p.add_argument("--steps", nargs="+", type=float, default=[.24,.45,.12,.65,.32,.16,.08,.04])
    args = p.parse_args()
    row = json.loads(args.input.read_text(encoding="utf8"))["row"] if args.input else load(WINDOWS_CATALOG)[args.char]
    c = row["char"]
    j.init(args.font, args.refs)
    try:
        h = j.bind(j.render, c, j.models[c])
        result = solve(h, row, skeleton(j.models[c]), args.steps)
        args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf8")
    finally:
        j.browser.close()
        j.pw.stop()
