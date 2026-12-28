"""Improve low timed scores, preserving the historical catalog on regressions."""
import argparse
import csv
import json
import math
import shutil
from pathlib import Path

from playwright.sync_api import sync_playwright

from local_score import renderer
from optimize_site import SEARCH
from site_catalog import CATALOG, check_font, load, validate
from site_routes import estimate, measure


def improve(handle, row, rounds=260, restart=False, wide=False, *, initial=None):
    if row["speed"] != 285:
        return row
    params = dict(char=row["char"], paths=initial or row["paths"], timed=True, fine=True,
                  restart=restart, wide=wide, rounds=rounds, goal=.976)
    paths = handle.evaluate(SEARCH, params)
    speed, seconds = estimate(paths)
    if paths == row["paths"] or speed > 285 or seconds > 7.3:
        return row
    trial = dict(char=row["char"], paths=paths, source="timed",
                 **measure(handle, row["char"], paths))
    if trial["score"] <= row["score"]:
        return row
    validate(trial)
    return trial


def recheck(handle, row):
    """Probe small translations after a mouse replay discrepancy."""
    base = improve(handle, row, 240, restart=True)
    best = base
    for delta in (-.01, .01, -.02, .02):
        for axis in (0, 1):
            paths = [[[round(v + (delta if k == axis else 0), 2) for k, v in enumerate(p)]
                      for p in line] for line in base["paths"]]
            trial = dict(base, paths=paths, **measure(handle, row["char"], paths))
            if trial["score"] > best["score"] and trial["speed"] == 285 and trial["seconds"] <= 7.3:
                validate(trial)
                best = trial
    return best


def subdivide(handle, row, spacing=10):
    """Give the search independent control over the middle of long segments."""
    paths = []
    for line in row["paths"]:
        dense = [line[0]]
        for start, end in zip(line, line[1:]):
            steps = math.ceil(math.dist(start, end) / spacing)
            for i in range(1, steps):
                dense.append([round(a + (b-a)*i/steps, 2) for a, b in zip(start, end)])
            dense.append(end)
        paths.append(dense)
    return improve(handle, row, 480, restart=True, initial=paths)


def merge(rows, files, limit=95):
    """Check that shards cover precisely the original low band, once each."""
    remaining = {c for c, row in rows.items() if row["score"] <= limit}
    merged = rows.copy()
    for path in files:
        with path.open(encoding="utf8") as f:
            for line in f:
                trial = json.loads(line)
                validate(trial)
                char = trial["char"]
                if char not in remaining:
                    raise ValueError(f"unexpected or duplicate glyph: {char}")
                remaining.remove(char)
                old = rows[char]
                if trial != old:
                    speed, seconds = estimate(trial["paths"])
                    if (trial["score"] <= old["score"] or trial["speed"] != speed or
                            speed != 285 or seconds > 7.3 or trial["seconds"] != round(seconds, 3)):
                        raise ValueError(f"invalid replacement: {char}")
                    merged[char] = trial
    if remaining:
        raise ValueError("missing glyphs: " + "".join(sorted(remaining)))
    return merged


def verify(handle, rows, merged, output, limit=95):
    """Re-render replacements and compare the two proxies on the original routes."""
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["char", "before", "legacy_proxy", "timed_proxy", "after", "seconds"])
    for row in sorted(rows.values(), key=lambda r: r["score"]):
        if row["score"] > limit:
            break
        char = row["char"]
        best = merged[char]
        actual = measure(handle, char, best["paths"])
        if any(best[k] != v for k, v in actual.items()):
            raise ValueError(f"replay mismatch: {char}")
        params = dict(char=char, paths=row["paths"], inspect=True)
        legacy = handle.evaluate(SEARCH, params)
        timed = handle.evaluate(SEARCH, dict(params, timed=True))
        writer.writerow([char, row["score"], round(legacy, 6), round(timed, 6),
                         best["score"], best["seconds"]])
        output.flush()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("font", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--catalog", type=Path, default=CATALOG)
    parser.add_argument("--shard", type=int, default=0)
    parser.add_argument("--shards", type=int, default=1)
    parser.add_argument("--recheck", default="", help="マウス実測との差が出た字を追加探索")
    parser.add_argument("--merge", nargs="+", type=Path, help="検証して全字カタログを新規作成")
    parser.add_argument("--subdivide", action="store_true", help="上限以下の字と --recheck 指定字で長い線を分割して再探索")
    parser.add_argument("--limit", type=float, default=95, help="対象の上限点（含む）")
    args = parser.parse_args()
    limit = args.limit
    if not 0 <= limit <= 99.95:
        parser.error("invalid score limit")
    if not 0 <= args.shard < args.shards:
        parser.error("invalid shard")
    check_font(args.font)
    rows = load(args.catalog)
    merged = merge(rows, args.merge, limit) if args.merge else None
    low = sorted((r for r in rows.values() if r["score"] <= limit), key=lambda r: r["score"])
    with sync_playwright() as pw, args.output.open("x", encoding="utf8") as out:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        handle = renderer(browser, args.font)
        if merged is not None:
            with args.output.with_suffix(".csv").open("x", encoding="utf8", newline="") as report:
                verify(handle, rows, merged, report, limit)
            for row in merged.values():
                print(json.dumps(row, ensure_ascii=False), file=out)
            browser.close()
            return
        for row in low[args.shard::args.shards]:
            best = improve(handle, row)
            if best["score"] <= limit:
                best = improve(handle, best, 650, restart=True)
            if best["score"] <= limit:
                best = improve(handle, best, 550, wide=True)
            rechecking = row["char"] in args.recheck
            if rechecking:
                best = recheck(handle, best)
            if args.subdivide and (best["score"] <= limit or rechecking):
                best = subdivide(handle, best)
            print(json.dumps(best, ensure_ascii=False), file=out, flush=True)
            print(row["char"], row["score"], best["score"], flush=True)
        browser.close()


if __name__ == "__main__":
    main()
