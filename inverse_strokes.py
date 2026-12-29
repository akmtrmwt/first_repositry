"""Use normalized Windows skeletons to refine existing timed routes offline."""
import argparse
import math
import shutil
from pathlib import Path

import numpy as np
from playwright.sync_api import sync_playwright

from diagnose_asai import font_file
from local_score import renderer
from optimize_site import SEARCH
from site_catalog import WINDOWS_CATALOG, load, route_id, validate
from site_routes import estimate, measure, samples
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


def accept(handle, current, paths, source, *, limit=7.3):
    speed, seconds = estimate(paths, limit=limit)
    if speed != 285 or seconds > limit or paths == current["paths"]:
        return current
    char = current["char"]
    trial = dict(char=char, paths=paths, source=source, **measure(handle, char, paths, limit=limit))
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


def has_diagonal(paths, minimum=9):
    """Look for a sustained slope, excluding small deviations from straight bars."""
    for line in paths:
        run = 0
        last = None
        for (x, y), (u, v) in zip(line, line[1:]):
            dx, dy = u-x, v-y
            length = math.hypot(dx, dy)
            direction = (dx > 0, dy > 0)
            if last != direction:
                run = 0
            last = direction
            run = run+length if min(abs(dx), abs(dy)) >= .38*length else 0
            if run >= minimum:
                return True
    return False


def mismatch(handle, char, paths, target):
    data = samples(paths, speed=285, char=char)
    pixels = handle.evaluate("(render,d)=>Array.from(render({...d,pathOnly:true}).path.pixels)", data)
    return np.count_nonzero(thin(np.asarray(pixels).reshape(128, 128)/255) ^ target)


def fit_ki(handle, row):
    """Rebuild the fitted 木 from its pre-diagonal Windows route."""
    paths = row["paths"]
    box = [173, 171]

    def fit(seed, rounds, **options):
        result = handle.evaluate(SEARCH, dict(char="木", paths=paths, timed=True,
                                              inverse=dict(box=box, **options),
                                              variant=seed, rounds=rounds))
        return result["paths"]

    for seed in (36, 136, 236, 336):
        paths = fit(seed, 2100, tips=seed != 36)

    # Trace the inside of the junction before thinning. These anchors are in
    # the normalized 128px reference. Use the actual 256px drawing origin.
    data = samples(paths, speed=285, char="木")
    origin = handle.evaluate("(render,d)=>render({...d,pathOnly:true}).path.origin", data)
    center = [(x+w/2)/2.56 for x, w in zip(origin, box)]
    junction = [(57, 46), (61, 47), (66, 45), (65, 51), (60, 53), (56, 54)]
    paths.append([[round(v+(a-63.5)*box[0]/(104*2.56), 2) for v, a in zip(center, point)]
                  for point in junction])
    for seed, weight in zip((38, 138, 238, 338), (1.6, .13, 0, 0)):
        paths = fit(seed, 1500, tips=True, region=[51, 36, 73, 59], center=center, weight=weight)

    # The smallest successful subset of the overdraws near pixel (22, 92).
    paths.append([[23.19, 68.38], [24.3, 66.4]])
    return accept(handle, row, paths, "diagonal")


def diagonal(handle, row, ref, rounds=40):
    if row["score"] >= 99.95 or not has_diagonal(row["paths"]):
        return row
    char = row["char"]
    if char == "木" and route_id(row) == "8194dfe0e79168720a8a":
        trial = fit_ki(handle, row)
    else:
        paths = handle.evaluate(SEARCH, dict(char=char, paths=row["paths"], timed=True,
                                            diagonal=True, quick=True, fine=True, variant=16,
                                            rounds=rounds, goal=.9995))
        trial = accept(handle, row, paths, "diagonal")
    if trial is row:
        return row
    target = thin(np.asarray(ref["pixels"]).reshape(128, 128)/255)
    before = mismatch(handle, char, row["paths"], target)
    after = mismatch(handle, char, trial["paths"], target)
    return trial if after < before else row


# Start with the same central structure, then try 本/木 as part of a glyph.
RELATED = "未末米来体休妹味束東果林森困条茶栄楽染乗村枝材秋相央大"


