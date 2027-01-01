"""Calibrate single-pass KanjiVG strokes against Windows rule 6, offline."""
import argparse
import json
import multiprocessing
import random
from pathlib import Path
from zipfile import ZipFile

import calibrate_shape as fit
from adaptive_score import CHROME_HAND_CATALOG, handwriting, load_handwriting, reshape, shape_for_target
from site_catalog import CHARS


PRIORITY = (75, 73, 80, 78, 71, 69, 77, 85, 83, 67, 63, 88, 90, 60, 58, 65)


def interpolate(scores, target):
    """Search both aspect ratios separately. Crossings cause jumps in score."""
    options = []
    for sign in (1, -1):
        branch = sorted((abs(k), v) for k, v in scores.items() if k*sign >= 0)
        for (a, x), (b, y) in zip(branch, branch[1:]):
            if b-a < 2:
                continue
            gap = min(abs(x-target), abs(y-target))
            within = (x-target)*(y-target) <= 0
            if within and x != y:
                k = round(a+(b-a)*max(.18, min(.82, (target-x)/(y-x))))
            else:
                k = (a+b)//2
            options.append((not within, gap-.01*(b-a), sign*k))
    return min(options)[-1] if options else None


def measure_choices(char, lines):
    scores = {}
    for style in (0, 420, -420, 950, -950):
        row = handwriting(char, lines, style)
        if row:
            scores[style] = fit.measure(row)
    for target in PRIORITY:
        for _ in range(4 if target in (75, 73, 80) else 2):
            if min(abs(v-target) for v in scores.values()) <= 1.58:
                break
            style = interpolate(scores, target)
            if style is None:
                break
            row = handwriting(char, lines, style)
            if not row:
                break
            scores[style] = fit.measure(row)
    choices = [[k, v] for k, v in scores.items()]
    return choices


def shortfall(choices):
    def gap(t):
        return max(0, min(abs(item[1]-t) for item in choices)-1.9)

    return sum(gap(t) for t in (75, 73, 80))*100 + sum(gap(t) for t in (78, 71, 83, 85, 88, 90))


def calibrate(item):
    char, lines, model = item
    choices = measure_choices(char, lines)
    return complete(char, lines, model, choices)


def complete(char, lines, model, choices):
    from kanji_hand import refine
    maximum = max(i[1] for i in choices)
    if maximum < 83 or shortfall(choices) > 100:
        other = refine(lines, model)
        if other != lines:
            row = handwriting(char, other, 0)
            if row and fit.measure(row) > maximum:
                alt = measure_choices(char, other)
                if shortfall(alt) < shortfall(choices):
                    lines, choices = other, alt
    close_gaps(char, lines, choices)
    retry_outliers(char, lines, choices)
    vary_lengths(char, lines, choices)
    lines, choices = adjust_endpoints(char, lines, choices)
    fill_band(char, lines, choices)
    fill_band(char, lines, choices, extended=True)
    return char, [lines, choices]


def close_gaps(char, lines, choices):
    rng = random.Random(ord(char))
    seen = {(k, f[0] if f else 0) for k, _, *f in choices}
    for target in dict.fromkeys((75, 73, 80, 78, 71, 69, 77, 85, 83, *range(58, 86))):
        for n in range(24 if target in (75, 73, 80) else 4):
            best = min(choices, key=lambda item: abs(item[1]-target))
            if abs(best[1]-target) <= 1.95:
                break
            style = best[0]
            form = best[2] if len(best) == 3 else 0
            if n % 4 == 0:
                scores = {k: v for k, v, *f in choices if not any(f)}
                if target < min(scores.values()) and (-950 not in scores or 950 not in scores):
                    style = -950 if -950 not in scores else 950
                else:
                    style = interpolate(scores, target)
                if style is None:
                    continue
                form = 0
            elif n % 4 == 1:
                style += rng.choice((-1, 1))*rng.randint(1, 40)
            elif n % 4 == 2:
                form = rng.choice((6, 7, 8, 9, 17, 18, 26, 27))
            else:
                form = rng.randint(1, 63)
                style = rng.randint(-500, 500) if target < 84 else rng.randint(-100, 100)
            if (style, form) in seen:
                continue
            seen.add((style, form))
            row = handwriting(char, reshape(lines, form), style)
            if row:
                choices.append([style, fit.measure(row), form])


def retry_outliers(char, lines, choices):
    rng = random.Random(ord(char)+900)
    for target in (75, 73, 80, 78, 71, 69, 77, 83, 85, 67, 65, 63, 60):
        if min(abs(v[1]-target) for v in choices) <= 2:
            continue
        for i in range(100 if target in (75, 73, 80) else 12):
            best = min(choices, key=lambda v: abs(v[1]-target))
            if abs(best[1]-target) <= 1.95:
                break
            style = best[0]
            form = best[2] if len(best) > 2 else 0
            if i % 3 == 0:
                style += rng.randint(-86, 86)
            else:
                form = rng.randint(1, 63)
                if i % 3 == 1 and target >= 78:
                    style = rng.randint(-160, 160)
                elif i % 3 == 1 and target <= 66:
                    style = rng.choice([-1, 1])*rng.randint(525, 1000)
            row = handwriting(char, reshape(lines, form), style)
            if row:
                choices.append([style, fit.measure(row), form])


