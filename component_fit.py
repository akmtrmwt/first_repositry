"""Find short isolated centerlines and refit their strokes on the full character's grid."""
import argparse
import base64
import json
from pathlib import Path

import numpy as np
from scipy.ndimage import distance_transform_edt, label

import joint_routes as joint
from auto_pass import check
from layout_fit import render_path
from optimize_ki import samples
from optimize_site import SEARCH
from site_catalog import DUEL_SPEED, ROOT, WINDOWS_CATALOG, load, route_id
from skeleton import thin

SCRIPT = (ROOT/"component_fit.js").read_text(encoding="utf8")
SOLVE = (SCRIPT.replace("/* RASTER */", (ROOT/"raster.js").read_text(encoding="utf8"))
         .replace("/* SEARCH */", SEARCH))


def components(row, rendered, reference, max_pixels=32):
    """Assign whole strokes to isolated ink islands near their reference component."""
    ink = np.frombuffer(base64.b64decode(rendered["pixels"]), dtype=np.uint8).reshape(128, 128)
    ref = np.asarray(reference["pixels"]).reshape(128, 128)
    adjacent = np.ones((3, 3))
    ids, count = label(ink >= 115, adjacent)
    if count < 2:
        return []
    goal, _ = label(ref >= 115, adjacent)
    desired = thin(ref/255)
    active = thin(ink/255)
    _, nearest = distance_transform_edt(ids == 0, return_indices=True)
    owners = ids[tuple(nearest)]
    origin, size = np.array(rendered["origin"]), np.array(rendered["bounds"])
    groups = {k: [] for k in range(1, count+1)}
    for i, line in enumerate(row["paths"]):
        xy = (np.array(line)*2.56-origin-size/2)*104/max(size)+63.5
        xs, ys = np.clip(np.rint(xy), 0, 127).astype(int).T
        found = set(owners[ys, xs])
        if len(found) == 1:
            owner = found.pop()
            if owner in groups:
                groups[owner].append(i)
        else:
            for k in found:
                groups.pop(k, None)
    candidates = []
    for k, indices in groups.items():
        if not indices or len(indices) == len(row["paths"]):
            continue
        island = ids == k
        match = np.bincount(goal[island])
        if len(match) < 2:
            continue
        component = 1+np.argmax(match[1:])
        target = goal == component
        if np.count_nonzero(target & island) < .55*max(island.sum(), target.sum()):
            continue
        pixels = np.flatnonzero(desired & target)
        if not 2 <= len(pixels) <= max_pixels:
            continue
        diff = np.count_nonzero((desired & target) != (active & island))
        if diff:
            candidates.append(dict(indices=indices, pixels=pixels.tolist(), diff=diff))
    return sorted(candidates, key=lambda g: -g["diff"])


def refine(handle, row, reference, seed=431527, rounds=20, goal=99.90):
    """Accept only complete rule-6 replays that improve the original score."""
    char = row["char"]
    best = row
    rendered = render_path(handle, samples(row["paths"], DUEL_SPEED, char=char))
    for group in components(row, rendered, reference):
        if best["score"] >= goal:
            break
        params = dict(char=char, paths=row["paths"], speed=DUEL_SPEED, variant=seed,
                      rounds=rounds, cells=True, timed=True, graph=group,
                      origin=rendered["origin"], bounds=rendered["bounds"])
        result = handle.evaluate(SOLVE, params)
        if result:
            trial = check(handle, char, result)
            if trial and trial["score"] > best["score"]:
                best = trial
    return best


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, default=WINDOWS_CATALOG)
    parser.add_argument("--chars", required=True)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--goal", type=float, default=99.90)
    parser.add_argument("--seed", type=int, default=431527)
    parser.add_argument("--rounds", type=int, default=20)
    args = parser.parse_args()
    rows = load(args.catalog)
    if not args.chars or set(args.chars)-rows.keys() or not 0 < args.goal <= 99.95 or args.rounds < 1:
        parser.error("文字・目標点・探索回数を確認してください")
    args.root.mkdir(parents=True, exist_ok=True)
    joint.init(ROOT/"runs/model.woff2", ROOT/"runs/windows/refs.zip")
    try:
        joint.models["氏"] = json.loads((ROOT/"runs/inv990/custom.json").read_text(encoding="utf8"))
        for c in dict.fromkeys(args.chars):
            row = rows[c]
            if row["score"] >= args.goal:
                continue
            ref = joint.models[c]
            h = joint.bind(joint.render, c, ref)
            try:
                best = refine(h, row, ref, args.seed, args.rounds, args.goal)
            finally:
                h.dispose()
            print(c, row["score"], best["score"], flush=True)
            if best["score"] > row["score"]:
                path = args.root/(c+".json")
                if path.exists():
                    previous = json.loads(path.read_text(encoding="utf8"))
                    if previous["input"] != route_id(row):
                        raise ValueError(f"{c} の元の経路が異なります")
                    if previous["row"]["score"] >= best["score"]:
                        continue
                state = dict(input=route_id(row), before=row["score"], row=best,
                             stages=[f"component-{args.seed}-{args.rounds}"])
                tmp = path.with_suffix(".tmp")
                tmp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf8")
                tmp.replace(path)
    finally:
        joint.browser.close()
        joint.pw.stop()


if __name__ == "__main__":
    main()
