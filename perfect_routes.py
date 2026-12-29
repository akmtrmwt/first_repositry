"""Batch centerline fitting against pinned Windows references. No online play."""
import argparse
import csv
import math
import shutil
from pathlib import Path

import numpy as np
from playwright.sync_api import sync_playwright

from diagnose_asai import font_file
from inverse_strokes import accept, mismatch, paper_center
from local_score import renderer
from optimize_site import SEARCH
from site_catalog import WINDOWS_CATALOG, load, route_id
from site_routes import measure
from skeleton import thin
from windows_routes import bind, read_refs, save, uses_custom_model


def skeleton(ref):
    return thin(np.asarray(ref["pixels"]).reshape(128, 128)/255)


GOAL = 99.50


def complexity(target):
    """Prefer short skeletons with runs along the horizontal or vertical axis."""
    y, x = np.nonzero(target)
    straight = np.zeros(len(y), dtype=bool)
    mask = np.pad(target, 4)
    y, x = y+4, x+4
    for step in (2, 3, 4):
        straight |= mask[y, x+step] | mask[y, x-step] | mask[y+step, x] | mask[y-step, x]
    return int(len(x)+4*(~straight).sum())


def priority(counts):
    """Finish close fits before starting more complex characters."""
    return sorted(counts, key=lambda c: (counts[c][0] > 12, counts[c][1], c))


def optimal_box(box):
    # Integer sizes keep raster edges stable. Preserve the reference aspect.
    options = [[round(v*n/max(box)) for v in box] for n in range(174, 187)]
    return min(options, key=lambda a: abs(math.log(a[0]*box[1]/(a[1]*box[0]))))


def search(handle, row, ref, *, thorough=False):
    """Yield candidates lazily so full scoring can stop the next search stage."""
    char, original = row["char"], row["paths"]
    near = mismatch(handle, char, original, skeleton(ref)) <= 12
    paths = original
    box = ref["bounds"]
    if not thorough and not near and max(box) < 171:
        box = optimal_box(box)
    stages = 6 if thorough or near else 3
    for stage in range(stages):
        refine = stage >= 4
        options = dict(box=box, tips=near or stage > 0, patch=near or stage > 0,
                       boundary=refine)
        if options["tips"]:
            options["center"] = paper_center(handle, char, paths)
        variant = 451+100*(stage-4) if refine else (82 if near else 3)+100*stage
        rounds = 1500 if refine else 1200 if near else 1000 if thorough else 700
        result = handle.evaluate(SEARCH, dict(char=char, paths=paths, timed=True,
                                              split=near or stage >= 2, inverse=options,
                                              variant=variant, rounds=rounds))
        paths = result["paths"]
        yield paths
        errors = len(result["errors"])
        if not errors:
            yield recenter(handle, char, paths)
            break
        if stage == 3 and errors > 10:
            break
        if stages == 3 and stage == 1 and errors > 18:
            break

    if not thorough or (max(box) >= 171 and errors > 2):
        return
    # A different initialization may resolve the last pixels or a size penalty.
    box = optimal_box(box) if max(box) < 171 else box
    for restart in range(3):
        if not restart:
            paths = original
        elif errors:
            break
        for stage in range(4):
            options = dict(box=box, tips=stage > 0, patch=stage > 0)
            if restart:
                options["margin"] = (3.84, 4.02)[restart-1]
            if stage:
                options["center"] = paper_center(handle, char, paths)
            seed = (27, 39, 40)[restart]+100*stage
            result = handle.evaluate(SEARCH, dict(char=char, paths=paths, timed=True,
                                                  split=stage >= 2, inverse=options,
                                                  variant=seed, rounds=1000))
            paths = result["paths"]
            yield paths
            errors = len(result["errors"])
            if not errors:
                break


def recenter(handle, char, paths):
    # A whole pixel shift on the 256px canvas preserves subpixel phase.
    center = paper_center(handle, char, paths)
    delta = [round((50-v)*2.56)/2.56 for v in center]
    return [[[round(v+d, 8) for v, d in zip(pt, delta)] for pt in line] for line in paths]


def fit_mi(handle, row, ref):
    """Replay the calibration of 未 from the original 11-pixel residual."""
    paths = row["paths"]
    for j, seed in enumerate((2, 102, 15, 115, 215)):
        options = dict(box=ref["bounds"], tips=True, patch=True,
                       center=paper_center(handle, "未", paths))
        if j >= 2:
            options.update(region=[102, 92, 114, 102], weight=(.55, .11, 0)[j-2])
        paths = handle.evaluate(SEARCH, dict(char="未", paths=paths, timed=True,
                                            inverse=options, variant=seed,
                                            rounds=1600 if j < 2 else 1200))["paths"]
    # Keep the two brush caps separate at the left branch. A continuous
    # stroke fills the two edge pixels at (55,65) and (54,66).
    left = paths[2]
    paths[2:3] = [left[:6]+[[40.37, 54.78], [42.55, 52.21]],
                  [[44.52, 50.47]]+left[7:]]
    target = skeleton(ref)
    for i in reversed(range(6, len(paths))):
        candidate = paths[:i]+paths[i+1:]
        if not mismatch(handle, "未", candidate, target):
            paths = candidate
    return recenter(handle, "未", paths)


