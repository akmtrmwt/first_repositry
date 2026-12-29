"""Retry low-scoring inverse traces with ink connections and alternate spans."""
import argparse
import json
from pathlib import Path
import time

from inverse_batch import cohort, seeds
import joint_routes as j
from auto_pass import check
from site_catalog import DUEL_SPEED, load


def rescue(h, char, ref, state, passes):
    params = dict(char=char, timed=True, cells=True, plateau=True, budget=True,
                  fine=True, diverse=True, speed=DUEL_SPEED, limit=9)
    best = state["row"]
    span, tol = state["span"], state["tolerance"]
    first = state["history"][0]
    options = list(seeds(ref))
    rank = h.evaluate("""(render, data) => {
        const search = (""" + j.SEARCH + """);
        return data.map(d=>search(render,d));
    }""", [dict(params, paths=paths, inspect=True, variant=70200) for _,_,paths in options])
    choices = [(span, tol, best["paths"])]
    choices.extend(options[k] for k in sorted(range(len(rank)),key=lambda i:-rank[i])[:5])
    for s, t, lines in choices:
        candidate = h.evaluate(j.SEARCH, dict(params, paths=lines, joinGaps=True, variant=70200))
        trial = check(h, char, candidate)
        if trial and trial["score"] > best["score"]:
            best, span, tol = trial, s, t
            first = best["score"]
        if best["score"] >= 99.70:
            break
    history = [first, best["score"]]
    print(char, "connected", state["row"]["score"], best["score"], flush=True)
    for i in range(passes):
        if best["score"] >= 99.70:
            break
        paths = h.evaluate(j.SEARCH, dict(params, paths=best["paths"], joint=True,
            refine=True, redraw=True, rebuild=i%3==1, coupled=i%2==1,
            variant=70300+i, rounds=320, goal=.9995))
        if paths != best["paths"]:
            trial = check(h, char, paths)
            if trial and trial["score"] > best["score"]:
                best = trial
        history.append(best["score"])
    return dict(state, row=best, span=span, tolerance=tol, history=history)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, default=Path("runs/inv101"))
    p.add_argument("--out", type=Path, default=Path("runs/inv101-retry1"))
    p.add_argument("--passes", type=int, default=14)
    p.add_argument("--follow", action="store_true")
    args = p.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    rows = cohort(load(args.source/"base.jsonl"))
    j.init(Path("runs/model.woff2"), Path("runs/windows/refs.zip"))
    try:
        for base in rows:
            c = base["char"]
            src = args.source/f"{c}.json"
            dst = args.out/src.name
            while args.follow and not src.is_file():
                if "Traceback" in (args.source/"err").read_text():
                    raise RuntimeError("initial search stopped")
                time.sleep(2)
            if not src.is_file() or dst.exists():
                continue
            d = json.loads(src.read_text(encoding="utf8"))
            if d["row"]["score"] < 99.30:
                h = j.bind(j.render, c, j.models[c])
                try:
                    d = rescue(h, c, j.models[c], d, args.passes)
                finally:
                    h.dispose()
                print(c, "final", d["row"]["score"], flush=True)
            tmp = dst.with_suffix(".tmp")
            tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf8")
            tmp.replace(dst)
    finally:
        j.browser.close()
        j.pw.stop()
