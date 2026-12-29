"""Compare independent timed routes against a fixed Windows reference."""
import argparse
import json
import math
import multiprocessing
from pathlib import Path

import joint_routes as joint
from auto_strokes import extract
from inverse_strokes import paper_center
from site_catalog import WINDOWS_CATALOG, load, validate
from site_routes import estimate, measure
from windows_routes import save

# Approximate control polygons traced on the 128px Windows skeleton.
GUIDES = {
    "半": [
        [(62,15), (62,113)],
        [(29,57), (45,57), (72,56), (97,54)],
        [(16,77), (21,79), (54,78), (110,75)],
        [(41,36), (46,45)],
        [(92,25), (86,35), (80,42), (71,49)],
    ],
    "丁": [
        [(15,23), (37,23), (69,21), (111,18)],
        [(64,21), (64,55), (65,95), (64,107), (60,107), (51,104), (34,95)],
    ],
}


def trace(char, box, gap):
    """Sample guide segments in paper coordinates, with optional return passes."""
    indices = [1, 2] if char == "半" else [0]
    return sample_guides([(g, i in indices) for i, g in enumerate(GUIDES[char])], box, gap)


def sample_guides(guides, box, gap):
    scale = max(box) / (104 * 2.56)
    paths = []
    for guide, horizontal in guides:
        points = []
        for a, b in zip(guide, guide[1:]):
            count = math.ceil(math.dist(a, b) / 6)
            for i in range(count):
                points.append([50 + (x + (y-x)*i/count - 63.5)*scale for x,y in zip(a,b)])
        points.append([50 + (v-63.5)*scale for v in guide[-1]])
        if horizontal and gap:
            points = [[x, y+side*gap] for side in (-1,1) for x,y in points[::-side]]
        paths.append([[round(v, 2) for v in point] for point in points])
    return paths


