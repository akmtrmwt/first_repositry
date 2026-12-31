"""Adjust the target per character for one series, without editing the catalog."""
from collections import deque
from math import ceil, floor, hypot, sqrt

from local_score import placement
from optimize_ki import samples
from site_catalog import TIMED_WIDTH, validate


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


def axis_bounds(strokes, axis):
    # Estimate the 256px ink bounds from raster.js quadratic extrema.
    extrema = []
    for stroke in strokes:
        coords = [p[axis]*256 for p in stroke]
        start = coords[0]
        extrema.extend((start, coords[-1]))
        for control, following in zip(coords[1:], coords[2:]):
            end = (control+following)/2
            if (control-start)*(control-end) > 0:
                extrema.append(start+(control-start)**2/(2*control-start-end))
            start = end
    radius = 128*TIMED_WIDTH
    return floor(min(extrema)-radius+.08), ceil(max(extrema)+radius-.08)


def shifted(row, target):
    if target >= row["score"]:
        return row
    strokes = samples(row["paths"], row["speed"], char=row["char"])["strokes"]
    bounds = [axis_bounds(strokes, a) for a in "xy"]
    cx, cy = [(lo+hi)/2-128 for lo, hi in bounds]
    # Keep brush and pointer inside the sheet, including rounded CSS positions.
    limits = []
    for (lo, hi), coords in zip(bounds, zip(*(p for line in row["paths"] for p in line))):
        limits.append((max(2-lo, ceil(2-min(coords)*2.56)),
                       min(254-hi, floor(254-max(coords)*2.56))))
    cents = round(row["score"]*100)

    def predict(x, y):
        # Original score includes the size penalty. Translation preserves it.
        return placement(cents, ((cx+x)/256, (cy+y)/256), 1, side=179, rules=6)/100

    # Monotone radial loss. For each integer x inspect the two nearest y's
    # on either side of the circle, clamped to the available margins.
    low, high = 0, 256
    for _ in range(14):
        mid = (low+high)/2
        if placement(cents, (mid/256, 0), 1, side=179, rules=6)/100 > target:
            low = mid
        else:
            high = mid
    (left, right), (top, bottom) = limits
    best = (abs(row["score"]-target), 0, 0, 0)
    for x in range(left, right+1):
        dy = sqrt(max(0, high**2-(cx+x)**2))
        for value in (-cy-dy, -cy+dy):
            for y in {floor(value), ceil(value)}:
                y = max(top, min(y, bottom))
                best = min(best, (abs(predict(x, y)-target), hypot(x, y), x, y))
    _, _, x, y = best
    if not (x or y):
        return row
    paths = [[[a+x*100/256, b+y*100/256] for a, b in line] for line in row["paths"]]
    result = dict(row, paths=paths, score=predict(x, y))
    validate(result)
    return result
