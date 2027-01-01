"""Fit an integer crop to the Windows reference, then repair the thinned centerline."""
import argparse
import base64
import json
import math
from pathlib import Path

import numpy as np

import layout_fit as fit
from skeleton import thin
from auto_pass import check
from local_score import placement
from optimize_ki import samples
from site_catalog import DUEL_SPEED, MAX_DUEL_STROKES, ROOT, WINDOWS_CATALOG, load, route_id

SCRIPT = (ROOT / "aspect_fit.js").read_text(encoding="utf8").replace("/* SEARCH */", fit.j.SEARCH)


def target_bounds(actual, reference):
    """Keep the current longest side, matching the model's aspect to one pixel."""
    scale = max(actual) / max(reference)
    return [max(1, round(side * scale)) for side in reference]


def placement_ceiling(bounds, reference):
    """Maximum rule 6 score at this crop size, assuming perfect centering."""
    target = [side * (256 - 2 * 256 * .15) / max(reference) for side in reference]
    ratio = math.hypot(*bounds) / math.hypot(*target)
    return placement(9995, (0, 0), ratio, side=max(bounds), rules=6) / 100


def reachable_bounds(actual, reference, goal):
    """Keep the nearest integer scale whose placement cap allows the goal."""
    bounds = target_bounds(actual, reference)
    if placement_ceiling(bounds, reference) >= goal:
        return bounds
    # Move toward the unpenalized reference size, preserving its aspect.
    for side in sorted(range(1, 257), key=lambda n: abs(n - max(actual))):
        candidate = target_bounds([side, side], reference)
        if placement_ceiling(candidate, reference) >= goal:
            return candidate
    return bounds


def closer_bounds(actual, reference, goal):
    """Try up to three nearby integer crops that more than halve aspect error."""
    def error(box):
        return abs(box[0] * reference[1] / (box[1] * reference[0]) - 1)

    threshold = .45 * error(actual)
    candidates = (target_bounds([side, side], reference) for side in range(1, 257))
    valid = (box for box in candidates if error(box) < threshold
             and placement_ceiling(box, reference) >= goal)
    return sorted(valid, key=lambda box: abs(max(box) - max(actual)))[:3]


def rebalance(handle, row, candidates, goal, seed):
    """Try two independent near-centerline routes, including temporary score dips."""
    best = row
    tried = []
    for candidate in sorted(candidates, key=lambda r: r["score"], reverse=True):
        if best["score"] >= goal or len(tried) >= 2:
            break
        if candidate["score"] > best["score"]:
            best = candidate
        if best["score"] >= goal:
            break
        if candidate["score"] < 99.30 or candidate["paths"] in tried:
            continue
        tried.append(candidate["paths"])
        result = fit.refine_projection(handle, candidate, seed + ord(row["char"]),
                                       1850, goal, .00055, "mixed", passes=5)
        if result["score"] > best["score"]:
            best = result
    return best


def finish_skeleton(handle, best, trial, opts, goal, rounds):
    """Recheck every change with the full scorer, including placement and ink."""
    paths = trial["lines"]
    candidate = check(handle, opts["char"], paths)
    if not candidate:
        return best
    if candidate["score"] > best["score"]:
        best = candidate
    if best["score"] >= goal or trial["remaining"] or not rounds:
        return best

    # Adjusting coverage can introduce new crossings on an unchanged skeleton.
    for mode in ("repairCrossings", "matchInk", "repairCrossings"):
        params = dict(opts, paths=paths, rounds=rounds)
        params[mode] = True
        updated = handle.evaluate(SCRIPT, params)
        if not updated:
            if mode == "matchInk":
                break
            continue
        candidate = check(handle, opts["char"], updated["lines"])
        if not candidate:
            break
        paths = updated["lines"]
        if candidate["score"] > best["score"]:
            best = candidate
        if best["score"] >= goal:
            break
    return best


def skeleton_distance(handle, row, target):
    image = fit.render_path(handle, samples(row["paths"], DUEL_SPEED, char=row["char"]))
    pixels = np.frombuffer(base64.b64decode(image["pixels"]), np.uint8).reshape(128, 128)
    return int(np.count_nonzero(thin(pixels / 255) ^ target)), image["bounds"]


