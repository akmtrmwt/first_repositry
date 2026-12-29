"""Optimize the four largest initial layout residuals with a dual acceptance check."""
import argparse
import json
from pathlib import Path

import numpy as np

import joint_routes as j
from auto_pass import check
from site_catalog import DUEL_SPEED
from site_routes import measure
from skeleton import features, grid
from staged_fit import image


def residuals(ref, path):
    def points(p):
        return features(np.array(p["pixels"]).reshape(128, 128)/255)

    def ratio(p):
        return np.maximum(.14, np.array(p["bounds"])/max(p["bounds"]))

    a, b = points(ref), points(path)
    b[:, :2] *= (ratio(ref)/ratio(path)).clip(1/1.28, 1.28)
    delta = grid(a)/a[:, 4].sum() - grid(b)/b[:, 4].sum()
    return 28*abs(delta[:, 2]) + 31*np.linalg.norm(delta[:, :2], axis=1)


def assess(h, ref, row):
    report = {}
    result = measure(h, row["char"], row["paths"], speed=DUEL_SPEED, report=report)
    return dict(score=result["score"], layout=report["layout"], agreement=report["agreement"],
                cells=residuals(ref, image(h, row)).tolist())


def improves(new, old):
    return (new["score"] >= old["score"] and new["layout"] > old["layout"]
            and new["agreement"] > old["agreement"])


def run(h, ref, data, args):
    row = data["row"]
    first = assess(h, ref, row)
    priority = np.argsort(-np.array(first["cells"]))[:4].tolist()
    history = [first]
    if args.resume:
        priority = data["priority"]
        history = data["history"]
        if history[-1]["score"] != first["score"] or any(
                abs(first[k]-history[-1][k]) > 1e-8 for k in ("layout", "agreement")):
            raise ValueError("Starting metrics differ from the saved run")
    for i in range(args.passes):
        seed = args.seed+i
        paths = h.evaluate(j.SEARCH, dict(char=row["char"], paths=row["paths"],
            timed=True, budget=True, plateau=True, variant=seed, priority=priority,
            fine=True, cells=True, joint=True, refine=True, redraw=True,
            rebuild=i%2==0, coupled=i%3==0, rounds=args.rounds, goal=.9995,
            limit=9, speed=DUEL_SPEED))
        if paths != row["paths"]:
            trial = check(h, row["char"], paths)
            if trial:
                m = assess(h, ref, trial)
                if improves(m, history[-1]):
                    history.append(dict(seed=seed, **m))
                    row = trial
        m = history[-1]
        print(seed, m["score"], round(m["layout"],6), round(m["agreement"],6),
              round(sum(m["cells"][k] for k in priority),6), flush=True)
        args.out.write_text(json.dumps(dict(row=row, priority=priority, history=history),
                                       ensure_ascii=False, indent=2), encoding="utf8")
        if m["score"] >= 99.95:
            break


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", type=Path, default=Path("docs/tei-result.json"))
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--refs", type=Path, default=Path("runs/windows/refs.zip"))
    p.add_argument("--font", type=Path, default=Path("runs/model.woff2"))
    p.add_argument("--resume", action="store_true", help="Keep the initial priority cells and accepted history")
    p.add_argument("--passes", type=int, default=16)
    p.add_argument("--rounds", type=int, default=540)
    p.add_argument("--seed", type=int, default=1300)
    args = p.parse_args()
    data = json.loads(args.input.read_text(encoding="utf8"))
    c = data["row"]["char"]
    j.init(args.font, args.refs)
    try:
        run(j.bind(j.render, c, j.models[c]), j.models[c], data, args)
    finally:
        j.browser.close()
        j.pw.stop()
