"""Refine the best inverse-normalized trace, retaining only replayed improvements."""
import json
from pathlib import Path

import numpy as np

import joint_routes as j
from auto_pass import check
from direct_ri import replay
from site_catalog import DUEL_SPEED
from skeleton import thin


def refine(h, ref, folder):
    rows = json.loads((folder/"results.json").read_text())
    key = max((k for k in rows if k.isdigit()), key=lambda k: rows[k]["metrics"]["score"])
    best = rows[key]
    mask = thin(np.array(ref["pixels"]).reshape(128,128)/255)
    for i in range(16):
        paths = h.evaluate(j.SEARCH, dict(char="利", paths=best["paths"], timed=True,
            cells=True, plateau=True, budget=True, fine=True, joint=True, diverse=True,
            refine=True, redraw=True, rebuild=i%3==2, coupled=i%2==0,
            variant=68200+i, speed=DUEL_SPEED, rounds=360, limit=9, goal=.9995))
        trial = check(h, "利", paths)
        if trial and trial["score"] > best["metrics"]["score"]:
            metrics, drawn = replay(h, paths, mask)
            assert metrics["score"] == trial["score"]
            best = dict(paths=paths, metrics=metrics, row=trial, start=key)
            (folder/"refined.json").write_text(json.dumps(best))
            np.save(folder/"refined.npy", drawn)
        print(i, best["metrics"]["score"], best["metrics"]["same"], flush=True)
        if best["metrics"]["score"] >= 99.7:
            break


if __name__ == "__main__":
    j.init(Path("runs/model.woff2"), Path("runs/windows/refs.zip"))
    try:
        ref = j.models["利"]
        refine(j.bind(j.render, "利", ref), ref, Path("runs/invert"))
    finally:
        j.browser.close()
        j.pw.stop()
