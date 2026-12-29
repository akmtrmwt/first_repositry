"""Replay every pixel of the Windows 利 skeleton, without per-stroke fitting."""
import json
from pathlib import Path
import shutil
from unittest.mock import patch

import local_score

import numpy as np
from playwright.sync_api import sync_playwright
from scipy.spatial import cKDTree

from local_score import mouse_widths, renderer, score
from optimize_ki import samples
from site_catalog import DUEL_SPEED, TIMED_WIDTH, WINDOWS_CATALOG, load
from site_routes import estimate, skeleton_edges
from skeleton import thin
from windows_routes import bind, read_refs


def trace(mask, span):
    edges = skeleton_edges(mask)
    assert set().union(*map(set, edges)) == set(zip(*np.nonzero(mask.T)))
    return [[[50 + (float(v)-63.5)*span/(104*2.56) for v in p] for p in line]
            for line in edges]


def replay(handle, paths, ref):
    data = samples(paths, speed=DUEL_SPEED, char="利")
    data["mode"] = "timed"
    data["strokes"] = [mouse_widths(s, TIMED_WIDTH) for s in data["strokes"]]
    images = handle.evaluate("(render,d)=>render(d)", data)
    report = {}
    result = score(images, report=report)
    mask = thin(np.array(images["path"]["pixels"]).reshape(128,128)/255)
    ratio = lambda box: np.maximum(.14, np.array(box)/max(box))
    box = images["path"]["bounds"]
    stretch = np.clip(ratio(images["ref"]["bounds"])/ratio(box), 1/1.28, 1.28)
    out = (np.argwhere(mask)[:,::-1]-64)*stretch+64
    target = np.argwhere(ref)[:,::-1]
    dist = cKDTree(target).query(out)[0]
    rev = cKDTree(out).query(target)[0]
    metrics = dict(score=result["score"], layout=round(report["layout"],4),
                   agreement=round(report["agreement"],4), box=box,
                   same=int((ref & mask).sum()), count=len(out),
                   mean=round(float(dist.mean()),4), reverse=round(float(rev.mean()),4),
                   within=int((rev<=1).sum()), points=sum(map(len,data["strokes"])),
                   seconds=round(estimate(paths,speed=DUEL_SPEED)[1],3), lines=len(paths))
    return metrics, mask


if __name__ == "__main__":
    folder = Path("runs/direct")
    folder.mkdir(parents=True,exist_ok=True)
    ref = read_refs(Path("runs/windows/refs.zip"))[0]["利"]
    mask = thin(np.array(ref["pixels"]).reshape(128,128)/255)
    print("reference",ref["bounds"],mask.sum(),flush=True)
    rows = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        h = bind(renderer(browser,Path("runs/model.woff2")), "利",ref)
        for key in ["catalog",179.2,*range(170,191)]:
            paths = load(WINDOWS_CATALOG)["利"]["paths"] if key=="catalog" else trace(mask,key)
            metrics, drawn = replay(h,paths,mask)
            rows[str(key)] = dict(metrics=metrics,paths=paths)
            np.save(folder/f"{key}.npy",drawn)
            print(key,metrics,flush=True)
        # Diagnostic only. Keep the original paper center and input scale,
        # without re-fitting the bounds of the new ink. Do not score this mask.
        source = local_score.RENDER
        fixed = source[:source.index("        const scale = side")] + """
        const scale = side / 179.2;
        const out = surface(n);
        out.drawImage(ctx.canvas, n/2-128*scale, n/2-128*scale, 256*scale, 256*scale);
        return {pixels:alpha(out), bounds:[w,h], origin:[left,top]};
    }"""
        with patch.object(local_score, "RENDER", fixed):
            paint = renderer(browser, Path("runs/model.woff2"))
            data = samples(rows["179.2"]["paths"], speed=DUEL_SPEED, char="利")
            pixels = paint.evaluate("(render,d)=>Array.from(render({...d,pathOnly:true}).path.pixels)", data)
            diagnostic = thin(np.array(pixels).reshape(128,128)/255)
            print("fixed", (diagnostic & mask).sum(), diagnostic.sum())
            np.save(folder/"fixed.npy", diagnostic)
        browser.close()
    np.save(folder/"ref.npy",mask)
    (folder/"results.json").write_text(json.dumps(rows))
