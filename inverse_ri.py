"""Invert centering and scaling for the Windows 利 skeleton before drawing."""
import json
from pathlib import Path
import shutil

import numpy as np
from playwright.sync_api import sync_playwright

from direct_ri import replay, trace
from local_score import renderer
from optimize_ki import samples
from site_catalog import DUEL_SPEED, WINDOWS_CATALOG, load
from skeleton import thin
from windows_routes import bind, read_refs


def project(mask, box, center, caps=False, margin=4.15):
    """Coordinates are in the 256px canvas. Invert the 104px crop at pixel centers."""
    lines = [np.array(line)*2.56 + np.array(center)-128 for line in trace(mask, max(box))]
    if caps:
        # Limit the cap centers to the desired rectangle. The right and bottom
        # extremes are inside the hook, so add a short stroke from that point.
        low = np.array(center)-np.array(box)/2+margin
        high = np.array(center)+np.array(box)/2-margin
        lines = [np.clip(line, low, high) for line in lines]
        for axis in (0, 1):
            for sign, bound in ((-1, low), (1, high)):
                index = max(range(len(lines)), key=lambda i: (sign*lines[i][:,axis]).max())
                line = lines[index]
                j = int(np.argmax(sign*line[:,axis]))
                tip = line[j].copy()
                tip[axis] = bound[axis]
                if abs(tip[axis]-line[j,axis]) < .65:
                    line[j] = tip
                elif j == 0:
                    lines[index] = np.vstack((tip,line))
                elif j == len(line)-1:
                    lines[index] = np.vstack((line,tip))
                else:
                    lines.append(np.array([line[j],tip]))
    return [(line/2.56).tolist() for line in lines]


def main():
    folder = Path("runs/invert")
    folder.mkdir(exist_ok=True, parents=True)
    ref = read_refs(Path("runs/windows/refs.zip"))[0]["利"]
    mask = thin(np.array(ref["pixels"]).reshape(128,128)/255)
    rows = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        h = bind(renderer(browser,Path("runs/model.woff2")), "利",ref)

        def test(key, paths):
            metrics, drawn = replay(h, paths, mask)
            rows[key] = dict(metrics=metrics, paths=paths)
            np.save(folder/f"{key}.npy",drawn)
            print(key, json.dumps(metrics), flush=True)

        direct = trace(mask,179.2)
        test("direct", direct)
        data = samples(direct, speed=DUEL_SPEED, char="利")
        origin, box = h.evaluate("""(render,data)=>{
            const {origin,bounds}=render({...data,pathOnly:true}).path;
            return [origin,bounds];
        }""",data)
        center = np.array(origin)+np.array(box)/2
        print("initial",origin,box,center,flush=True)
        test("inverse", project(mask,box,center))
        test("caps", project(mask,box,center,True))
        test("catalog",load(WINDOWS_CATALOG)["利"]["paths"])
        for span in range(171,189):
            target = np.rint(np.array(ref["bounds"])*span/max(ref["bounds"])).astype(int)
            center = np.floor(128-target/2)+target/2
            test(str(span),project(mask,target,center,True))
        browser.close()
    (folder/"results.json").write_text(json.dumps(rows))


if __name__ == "__main__":
    main()
