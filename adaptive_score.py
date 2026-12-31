"""Adjust the target per character for one series, without editing the catalog."""
from collections import deque
from functools import lru_cache
import json
import math

from optimize_ki import samples
from site_catalog import CHARS, ROOT, route_length, validate


class AdaptiveScore:
    def __init__(self):
        self.target = 60
        self.recent = deque(maxlen=3)

    def record(self, verdict):
        if "中止" in verdict:
            return
        result = next((s for s in ("勝ち", "負け", "引き分け") if s in verdict), None)
        if result is None:
            return
        self.recent.append(result)
        if len(self.recent) == 3:
            if self.recent.count("負け") >= 2:
                self.target = min(99.95, self.target + 5)
            elif self.recent.count("勝ち") == 3:
                self.target = max(0, self.target - 2)


def box(paths):
    xs, ys = zip(*(p for line in paths for p in line))
    return (max(xs)+min(xs))/2, (max(ys)+min(ys))/2, max(xs)-min(xs), max(ys)-min(ys)


def deform(row, amount):
    # Bend strokes around the longer axis and vary their slant across the sheet.
    lines = row["paths"]
    cx, cy, w, h = box(lines)
    radius = max(w, h)/2

    def bend(x, y):
        u, v = (x-cx)/radius, (y-cy)/radius
        return (x+amount*radius*(v*.72+.42*u*v+.36*v*v),
                y+amount*radius*(-u*.79+.47*u*u-.26*u*v))

    bent = [[bend(x, y) for x, y in line] for line in lines]
    bx, by, bw, bh = box(bent)
    scale = min(math.hypot(w, h)/math.hypot(bw, bh),
                (min(cx, 100-cx)-3)*2/bw if bw else 1,
                (min(cy, 100-cy)-3)*2/bh if bh else 1)
    paths = [[[round(cx+(x-bx)*scale, 5), round(cy+(y-by)*scale, 5)]
              for x, y in line] for line in bent]
    # Some optimized dots barely meet the input filter before deformation.
    # Keep those strokes drawable even when the local curve compresses them.
    for line in paths:
        origin = line[0]
        tip = max(line[1:], key=lambda p: math.dist(origin, p))
        length = math.dist(origin, tip)
        if length < .25:
            if not length:
                return None
            tip[:] = [a+(b-a)*.251/length for a, b in zip(origin, tip)]
    seconds = route_length(paths)/row["speed"]+.05*len(paths)
    if seconds > 9:
        return None
    strokes = samples(paths, row["speed"], char=row["char"])["strokes"]
    points = sum(map(len, strokes))
    if points > 500:
        # Remove redundant controls on nearly straight spans before retrying.
        for _ in range(10):
            options = sorted((math.dist(a, b)+math.dist(b, c)-math.dist(a, c), i, k)
                             for i, line in enumerate(paths)
                             for k, (a, b, c) in enumerate(zip(line, line[1:], line[2:]), 1))
            drop = set()
            for _, i, k in options:
                if (i, k-1) not in drop and (i, k+1) not in drop:
                    drop.add((i, k))
                if len(drop) >= points-498:
                    break
            paths = [[p for k, p in enumerate(line) if (i, k) not in drop]
                     for i, line in enumerate(paths)]
            strokes = samples(paths, row["speed"], char=row["char"])["strokes"]
            points = sum(map(len, strokes))
            if points <= 500:
                break
        else:
            return None
        seconds = route_length(paths)/row["speed"]+.05*len(paths)
    if any(len(stroke) < 2 for stroke in strokes):
        return None
    result = dict(row, paths=paths, seconds=round(seconds, 3), points=points)
    try:
        validate(result)
    except ValueError:
        return None
    return result


@lru_cache(maxsize=1)
def shape_scores():
    table = json.loads((ROOT/"profiles/shape-scores.json").read_text(encoding="utf8"))
    if any(c not in table or not table[c][1] for c in CHARS):
        raise ValueError("字形調整用の得点表が不完全です")
    return table


def shape_for_target(row, target):
    """Reuse measured bend strengths, including after a catalog refresh."""
    if target >= row["score"]:
        return row
    source_id, choices = shape_scores()[row["char"]]
    for strength, prediction in sorted(choices, key=lambda pair: abs(pair[1]-target)):
        if abs(prediction-target) >= abs(row["score"]-target):
            break
        candidate = deform(row, strength/1000)
        if candidate:
            candidate.update(score=prediction, bend=strength/1000, calibration_id=source_id)
            return candidate
    return row