def paper_center(handle, char, paths):
    data = samples(paths, speed=285, char=char)
    return handle.evaluate("""(render,d)=>{
        const {origin,bounds}=render({...d,pathOnly:true}).path;
        return origin.map((v,k)=>(v+bounds[k]/2)/2.56);
    }""", data)


def fit_hon(handle, row):
    """Reconstruct 本 from the four long strokes in the 09b61ad catalog."""
    paths = row["paths"][:4]
    box = [182, 175]
    for stage in range(9):
        options = dict(box=box, tips=stage > 0)
        if stage == 2:
            center = paper_center(handle, "本", paths)
            junction = [(56, 43), (62, 44), (67, 42), (67, 49), (62, 48), (56, 50)]
            paths.append([[round(v+(z-63.5)*182/266.24, 2) for v, z in zip(center, pt)]
                          for pt in junction])
        if 2 <= stage < 6:
            options.update(center=center, region=[51, 34, 74, 56], weight=(1.7, .15, 0, 0)[stage-2])
        if stage >= 6:
            options.update(center=center, patch=True)
        result = handle.evaluate(SEARCH, dict(char="本", paths=paths, timed=True, inverse=options,
                                              variant=3+100*stage+(100 if stage >= 6 else 0),
                                              rounds=1800))
        paths = result["paths"]

    # Jointly fitted caps at (58,15) and (13,96), in percent of paper width.
    paths[0][:4] = [[49.99, 18.37], [49.66, 19.38], [50.03, 20.4]]
    paths[0][-3:] = [[48.56, 17.88], [46.21, 17.45]]
    paths[1][:3] = [[16.26, 72.92], [16.45, 71.3], [20.17, 69.35]]
    paths.append([[16.84, 71.57], [18.51, 71.19]])
    for i in reversed(range(5, len(paths))):
        candidate = paths[:i]+paths[i+1:]
        if measure(handle, "本", candidate)["score"] == 99.95:
            paths = candidate
    return paths


def joint_candidates(handle, row, ref):
    char, paths = row["char"], row["paths"]
    if char == "本" and route_id(row) == "abcc1bc4473a4cd55502":
        yield fit_hon(handle, row)
        return
    if char in "未末米来":
        for stage in range(4):
            options = dict(box=ref["bounds"], tips=stage > 0)
            if stage:
                options.update(center=paper_center(handle, char, paths), region=[49, 50, 76, 76],
                               weight=.35 if stage == 1 else 0, patch=stage >= 2)
            paths = handle.evaluate(SEARCH, dict(char=char, paths=paths, variant=3+100*stage,
                                                timed=True, inverse=options, rounds=1700))["paths"]
            yield paths
    # Retain the original bounding box as another starting point.
    yield handle.evaluate(SEARCH, dict(char=char, paths=row["paths"], timed=True, fine=True,
                                       residual=True, quick=True, variant=17, rounds=240, goal=.9995))


def junction(handle, row, ref):
    if row["score"] >= 99.95:
        return row
    char = row["char"]
    target = thin(np.asarray(ref["pixels"]).reshape(128, 128)/255)
    before = mismatch(handle, char, row["paths"], target)
    best = row
    for paths in joint_candidates(handle, row, ref):
        trial = accept(handle, best, paths, "junction")
        if trial is not best and mismatch(handle, char, paths, target) < before:
            best = trial
            if best["score"] == 99.95:
                break
    return best


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refs", type=Path, required=True)
    parser.add_argument("--catalog", type=Path, default=WINDOWS_CATALOG)
    parser.add_argument("--font", type=Path)
    parser.add_argument("--chars", help="対象の文字列（省略時は全字）")
    parser.add_argument("--output", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--junction", action="store_true", help="本と類似字の交差部と線端を調整")
    mode.add_argument("--diagonal", action="store_true", help="斜線の中心線を調整")
    mode.add_argument("--crossings", action="store_true", help="交差する文字の線端を調整")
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
        default = "本"+RELATED if args.junction else rows
        for char in dict.fromkeys(args.chars or default):
            if args.crossings and not has_crossing(refs[char]):
                continue
            pinned = bind(handle, char, refs[char])
            try:
                row = rows[char]
                before = dict(row, **measure(pinned, char, row["paths"]))
                best = before
                if args.junction:
                    best = junction(pinned, before, refs[char])
                elif args.diagonal:
                    best = diagonal(pinned, before, refs[char])
                elif args.crossings:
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
