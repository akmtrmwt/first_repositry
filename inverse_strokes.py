"""Use normalized Windows skeletons to refine existing timed routes offline."""
import argparse
import shutil
from pathlib import Path

import numpy as np
from playwright.sync_api import sync_playwright

from diagnose_asai import font_file
from local_score import renderer
from optimize_site import SEARCH
from site_catalog import WINDOWS_CATALOG, load, route_id, validate
from site_routes import estimate, measure
from skeleton import thin
from windows_routes import bind, read_refs, save


def horizontal_seed(ref, count, gap=.8):
    """Separate the horizontal bands in 二 or 三, folding each stroke back."""
    y, x = np.where(thin(np.asarray(ref["pixels"]).reshape(128, 128)/255))
    cuts = np.flatnonzero(np.diff(y) > 1) + 1
    if len(cuts)+1 != count:
        raise ValueError("横線を分離できません")
    paths = []
    for u, v in zip(np.split(x, cuts), np.split(y, cuts)):
        heights = {i: np.median(v[u == i]) for i in np.unique(u)}
        left, right = min(heights), max(heights)
        if right-left < 2 or len(heights) != right-left+1:
            raise ValueError("横線の中心線が途切れています")
        # The pen is round, so extend past the two centerline endpoints.
        coords = np.linspace(left-3.8, right+2.4, int((right-left)/5)+3)
        path = []
        for side in (-1, 1):
            for z in coords[::-side]:
                center = heights[int(np.clip(round(z), left+1, right-1))]
                path.append([round(50+(z-63.5)*.675, 2), round(50+(center-63.5)*.675+side*gap, 2)])
        paths.append(path)
    return paths


def accept(handle, current, paths, source):
    speed, seconds = estimate(paths)
    if speed != 285 or seconds > 7.3 or paths == current["paths"]:
        return current
    char = current["char"]
    trial = dict(char=char, paths=paths, source=source, **measure(handle, char, paths))
    validate(trial)
    return trial if trial["score"] > current["score"] else current


def guided(handle, row, rounds=120):
    paths = handle.evaluate(SEARCH, dict(char=row["char"], paths=row["paths"], timed=True,
                                        guided=True, quick=True, fine=True, variant=14,
                                        rounds=rounds, goal=.9995))
    return accept(handle, row, paths, "guided")


def folded(handle, row, ref):
    char = row["char"]
    paths = horizontal_seed(ref, 2 if char == "二" else 3) if char != "十" else row["paths"]
    # Seeds and normalized bounding boxes selected using the Windows subset.
    box, seed, alignment = {"二": ([180, 114], 58, 1), "三": ([183, 140], 58, 3),
                            "十": ([170, 174], 56, 2)}[char]
    stages = [(seed, 1600, {}), (alignment, 2200, dict(box=box))]
    if char == "三":
        stages.extend([(23, 1600, dict(box=box, tips=True)),
                       (42, 1800, dict(box=box, tips=True))])
    best = row
    for variant, rounds, settings in stages:
        if char == "三" and variant == 42:
            # The previous fit matches the skeleton but is two pixels short.
            # Expand the top and bottom at their extreme control points.
            min(paths[0], key=lambda pt: pt[1])[1] -= .64
            max(paths[2], key=lambda pt: pt[1])[1] += .44
        result = handle.evaluate(SEARCH, dict(char=char, paths=paths, timed=True,
                                              inverse=settings, variant=variant, rounds=rounds))
        paths = result["paths"]
        best = accept(handle, best, paths, "inverse")
        if best["score"] == 99.95:
            break
    return best


def has_crossing(ref):
    """Look for four connected arms leaving a 9x9 neighborhood."""
    from scipy.ndimage import label

    mask = thin(np.asarray(ref["pixels"]).reshape(128, 128)/255)
    y, x = np.nonzero(mask)
    ring = [mask[y+dy, x+dx] for dy, dx in
            [(-1,0), (-1,1), (0,1), (1,1), (1,0), (1,-1), (0,-1), (-1,-1)]]
    forks = sum(p & ~ring[i-1] for i, p in enumerate(ring)) >= 3
    padded = np.pad(mask, 4)
    for i, j in zip(y[forks], x[forks]):
        components, _ = label(padded[i:i+9, j:j+9], np.ones((3, 3)))
        a = components == components[4, 4]
        edge = np.concatenate((a[0, :-1], a[:-1, -1], a[-1, :0:-1], a[:0:-1, 0]))
        if np.count_nonzero(edge & ~np.roll(edge, 1)) >= 4:
            return True
    return False


def fit_ten(handle, row):
    """Refit the 170x174 folded 十 route about its measured center (129,128)."""
    box = [178, 182]
    paths = [[[round(50+(v-o/2.56)*182/174, 2) for v, o in zip(q, [129, 128])]
              for q in line] for line in row["paths"]]
    points = [pt for line in paths for pt in line]
    for k in range(2):
        for sign in (-1, 1):
            extreme = max(points, key=lambda pt: sign*pt[k])
            limit = 50+sign*(box[k]/2-4.03)/2.56
            for pt in points:
                if sign*(pt[k]-limit) > 0 or pt is extreme:
                    pt[k] = round(limit, 2)
    result = handle.evaluate(SEARCH, dict(char="十", paths=paths, timed=True,
                                          inverse=dict(box=box, tips=True), variant=4, rounds=2400))
    lines = result["paths"]
    # Fitted entry and return for the left tip of the first folded stroke.
    lines[0][:2] = [[16.65, 44.4], [16.73, 46.27], [20.52, 46.25]]
    lines[0][-2:] = [[20.44, 47.25], [16.82, 46.08]]
    return accept(handle, row, lines, "cap")


def capped(handle, row, rounds=96):
    if row["char"] == "十" and route_id(row) == "81af221c9e7185fc4fff":
        row = fit_ten(handle, row)
    if row["score"] >= 99.95:
        return row
    paths = handle.evaluate(SEARCH, dict(char=row["char"], paths=row["paths"], timed=True,
                                        caps=True, quick=True, fine=True, variant=15,
                                        rounds=rounds, goal=.9995))
    return accept(handle, row, paths, "cap")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refs", type=Path, required=True)
    parser.add_argument("--catalog", type=Path, default=WINDOWS_CATALOG)
    parser.add_argument("--font", type=Path)
    parser.add_argument("--chars", help="対象の文字列（省略時は全字）")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--crossings", action="store_true", help="交差する文字の線端を調整")
    args = parser.parse_args()
    if args.output.exists() or args.output.with_suffix(".tmp").exists():
        parser.error("出力は新しいファイル名を指定してください")
    refs, _ = read_refs(args.refs)
    rows = load(args.catalog)
    if set(refs) != set(rows) or set(args.chars or "") - set(rows):
        parser.error("全字のお手本と配布フォント内の文字を指定してください")
    font = font_file(args.font)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        handle = renderer(browser, font)
        for char in dict.fromkeys(args.chars or rows):
            if args.crossings and not has_crossing(refs[char]):
                continue
            pinned = bind(handle, char, refs[char])
            try:
                row = rows[char]
                before = dict(row, **measure(pinned, char, row["paths"]))
                best = before
                if args.crossings:
                    best = capped(pinned, before)
                elif best["score"] < 99.95:
                    best = guided(pinned, before)
                    if char in "二三十":
                        candidate = folded(pinned, before, refs[char])
                        if candidate["score"] > best["score"]:
                            best = candidate
                rows[char] = best
                print(char, before["score"], "->", best["score"], flush=True)
            finally:
                pinned.dispose()
        browser.close()
    save(rows, args.output)


if __name__ == "__main__":
    main()
