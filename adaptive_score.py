"""Adjust the target per character for one series, without editing the catalog."""
from collections import deque
from functools import lru_cache
import json
import math

from optimize_ki import samples
from site_catalog import CHARS, DUEL_SPEED, MAX_DUEL_STROKES, ROOT, route_length, validate


INITIAL_TARGET = 75


class AdaptiveScore:
    def __init__(self):
        self.target = INITIAL_TARGET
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


def handwriting(char, lines, style):
    """One pass per pen stroke, drawn at a steady speed without rotating the glyph."""
    if not lines or len(lines) > MAX_DUEL_STROKES or not -1000 <= style <= 1000:
        return None
    strength = abs(style)/1000
    wide = style > 0
    paths = []
    for i, line in enumerate(lines):
        # Keep the endpoints of a stroke on their original axis. Long, straight
        # strokes can bow a little in the middle, as in a single wrist movement.
        start, end = line[0], line[-1]
        dx, dy = end[0]-start[0], end[1]-start[1]
        span = math.hypot(dx, dy)
        scale = 1 - strength * (.16 if i % 3 == 0 else .08)
        mx, my = (start[0]+end[0])/2, (start[1]+end[1])/2
        if len(line) == 2 and span > 14:
            line = [start, [mx, my], end]
        arc = (.14 if len(lines) == 1 else .063) * strength
        if i % 2:
            arc = -arc
        stroke = []
        for j, (x, y) in enumerate(line):
            u = j/(len(line)-1)
            curve = 4*u*(1-u)*arc
            stroke.append([mx+(x-mx)*scale-dy*curve, my+(y-my)*scale+dx*curve])
        paths.append(stroke)
    # Write wider or narrower characters, with verticals and horizontals
    # still vertical and horizontal. Keep the center and overall size fixed.
    cx, cy, w, h = box(paths)
    ratio = 1 - .39*strength
    sx, sy = (1, ratio) if wide else (ratio, 1)
    factor = min(math.hypot(*box(lines)[2:])/math.hypot(w*sx, h*sy),
                 84/max(w*sx, h*sy))
    paths = [[[round(50+(x-cx)*factor*sx, 3), round(50+(y-cy)*factor*sy, 3)]
              for x, y in line] for line in paths]
    distance = route_length(paths)
    speed = max(320, math.ceil(distance/(8.8-.05*len(paths))))
    seconds = distance/speed+.05*len(paths)
    strokes = samples(paths, speed, char=char)["strokes"]
    points = sum(map(len, strokes))
    if speed > DUEL_SPEED or points > 500 or any(len(s) < 2 for s in strokes):
        return None
    result = dict(char=char, paths=paths, speed=speed, lines=len(paths), points=points,
                  seconds=round(seconds, 3), score=0, source="handwriting", style=style)
    validate(result)
    return result


HAND_CATALOG = ROOT / "profiles/shape-scores.json"


def load_handwriting(path=HAND_CATALOG):
    """Load only the single-pass table. A legacy slant table must not be replayed."""
    table = json.loads(path.read_text(encoding="utf8"))
    if not isinstance(table, dict) or set(table) != set(CHARS):
        raise ValueError("手書き用得点表の対象文字が一致しません")
    for char in CHARS:
        try:
            lines, choices = table[char]
            valid = (isinstance(lines, list) and 0 < len(lines) <= MAX_DUEL_STROKES
                     and all(len(line) >= 2 and all(0 < x < 100 and 0 < y < 100 for x, y in line)
                             for line in lines)
                     and all(any(p != line[0] for p in line[1:]) for line in lines)
                     and choices and all(isinstance(k, int) and -1000 <= k <= 1000
                                         and 0 <= score <= 99.95 for k, score in choices))
        except (TypeError, ValueError):
            valid = False
        if not valid:
            raise ValueError(f"{char} の手書き用経路・得点表が不完全です")
    return {c: dict(char=c, handwriting=table[c]) for c in CHARS}


@lru_cache(maxsize=1)
def shape_scores():
    return {c: row["handwriting"] for c, row in load_handwriting().items()}


def shape_for_target(row, target):
    """Use a calibrated handwriting route even at the maximum target."""
    char = row["char"]
    lines, choices = row.get("handwriting") or shape_scores()[char]
    style, prediction = min(choices, key=lambda pair: (abs(pair[1]-target), abs(pair[0])))
    result = handwriting(char, lines, style)
    if result is None:
        raise ValueError(f"{char} の手書き経路が描画制限を超えています")
    result["score"] = prediction
    return result
