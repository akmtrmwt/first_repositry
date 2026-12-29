"""Pinned font and lookup of precomputed paths for local timed practice."""
import hashlib
import json
import math
import sys
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CHARS = (ROOT/"profiles/site-chars.txt").read_text(encoding="utf8").strip()
HASH = "b1ff3f970ca9b82329a39329781c90baf7a57268c73331b3ba3fb564b6f9dce0"
CATALOG = ROOT/"profiles/site.jsonl"
WINDOWS_CATALOG = ROOT/"profiles/site-windows.jsonl"
TIMED_WIDTH = .029
DUEL_SPEED = 570
MAX_DUEL_STROKES = 80
MAX_ROUTE_SPEED = 1000  # px/s on a 344px sheet


def check_font(font):
    if hashlib.sha256(font.read_bytes()).hexdigest() != HASH:
        raise ValueError("対象の配布フォント model-B2ELnnlW.woff2 と一致しません")


def route_id(row):
    """Identify the timed drawing inputs across catalog updates."""
    data = [HASH, TIMED_WIDTH, 7, 344, row["speed"], row["paths"]]
    return hashlib.sha256(json.dumps(data, separators=(",", ":")).encode()).hexdigest()[:20]


def validate(row):
    paths = row["paths"]
    if len(row["char"]) != 1 or row["char"] not in CHARS:
        raise ValueError("配布フォントにない文字です")
    if not paths or row["lines"] != len(paths) or not 0 < row["seconds"] < 10:
        raise ValueError("経路数または所要時間が不正です")
    if not 0 < row["speed"] <= MAX_ROUTE_SPEED or not 0 <= row["score"] <= 99.95:
        raise ValueError("描画速度または点数が不正です")
    for line in paths:
        if len(line) < 2 or not all(0 < x < 100 and 0 < y < 100 for x, y in line):
            raise ValueError("描画範囲または点数が不正です")
        if max(math.dist(line[0], p) for p in line) < .25:
            raise ValueError("短すぎる経路です")


def load(path=CATALOG):
    rows = {}
    with path.open(encoding="utf8") as f:
        for line in f:
            row = json.loads(line)
            validate(row)
            if row["char"] in rows:
                raise ValueError("文字が重複しています")
            rows[row["char"]] = row
    if set(rows) != set(CHARS):
        raise ValueError("配布フォントの一部の文字が欠けています")
    return rows


def duel_catalog():
    """Use the platform-specific predictions for play and current-route audits."""
    return WINDOWS_CATALOG if sys.platform == "win32" else CATALOG


def route_length(paths):
    """Travel in CSS pixels on a 344px sheet."""
    return sum(math.dist(a, b)*3.44 for line in paths for a, b in zip(line, line[1:]))


def load_duel(path=None):
    """Use the common duel speed without changing historical practice files."""
    rows = load(path or duel_catalog())
    for row in rows.values():
        if row["lines"] > MAX_DUEL_STROKES:
            raise ValueError(f'{row["char"]} の画数が対戦上限 {MAX_DUEL_STROKES} を超えています')
        if row["speed"] == DUEL_SPEED:
            continue
        length = route_length(row["paths"])
        row.update(speed=DUEL_SPEED, seconds=round(length/DUEL_SPEED + .05*row["lines"], 3))
        validate(row)
    return rows


def lookup(char):
    if len(char) != 1 or char not in CHARS:
        raise ValueError("配布フォントにない文字です")
    return _catalog()[char]


@lru_cache(maxsize=1)
def _catalog():
    return load(duel_catalog())
