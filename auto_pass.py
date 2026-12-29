"""One resumable pass on the remaining Windows 99.00–99.29 cohort."""
import argparse
import csv
import hashlib
import json
import multiprocessing
import time
from pathlib import Path

import joint_routes as joint
from auto_strokes import extract
from multi_start import sample_guides
from site_catalog import DUEL_SPEED, MAX_DUEL_STROKES, ROOT, WINDOWS_CATALOG, load, route_id, validate
from site_routes import estimate, measure
from windows_routes import save, uses_custom_model


def cohort(rows):
    with (ROOT/"docs/windows-990-992.csv").open(encoding="utf-8-sig") as f:
        chars = [r["char"] for r in csv.DictReader(f)]
    return sorted((c for c in chars if rows[c]["score"] < 99.5 and not uses_custom_model(rows[c])),
                  key=lambda c: rows[c]["points"])


def check(handle, char, paths):
    if not paths or len(paths) > MAX_DUEL_STROKES or estimate(paths, speed=DUEL_SPEED)[1] > 9:
        return None
    row = dict(char=char, paths=paths, source="auto", **measure(handle, char, paths, speed=DUEL_SPEED))
    try:
        validate(row)
    except ValueError:
        return None
    # Mouse events may be paced at one per frame even above 400 px/s.
    if row["points"] > 500:
        return None
    return row


def refine(handle, row, guides, variant, rounds):
    paths = handle.evaluate(joint.SEARCH, dict(char=row["char"], paths=row["paths"],
        timed=True, cells=True, budget=True, joint=True, plateau=True, fine=True,
        rebuild=True, redraw=True, refine=True, speed=DUEL_SPEED, limit=9,
        goal=.995, variant=variant, rounds=rounds, guides=guides))
    if paths != row["paths"]:
        candidate = check(handle, row["char"], paths)
        if candidate and candidate["score"] > row["score"]:
            return candidate
    return row


def search(row):
    c = row["char"]
    ref = joint.models[c]
    guides = extract(ref)
    box = [round(v*182/max(ref["bounds"])) for v in ref["bounds"]]
    plain = sample_guides(guides, box, 0)
    paths = sample_guides(guides, box, .65)
    handle = joint.bind(joint.render, c, ref)
    try:
        # Start from a clean skeleton. Allocate more inverse fitting to
        # short routes, where a complete reconstruction is most competitive.
        short = len(guides) <= 5
        seed = None
        for stage in range(3 if short else 1):
            options = dict(box=box, tips=stage>0, patch=stage>=2)
            result = handle.evaluate(joint.SEARCH, dict(char=c, paths=paths, timed=True,
                inverse=options, speed=DUEL_SPEED, variant=2+stage*100,
                rounds=650 if short else 100))
            paths = result["paths"]
            candidate = check(handle, c, paths)
            if candidate and (not seed or candidate["score"] > seed["score"]):
                seed = candidate
            if seed and seed["score"] >= 99.5:
                break
        best = row
        if seed and seed["score"] >= 94:
            for i in range(6):
                if seed["score"] >= 99.5:
                    break
                seed = refine(handle, seed, plain, 440+i, 280)
            if seed["score"] > best["score"]:
                best = seed
        if best["score"] < 99.5:
            best = refine(handle, best, plain, 603, 360)
        return dict(input=route_id(row), strokes=len(guides),
                    reconstructed=seed["score"] if seed else None, row=best)
    finally:
        handle.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, default=WINDOWS_CATALOG)
    parser.add_argument("--refs", type=Path, required=True)
    parser.add_argument("--font", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    rows = load(args.catalog)
    order = cohort(rows)
    args.out.mkdir(parents=True, exist_ok=True)
    joint.font_file(args.font)
    refs, _ = joint.read_refs(args.refs)
    if not set(order) <= refs.keys():
        parser.error("Windowsのお手本が不足しています")
    stamp = args.out / "inputs.json"
    settings = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                for p in [args.catalog, args.refs, Path(__file__), ROOT/"search_site.js", ROOT/"auto_strokes.py"]}
    if stamp.exists() and json.loads(stamp.read_text()) != settings:
        parser.error("入力が異なります。別の出力先を指定してください")
    stamp.write_text(json.dumps(settings))
    todo = []
    for c in order:
        path = args.out / (c+".json")
        if not path.exists():
            todo.append(rows[c])
        else:
            data = json.loads(path.read_text())
            if data["input"] != route_id(rows[c]) or data["row"]["char"] != c:
                raise ValueError(c)
            validate(data["row"])
            rows[c] = data["row"]
    start = time.monotonic()
    with multiprocessing.Pool(args.workers, initializer=joint.init, initargs=(args.font,args.refs)) as pool:
        for i, data in enumerate(pool.imap_unordered(search, todo), 1):
            row = data["row"]
            c = row["char"]
            path = args.out / (c+".json")
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data))
            tmp.replace(path)
            print(i, len(todo), c, rows[c]["score"], row["score"], data["reconstructed"],
                  round(time.monotonic()-start,1), flush=True)
            rows[c] = row
    save(rows, args.out / "routes.jsonl")


if __name__ == "__main__":
    main()