def restart_skeleton(handle, row, reference, goal, rounds, polish, seed, attempts=12):
    """Explore independent starts, every third time continuing the closest skeleton."""
    char = row["char"]
    target = thin(np.asarray(reference["pixels"]).reshape(128, 128) / 255)
    fewest, bounds = skeleton_distance(handle, row, target)
    best = closest = row
    for k in range(attempts):
        if best["score"] >= goal or not fewest:
            break
        source = closest if k % 3 == 2 else row
        variant = (seed + ord(char) + 31799 * k) % (2**31)
        paths, = fit.propose(handle, source, variant, rounds, .0001, False, skeleton=True)
        candidate = check(handle, char, paths)
        if not candidate:
            continue
        errors, box = skeleton_distance(handle, candidate, target)
        if box != bounds:
            continue
        if errors <= fewest:
            closest, fewest = candidate, errors
        if candidate["score"] > best["score"]:
            best = candidate
    if not fewest and best["score"] < goal and polish:
        opts = dict(char=char, paths=closest["paths"], bounds=bounds, speed=DUEL_SPEED,
                    cells=True, timed=True, budget=True, pointLimit=500, strokeLimit=MAX_DUEL_STROKES,
                    limit=9, plateau=True, reuseCanvas=True, variant=398101 + ord(char),
                    rounds=0, polish=True)
        trial = handle.evaluate(SCRIPT, opts)
        if trial:
            best = finish_skeleton(handle, best, trial, opts, goal, polish)
    return best


def refine(handle, row, reference, goal=99.90, rounds=8800, polish=4900, seed=826591,
           *, multi_start=False, scale_strokes=False, local_outline=False):
    char = row["char"]
    if row["score"] >= goal:
        return row
    actual = fit.render_path(handle, samples(row["paths"], DUEL_SPEED, char=char))["bounds"]
    bounds = reachable_bounds(actual, reference["bounds"], goal)
    params = dict(char=char, paths=row["paths"], bounds=bounds, speed=DUEL_SPEED, cells=True,
                  timed=True, budget=True, pointLimit=500, strokeLimit=MAX_DUEL_STROKES,
                  limit=9, plateau=True, reuseCanvas=True, variant=seed, rounds=rounds)
    if local_outline:
        # Hold the crop fixed. A closer outline can have a worse full score,
        # so only keep it as a starting point until verified.
        best = row
        paths = row["paths"]
        for step in range(3 if polish else 1):
            opts = dict(params, paths=paths, bounds=actual, polish=True,
                        localOutline=step > 0, rounds=polish if step else rounds,
                        variant=seed + ord(char) + step * 23447)
            trial = handle.evaluate(SCRIPT, opts)
            if not trial:
                break
            best = finish_skeleton(handle, best, trial, opts, goal, polish)
            if best["score"] >= goal or not trial["remaining"]:
                break
            paths = trial["lines"]
        return best
    if scale_strokes:
        best = row
        for index, box in enumerate(closer_bounds(actual, reference["bounds"], goal)):
            variant = (seed + ord(char) + 33051 * index) % 2**31 or 1
            opts = dict(params, scaleStrokes=True, bounds=box, variant=variant)
            trial = handle.evaluate(SCRIPT, opts)
            if not trial:
                # Reuse the same draws so only the feedback term changes.
                trial = handle.evaluate(SCRIPT, dict(opts, correctScale=True))
            if not trial:
                continue
            best = finish_skeleton(handle, best, trial, opts, goal, polish)
            if best["score"] >= goal:
                break
            if trial["remaining"] and polish:
                extra = handle.evaluate(SCRIPT, dict(opts, paths=trial["lines"], polish=True,
                                                     variant=variant + 17111, rounds=polish))
                if extra:
                    best = finish_skeleton(handle, best, extra, opts, goal, polish)
            if best["score"] >= goal:
                break
        return best
    # Leave room for short strokes. Only the final replay can replace the original.
    if row["lines"] > 62 or row["points"] > 435:
        compact = fit.rank_candidates(handle, dict(params, compact=True, deepCompact=True))
        cut = check(handle, char, compact["paths"])
        if cut and cut["score"] > row["score"] - .35:
            params["paths"] = cut["paths"]
    best = row
    trial = handle.evaluate(SCRIPT, params)
    if not trial:
        return best
    candidates = [trial]
    if trial["remaining"] and polish:
        extra = handle.evaluate(SCRIPT, dict(params, paths=trial["lines"], polish=True,
                                             variant=(seed - 400532) % 2**31, rounds=polish))
        if extra and extra["remaining"] < trial["remaining"]:
            candidates.insert(0, extra)
    verified = []
    for proposal in candidates:
        current = check(handle, char, proposal["lines"])
        if current:
            verified.append(current)
            if current["score"] > best["score"]:
                best = current
        print(char, actual, bounds, proposal["start"], proposal["remaining"],
              current and current["score"], flush=True)
        if best["score"] >= goal:
            return best
        if not proposal["remaining"]:
            repaired = handle.evaluate(SCRIPT, dict(params, paths=proposal["lines"],
                                                    repairCrossings=True, rounds=3400,
                                                    variant=(seed - 91680) % 2**31))
            if repaired:
                fixed = check(handle, char, repaired["lines"])
                print(char, "crossings", repaired["start"], repaired["ratio"],
                      fixed and fixed["score"], flush=True)
                if fixed:
                    verified.append(fixed)
                    if fixed["score"] > best["score"]:
                        best = fixed
                if best["score"] >= goal:
                    return best
    # After the pixel search, rebalance direction and mass on the 4x4 grid.
    if multi_start:
        return rebalance(handle, best, verified, goal, seed)
    if verified:
        source = max(verified, key=lambda r: r["score"])
        if source["score"] >= 96.6:
            result = fit.refine_projection(handle, source, (seed - 88330) % 2**30, 7400, goal,
                                           max(0, 1 - (goal+.02)/100), "mixed")
            if result["score"] > best["score"]:
                best = result
    return best