def select(handle, row, ref, candidates, goal=GOAL):
    if row["score"] >= goal:
        return row
    char = row["char"]
    target = skeleton(ref)
    before = mismatch(handle, char, row["paths"], target)
    best = row
    for paths in candidates:
        if any(not 0 < v < 100 for line in paths for pt in line for v in pt):
            continue
        if any(max(math.dist(line[0], pt) for pt in line) < .25 for line in paths):
            continue
        trial = accept(handle, best, paths, "split")
        if trial is not best and mismatch(handle, char, paths, target) < before:
            best = trial
            if trial["score"] >= goal:
                break
    return best


def optimize_cells(handle, row, goal=GOAL, *, budget=False):
    """Use grid loss to propose edits, then gate each batch on full timed scoring."""
    for variant in (range(61, 71) if budget else range(51, 61)):
        if row["score"] >= goal:
            break
        paths = handle.evaluate(SEARCH, dict(
            char=row["char"], paths=row["paths"], timed=True, fine=True,
            cells=True, budget=budget, variant=variant, rounds=500, goal=goal/100))
        row = accept(handle, row, paths, "cells")
    if budget and row["score"] < goal:
        paths = handle.evaluate(SEARCH, dict(
            char=row["char"], paths=row["paths"], timed=True, fine=True,
            cells=True, budget=True, plateau=True, variant=91, rounds=1000, goal=goal/100))
        row = accept(handle, row, paths, "cells")
    return row


def optimize_cause(handle, row, goal=99, *, start=101, stages=8):
    """Re-evaluate the limiting geometry metric whenever a route improves."""
    for variant in range(start, start+stages):
        if row["score"] >= goal:
            break
        report = {}
        measure(handle, row["char"], row["paths"], report=report)
        paths = handle.evaluate(SEARCH, dict(
            char=row["char"], paths=row["paths"], timed=True, fine=True,
            cells=True, budget=True, plateau=True, cause=report["branch"],
            balance=(.85 if variant%2 else .45) if variant>=116 else 0,
            variant=variant, rounds=650, goal=goal/100))
        row = accept(handle, row, paths, "cause")
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refs", required=True, type=Path)
    parser.add_argument("--catalog", type=Path, default=WINDOWS_CATALOG)
    parser.add_argument("--font", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--chars")
    parser.add_argument("--exclude-report", type=Path, action="append", default=[],
                        help="Skip characters in the char column of a previous CSV")

    parser.add_argument("--limit", type=int, default=33)
    parser.add_argument("--goal", type=float, default=GOAL)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--cells", action="store_true", help="4×4領域の減点を使って探索する")
    mode.add_argument("--cells-budget", action="store_true", help="16領域の再探索で候補ごとに描画時間を制限する")
    mode.add_argument("--by-cause", action="store_true", help="一致度と配置評価のうち低い方に合わせて探索")
    mode.add_argument("--thorough", action="store_true", help="候補数と再探索回数を増やす")
    args = parser.parse_args()
    if not 0 < args.goal <= 99.95:
        parser.error("目標は0点より大きく99.95点以下にしてください")
    rows = load(args.catalog)
    refs, _ = read_refs(args.refs)
    if set(refs) != set(rows) or set(args.chars or "")-set(rows) or args.limit <= 0:
        parser.error("全字のお手本、対象内の文字、正の件数を指定してください")
    if args.output.exists() or args.output.with_suffix(".tmp").exists():
        parser.error("出力は新しいファイル名を指定してください")
    excluded = set()
    for report in args.exclude_report:
        with report.open(encoding="utf-8-sig", newline="") as f:
            excluded.update(r["char"] for r in csv.DictReader(f))
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        handle = renderer(browser, font_file(args.font))
        counts = {}
        for char in dict.fromkeys(args.chars or rows):
            if uses_custom_model(rows[char]):
                # Font-only ZIPs do not encode the current custom model.
                continue
            if char in excluded or rows[char]["score"] >= args.goal:
                continue
            pinned = bind(handle, char, refs[char])
            try:
                target = skeleton(refs[char])
                counts[char] = mismatch(pinned, char, rows[char]["paths"], target), complexity(target)
            finally:
                pinned.dispose()
        for char in priority(counts)[:args.limit]:
            pinned = bind(handle, char, refs[char])
            try:
                row = rows[char]
                row = dict(row, **measure(pinned, char, row["paths"]))
                if args.by_cause:
                    for start, stages in ((101, 8), (109, 7), (116, 6), (130, 8)):
                        row = optimize_cause(pinned, row, args.goal, start=start, stages=stages)
                        if row["score"] >= args.goal:
                            break
                    previous = rows[char]
                    rows[char] = row
                    print(char, previous["score"], "->", row["score"], flush=True)
                    continue
                if args.cells or args.cells_budget:
                    rows[char] = optimize_cells(pinned, row, args.goal, budget=args.cells_budget)
                    print(char, row["score"], "->", rows[char]["score"], flush=True)
                    continue
                ref = refs[char]
                if char == "未" and route_id(row) == "b6f8d710d5f1a191eae3":
                    candidates = [fit_mi(pinned, row, ref)]
                else:
                    candidates = search(pinned, row, ref, thorough=args.thorough)
                best = select(pinned, row, ref, candidates, args.goal)
                rows[char] = best
                print(char, row["score"], "->", best["score"], flush=True)
            finally:
                pinned.dispose()
        browser.close()
    save(rows, args.output)


if __name__ == "__main__":
    main()
