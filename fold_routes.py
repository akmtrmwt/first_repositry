"""Search one-press return strokes on the timed sheet."""
import argparse
import json
import math
import shutil
from pathlib import Path

import numpy as np
from playwright.sync_api import sync_playwright

from local_score import renderer
from optimize_site import SEARCH
from site_catalog import CATALOG, check_font, load, validate
from site_routes import estimate, measure


def fold(line, gap):
    """Offset both sides along the normal to a nearly straight stroke."""
    pts = np.asarray(line, dtype=float)
    lengths = np.r_[0, np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))]
    delta = pts[-1]-pts[0]
    span = np.linalg.norm(delta)
    if not span or gap <= 0:
        raise ValueError("折り返しには離れた端点と正の間隔が必要です")
    offset = np.array([-delta[1], delta[0]]) * (gap/2 / span)
    t = lengths[-1]*np.array([0, .04, .2, .4, .6, .8, .96, 1])
    center = np.column_stack([np.interp(t, lengths, axis) for axis in pts.T])
    return np.vstack([center-offset, center[::-1]+offset]).round(2).tolist()


def candidate(handle, row, indices, gap, rounds):
    paths = [fold(line, gap) if i in indices else line for i, line in enumerate(row["paths"])]
    char = row["char"]
    routes = handle.evaluate(SEARCH, dict(char=char, paths=paths, rounds=rounds))
    result = dict(char=char, source="fold", paths=routes, **measure(handle, char, routes))
    validate(result)
    return result


def alternatives(paths):
    """Try each straight stroke, plus combined returns that fit the time limit."""
    indices = []
    for i, line in enumerate(paths):
        span = math.dist(line[0], line[-1])
        length = sum(map(math.dist, line, line[1:]))
        if span >= 10 and length <= 1.04*span:
            indices.append(i)
    for gap in (1.1, 2.1):
        folded = {i: fold(paths[i], gap) for i in indices}
        groups = [[i] for i in indices]
        if len(indices) > 1:
            groups.append(indices)
        for group in groups:
            trial = [folded[i] if i in group else line for i, line in enumerate(paths)]
            if estimate(trial)[0] <= 285:
                yield dict(indices=group, lines=[folded[i] for i in group])


def improve(handle, row):
    if row["source"] in ("fold", "return"):
        return row
    char = row["char"]
    if char in "二三十":
        n = len(row["paths"])
        candidates = [candidate(handle, row, range(n), gap, rounds)
                      for gap, rounds in [(2.2, 850), (1.7, 1200), (2.6, 1200)]]
        candidates.append(candidate(handle, row, [n-1], 2, 250))
        if char == "三":
            # Continue from the 2.2-gap seed with smaller moves.
            paths = handle.evaluate(SEARCH, dict(char=char, paths=candidates[0]["paths"],
                                                  fine=True, restart=True, rounds=2100, goal=.992))
            trial = dict(char=char, source="fold", paths=paths, **measure(handle, char, paths))
            validate(trial)
            candidates.append(trial)
        eligible = [v for v in candidates if v["seconds"] <= 7.3 and v["speed"] <= 285]
        return max([row]+eligible, key=lambda r: r["score"])
    folds = list(alternatives(row["paths"]))
    if not folds:
        return row
    params = dict(char=char, paths=row["paths"], folds=folds, rounds=32,
                  fine=True, goal=min(.995, row["score"]/100+.007))
    paths = handle.evaluate(SEARCH, params)
    if not paths:
        return row
    speed, seconds = estimate(paths)
    if speed > 285 or seconds > 7.3:
        return row
    trial = dict(char=char, source="fold", paths=paths, **measure(handle, char, paths))
    if trial["score"] <= row["score"]:
        return row
    try:
        validate(trial)
    except ValueError:
        return row
    return trial


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("font", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--catalog", type=Path, default=CATALOG)
    parser.add_argument("--shard", type=int, default=0)
    parser.add_argument("--shards", type=int, default=1)
    args = parser.parse_args()
    if not 0 <= args.shard < args.shards:
        parser.error("invalid shard")
    check_font(args.font)
    rows = load(args.catalog)
    with sync_playwright() as pw, args.output.open("x", encoding="utf8") as out:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        handle = renderer(browser, args.font)
        for row in list(rows.values())[args.shard::args.shards]:
            best = improve(handle, row)
            print(json.dumps(best, ensure_ascii=False), file=out, flush=True)
        browser.close()


if __name__ == "__main__":
    main()