def transfer_centerline(handle, row, bounds, goal, rounds, polish, seed):
    """Fit the current ink's skeleton to a different crop. Score on the Windows model."""
    char = row["char"]
    image = fit.render_path(handle, samples(row["paths"], DUEL_SPEED, char=char))
    pixels = np.frombuffer(base64.b64decode(image["pixels"]), np.uint8).reshape(128, 128)
    target = thin(pixels/255)
    opts = dict(char=char, bounds=bounds, speed=DUEL_SPEED, cells=True,
                timed=True, budget=True, pointLimit=500, strokeLimit=MAX_DUEL_STROKES,
                limit=9, plateau=True, reuseCanvas=True)
    best = row

    def assess(paths):
        nonlocal best
        trial = check(handle, char, paths)
        if trial is None:
            return None
        errors, box = skeleton_distance(handle, trial, target)
        if box != bounds:
            return None
        if trial["score"] > best["score"]:
            best = trial
        return errors, trial

    for attempt in range(5):
        variant = (seed + 71503*attempt) % 2**31
        proposal = handle.evaluate(SCRIPT, dict(opts, paths=row["paths"], variant=variant,
                                                guidePixels=np.flatnonzero(target).tolist(),
                                                rounds=0, scaleStrokes=True, correctScale=True))
        current = assess(proposal["lines"]) if proposal else None
        if current is None:
            continue
        errors, source = current
        for step in range(5):
            if not errors or best["score"] >= goal:
                break
            paths, = fit.propose(handle, source, (variant+1901*step) % 2**31, rounds,
                                 .0001, False, skeleton=True, guide_pixels=pixels)
            candidate = assess(paths)
            if candidate and (candidate[0], -candidate[1]["score"]) <= (errors, -source["score"]):
                errors, source = candidate
        if best["score"] >= goal:
            break
        if not errors and polish:
            # Matching the guide can still leave gaps or insufficient ink overlap.
            # Keep that guide during repair, but score against the real reference.
            repair = dict(opts, polish=True, variant=variant,
                          guidePixels=np.flatnonzero(target).tolist())
            best = finish_skeleton(handle, best, dict(lines=source["paths"], remaining=0),
                                   repair, goal, polish)
        elif errors <= 3 and polish:
            repaired = handle.evaluate(SCRIPT, dict(opts, paths=source["paths"], polish=True,
                                                    repairCrossings=True, keepCenterline=True,
                                                    variant=variant, rounds=polish))
            if repaired:
                assess(repaired["lines"])
        if best["score"] >= goal or (not errors and not polish):
            break
    return best


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, default=WINDOWS_CATALOG)
    parser.add_argument("--library", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--chars", required=True)
    parser.add_argument("--goal", type=float, default=99.90)
    parser.add_argument("--rounds", type=int, default=8800)
    parser.add_argument("--polish", type=int, default=4900)
    parser.add_argument("--seed", type=int, default=826591)
    parser.add_argument("--multi-start", action="store_true",
                        help="中心線の候補を最大2本、各5回の区画別探索で調整する")
    parser.add_argument("--trial-dir", type=Path, action="append",
                        help="保存済みの 文字.trial の lines を再採点し、区画別探索に使う（複数指定可）")
    parser.add_argument("--scale-strokes", action="store_true",
                        help="縦横比が近い最大3サイズで筆画ごとに拡縮を調整する")
    parser.add_argument("--local-outline", action="store_true",
                        help="描画サイズを固定し、中心線のずれの周囲で輪郭を調整する")
    parser.add_argument("--restart-skeleton", action="store_true",
                        help="中心線の不一致画素の周辺を異なる開始条件で最大12回探索する")
    parser.add_argument("--transfer-centerline", metavar=("WIDTH", "HEIGHT"), type=int, nargs=2,
                        help="現在の経路の中心線を指定サイズで再現し、Windows のお手本で再採点する")
    args = parser.parse_args()
    if args.transfer_centerline:
        if (args.restart_skeleton or args.local_outline or args.scale_strokes or args.trial_dir
                or args.multi_start or len(args.chars) != 1):
            parser.error("--transfer-centerline は単独で1字に対して指定してください")
        if not all(1 <= v <= 256 for v in args.transfer_centerline):
            parser.error("描画範囲の幅と高さは1〜256で指定してください")
    if args.restart_skeleton and (args.local_outline or args.scale_strokes or args.trial_dir or args.multi_start):
        parser.error("--restart-skeleton は他の探索モードと併用できません")
    if args.local_outline and (args.scale_strokes or args.trial_dir or args.multi_start):
        parser.error("--local-outline は他の探索モードと併用できません")
    if args.scale_strokes and (args.trial_dir or args.multi_start):
        parser.error("--scale-strokes は --trial-dir や --multi-start と併用できません")
    if args.trial_dir and not all(d.is_dir() for d in args.trial_dir):
        parser.error("候補のディレクトリを確認してください")
    rows = load(args.catalog)
    if not args.chars or set(args.chars)-rows.keys() or not 0 < args.goal <= 99.95:
        parser.error("文字と目標点を確認してください")
    if args.rounds < 1 or args.polish < 0 or not 0 < args.seed < 2**31:
        parser.error("探索回数と乱数シードを確認してください")
    args.root.mkdir(parents=True, exist_ok=True)
    fine = args.restart_skeleton or bool(args.transfer_centerline)
    fit.init(args.library, ROOT / "runs/inv990/custom.json", fine_brush=fine, normal_brush=not fine)
    try:
        for char in dict.fromkeys(args.chars):
            row = rows[char]
            if row["score"] >= args.goal:
                continue
            ref = fit.j.models[char]
            handle = fit.j.bind(fit.j.render, char, ref)
            try:
                if args.transfer_centerline:
                    best = transfer_centerline(handle, row, args.transfer_centerline, args.goal,
                                               args.rounds, args.polish, args.seed)
                elif args.restart_skeleton:
                    best = restart_skeleton(handle, row, ref, args.goal, args.rounds,
                                            args.polish, args.seed)
                elif args.trial_dir:
                    candidates = []
                    for directory in args.trial_dir:
                        path = directory / (char + ".trial")
                        if path.is_file():
                            lines = json.loads(path.read_text(encoding="utf8"))["lines"]
                            candidate = check(handle, char, lines)
                            if candidate:
                                candidates.append(candidate)
                    best = rebalance(handle, row, candidates, args.goal, args.seed)
                else:
                    best = refine(handle, row, ref, args.goal, args.rounds, args.polish,
                                  args.seed, multi_start=args.multi_start, scale_strokes=args.scale_strokes,
                                  local_outline=args.local_outline)
            finally:
                handle.dispose()
            print(char, row["score"], best["score"], flush=True)
            if best["score"] <= row["score"]:
                continue
            path = args.root / (char+".json")
            if path.exists():
                prior = json.loads(path.read_text(encoding="utf8"))
                if prior["input"] != route_id(row):
                    raise ValueError(f"{char} の元の経路が異なります")
                if prior["row"]["score"] >= best["score"]:
                    continue
            tag = f"aspect-{args.seed}-{args.rounds}-{args.polish}"
            if args.transfer_centerline:
                width, height = args.transfer_centerline
                tag = f"transfer-{width}x{height}-" + tag
            if args.restart_skeleton:
                tag = "restart-" + tag
            if args.local_outline:
                tag = "outline-" + tag
            if args.scale_strokes:
                tag = "strokes-" + tag
            if args.trial_dir or args.multi_start:
                tag = f"rebalance-{'saved' if args.trial_dir else 'aspect'}-{args.seed}"
            state = dict(input=route_id(row), before=row["score"], row=best, stages=[tag])
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf8")
            tmp.replace(path)
    finally:
        fit.j.browser.close()
        fit.j.pw.stop()


if __name__ == "__main__":
    main()