def vary_lengths(char, lines, choices):
    rng = random.Random(ord(char)+1900)
    for target in (75, 73, 80, 78, 71, 69, 77, 83, 85):
        if min(abs(v[1]-target) for v in choices) <= 2:
            continue
        for i in range(175 if target in (75, 73, 80) else 15):
            best = min(choices, key=lambda v: abs(v[1]-target))
            if abs(best[1]-target) <= 1.95:
                break
            form = rng.randrange(64, 4096)
            style = rng.randint(-85, 85) if target >= 78 else best[0]
            if i % 3 == 2:
                style = best[0]+rng.randint(-50, 50)
                if len(best) == 3:
                    form = best[2]
            row = handwriting(char, reshape(lines, form), style)
            if row:
                choices.append([style, fit.measure(row), form])


def fill_band(char, lines, choices, *, extended=False):
    rng = random.Random(ord(char)+(2100 if extended else 800))
    width = 950 if extended else 500
    for target in range(60, 81 if extended else 86):
        best = min(choices, key=lambda v: abs(v[1]-target))
        if abs(best[1]-target) <= 2:
            continue
        attempts = 175 if extended else (45 if target <= 80 else 6)
        for j in range(attempts):
            style = best[0]+rng.randint(-100, 100)
            form = best[2] if len(best) == 3 else 0
            if j % 3 == 0:
                form = rng.randint(1, 63)
            elif j % 3 == 1:
                style = rng.choice([-1, 1])*rng.randint(400, 990) if target <= 70 else rng.randint(-width, width)
                form = rng.randint(64, 4095)
            row = handwriting(char, reshape(lines, form), style)
            if row:
                value = fit.measure(row)
                choices.append([style, value, form])
                if abs(value-target) <= 1.96:
                    break


def write_table(data):
    rows = [json.dumps(c, ensure_ascii=False)+":"+json.dumps(data[c], separators=(",", ":"))
            for c in CHARS]
    tmp = CHROME_HAND_CATALOG.with_suffix(".tmp")
    tmp.write_text("{\n"+",\n".join(rows)+"\n}\n", encoding="utf8")
    load_handwriting(tmp)
    tmp.replace(CHROME_HAND_CATALOG)


def replay(item):
    results = []
    row, targets = item
    for target in targets:
        route = shape_for_target(row, target)
        actual = fit.measure(route)
        if abs(route["score"]-actual) > .01:
            raise ValueError((row["char"], target, route["score"], actual))
        results.append((target, actual-target))
    return results


def templates(path):
    from kanji_hand import align, guide
    with ZipFile(path) as archive:
        for char, row in load_handwriting().items():
            model = row["handwriting"][0]
            strokes = guide(archive, char)
            lines = model if char in "一二三十" else align(strokes, model)
            if char == "紅":
                # The 糸 radical has two bent strokes split by the skeletonizer.
                # Rejoin them in KanjiVG order on this pinned Windows model.
                lines = [model[0]+[model[4][-1]], model[1]+model[7],
                         *(model[i] for i in (5, 6, 9, 8, 2, 3, 10))]
            if len(lines) != len(strokes):
                raise ValueError(char)
            yield char, lines, model


def adjust_endpoints(char, lines, choices):
    """Repair a hard shortfall without changing stroke order or pen lifts."""
    from copy import deepcopy

    if all(min(abs(v[1]-t) for v in choices) <= 2 for t in (73, 75, 80)):
        return lines, choices
    best = max(choices, key=lambda v: v[1])
    template = reshape(lines, best[2] if len(best) == 3 else 0)
    score = best[1]
    rng = random.Random(ord(char)+99)
    for _ in range(110):
        if score >= 85:
            break
        trial = deepcopy(template)
        stroke = rng.choice(trial)
        point = rng.choice((stroke[0], stroke[-1]))
        for axis in (0, 1):
            point[axis] = round(point[axis]+rng.uniform(-2.5, 2.5), 3)
        if not all(0 < v < 100 for v in point):
            continue
        try:
            row = handwriting(char, trial, best[0])
        except ValueError:
            continue
        if row and (value := fit.measure(row)) > score:
            template, score = trial, value
    alt = measure_choices(char, template)
    alt.append([best[0], score])
    close_gaps(char, template, alt)
    if shortfall(alt) < shortfall(choices):
        return template, alt
    return lines, choices


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=int, default=3)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--archive", type=Path, help="KanjiVG source zip")
    mode.add_argument("--verify", type=float, nargs="+", help="Replay selected targets")
    args = parser.parse_args()
    with multiprocessing.Pool(args.jobs, initializer=fit.init) as pool:
        if args.archive:
            write_table(dict(pool.imap_unordered(calibrate, templates(args.archive))))
        else:
            rows = load_handwriting(CHROME_HAND_CATALOG)
            errors = {t: [] for t in args.verify}
            for result in pool.imap_unordered(replay, ((r, args.verify) for r in rows.values())):
                for target, delta in result:
                    errors[target].append(abs(delta))
            for target, values in errors.items():
                print(target, sum(e <= 2 for e in values), len(values), max(values))