def fit_guides(guides, box, gap, limit):
    """Drop the longest return passes first, retaining every primary stroke."""
    paths = sample_guides(guides, box, gap)
    if gap:
        folded = [i for i, (_, flag) in enumerate(guides) if flag]
        for i in sorted(folded, key=lambda k: -math.dist(paths[k][0], paths[k][len(paths[k])//2])):
            speed, seconds = estimate(paths, limit=limit)
            if speed == 285 and seconds <= limit:
                break
            paths[i] = sample_guides([guides[i]], box, 0)[0]
    return paths


def score(handle, char, paths, limit):
    speed, seconds = estimate(paths, limit=limit)
    if speed != 285 or seconds > limit:
        return None
    candidate = dict(char=char, paths=paths, source="multi", **measure(handle, char, paths, limit=limit))
    try:
        validate(candidate)
    except ValueError:
        return None
    return candidate


def search(task):
    base, variant, passes, rounds, out, limit, auto, stages, polish = task
    char = base["char"]
    ref = joint.models[char]
    handle = joint.bind(joint.render, char, ref)
    try:
        paths = base["paths"]
        history = []
        guides = None
        if variant and (auto or char in GUIDES):
            size = [179, 182, 175, 184, 177, 180][(variant-1)%6]
            box = [round(v*size/max(ref["bounds"])) for v in ref["bounds"]]
            gap = [0, .65, 1.05, .35][(variant-1)%4]
            if auto:
                guides = extract(ref, max_slope=.34 if variant >= 9 else .22)
                paths = fit_guides(guides, box, gap, limit)
                if not paths:
                    print(char, variant, "empty skeleton", flush=True)
                    return None
            else:
                paths = trace(char, box, gap)
            for stage in range(stages):
                options = dict(box=box, tips=stage>0, patch=stage>=2)
                if stage >= 4:
                    options["boundary"] = True
                if stage:
                    options["center"] = paper_center(handle, char, paths)
                result = handle.evaluate(joint.SEARCH, dict(char=char, paths=paths,
                    timed=True, inverse=options, split=stage>=4, variant=variant+stage*100, rounds=1500))
                paths = result["paths"]
                row = score(handle, char, paths, limit)
                if row:
                    history.append(row)
                    if row["score"] >= 99.5:
                        break
        else:
            if variant:
                index = (variant-1)//2
                if variant % 2:
                    paths = paths.copy()
                    paths[index] = paths[index][::-1]
                else:
                    short = sorted(range(len(paths)), key=lambda i: len(paths[i]))[index]
                    paths = paths[:short]+paths[short+1:]
            row = score(handle, char, paths, limit)
            if row:
                history.append(row)
        if not history:
            print(char, variant, "no valid route", flush=True)
            return None
        row = max(history, key=lambda r:r["score"])
        start = row["score"]
        print(char, variant, "seed", start, flush=True)
        for i in range(passes):
            if row["score"] >= 99.5:
                break
            row = joint.optimize(handle, row, 440+i, rounds, rebuild=True, limit=limit)
            history.append(row)
        for i in range(polish):
            if row["score"] >= 99.5:
                break
            row = joint.optimize(handle, row, 530+i, 480, redraw=True, limit=limit)
            history.append(row)
        data = dict(seed=start, scores=[r["score"] for r in history], row=row)
        if guides is not None:
            data.update(guides=guides, box=box, gap=gap)
        (out/f"{char}-{variant}.json").write_text(json.dumps(data), encoding="utf8")
        print(char, variant, "end", row["score"], flush=True)
        return row
    finally:
        handle.dispose()


def select(rows, candidates):
    """Keep the existing route on ties; break candidate ties by time."""
    best = dict(rows)
    for row in candidates:
        if row is None:
            continue
        c = row["char"]
        if row["score"] <= rows[c]["score"]:
            continue
        if (row["score"], -row["seconds"]) > (best[c]["score"], -best[c]["seconds"]):
            best[c] = row
    return best


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, default=WINDOWS_CATALOG)
    parser.add_argument("--refs", type=Path, required=True)
    parser.add_argument("--font", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--chars", default="半丁演")
    parser.add_argument("--variants", type=int, nargs="+", default=[0,1,2,3,4])
    parser.add_argument("--passes", type=int, default=12)
    parser.add_argument("--rounds", type=int, default=450)
    parser.add_argument("--seconds", type=float, default=9)
    parser.add_argument("--auto", action="store_true", help="Windowsのお手本から主要な筆画を自動抽出")
    parser.add_argument("--stages", type=int, default=4, choices=range(1, 9),
                        help="中心線を合わせる段階数。5段階目から輪郭のずれに沿って筆画を分割")
    parser.add_argument("--polish", type=int, default=0,
                        help="全筆画の再構築後に部分修正だけで追加探索する巡数")
    args = parser.parse_args()
    if args.polish < 0 or not 7.3 <= args.seconds <= 9 or min(args.variants) < 0 or min(args.passes,args.rounds) < 1:
        parser.error("時間は7.3～9秒、初期経路番号は0以上、探索回数は正の整数です")
    rows = load(args.catalog)
    allowed = {c for c in rows if not joint.uses_custom_model(rows[c])} if args.auto else set("半丁演")
    if not args.chars or not set(args.chars) <= allowed or max(args.variants)>12:
        parser.error("対象外の文字、または初期経路番号が範囲外です（0～12）")
    output = args.out / "routes.jsonl"
    if output.resolve() == args.catalog.resolve() or output.resolve() == WINDOWS_CATALOG.resolve():
        parser.error("別の出力先を指定してください")
    joint.read_refs(args.refs)
    joint.font_file(args.font)
    args.out.mkdir(parents=True, exist_ok=True)
    chars = list(dict.fromkeys(args.chars))
    with multiprocessing.Pool(min(4, len(chars)), initializer=joint.init,
                              initargs=(args.font, args.refs)) as pool:
        best = rows
        candidates = []
        for v in dict.fromkeys(args.variants):
            # Each variant starts independently. In automatic mode retire
            # successful characters before scheduling the next shape.
            tasks = [(rows[c], v, args.passes, args.rounds, args.out, args.seconds, args.auto, args.stages, args.polish)
                     for c in chars if not args.auto or best[c]["score"] < 99.5]
            if not tasks:
                break
            candidates.extend(pool.imap(search, tasks))
            best = select(rows, candidates)
    save(best, output)
