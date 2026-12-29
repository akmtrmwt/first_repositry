"""Resume offline Windows route optimization, keeping the best validated inputs."""
import argparse
import hashlib
import json
import multiprocessing
from pathlib import Path
import shutil
import time

from playwright.sync_api import sync_playwright

from diagnose_asai import font_file
from inverse_strokes import accept
from local_score import renderer
from optimize_site import SEARCH
from site_catalog import WINDOWS_CATALOG, load, route_id, validate
from windows_routes import bind, read_refs, save, uses_custom_model


def optimize(handle, row, variant, rounds, goal=99.5, refine=False, redraw=False, rebuild=False, limit=7.3):
    if row["score"] >= goal or uses_custom_model(row):
        return row
    redraw = redraw or rebuild
    paths = handle.evaluate(SEARCH, dict(char=row["char"], paths=row["paths"],
        fine=True, cells=True, timed=True, budget=True, joint=True, plateau=True,
        rounds=rounds, variant=variant, goal=goal/100, refine=refine or redraw, redraw=redraw, rebuild=rebuild, limit=limit))
    # An endpoint move can collapse a short stroke. Keep the original
    # instead of aborting a batch or accepting an unplayable candidate.
    try:
        validate(dict(row, paths=paths, lines=len(paths)))
    except ValueError:
        return row
    return accept(handle, row, paths, "joint", limit=limit)


def init(font, refs):
    global browser, render, models, pw
    pw = sync_playwright().start()
    browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
    render = renderer(browser, font)
    models = read_refs(refs)[0]


def work(task):
    row, variant, rounds, goal, refine, redraw, rebuild = task
    char = row["char"]
    handle = bind(render, char, models[char])
    try:
        best = optimize(handle, row, variant, rounds, goal, refine, redraw, rebuild)
        return best
    finally:
        handle.dispose()


def select_band(rows, low, high, limit, chars=None):
    """Choose the initial cohort once, even if scores later cross the upper bound."""
    allowed = set(rows) if chars is None else set(chars)
    if not allowed or not allowed.issubset(rows):
        raise ValueError("対象文字の指定が空か、お手本にない文字が含まれます")
    eligible = (c for c, row in rows.items() if c in allowed
                and low <= row["score"] < high and not uses_custom_model(row))
    return sorted(eligible, key=lambda c: -rows[c]["score"])[:limit]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refs", type=Path, required=True)
    parser.add_argument("--font", type=Path)
    parser.add_argument("--catalog", type=Path, default=WINDOWS_CATALOG)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--goal", type=float, default=99.5)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--rounds", type=int, default=340)
    parser.add_argument("--passes", type=int, default=2)
    parser.add_argument("--limit", type=int, default=1068)
    parser.add_argument("--start", type=int, default=200)
    parser.add_argument("--refine", action="store_true", help="再描画した候補に残りの修正を再適用する")
    parser.add_argument("--band", type=float, nargs=2, metavar=("LOW", "HIGH"),
                        help="初期得点がLOW以上HIGH未満の文字を対象にする")
    parser.add_argument("--chars", help="指定した文字の中から対象を選ぶ")
    parser.add_argument("--redraw", action="store_true",
                        help="参照線の向きから部分的に引き直し、同じ線の離れた区間を同時に調整する")
    parser.add_argument("--rebuild", action="store_true",
                        help="筆画全体を等間隔に再分割し、お手本の中心線に合わせる候補も試す")
    args = parser.parse_args()
    low, high = args.band or (0, args.goal)
    if not 0 <= low < high <= args.goal:
        parser.error("範囲は 0 <= LOW < HIGH <= 目標点 で指定してください")
    if not 0 < args.goal <= 99.95 or min(args.workers,args.rounds,args.passes,args.limit) < 1 or args.start < 7:
        parser.error("invalid budget, goal or variant")
    rows = load(args.catalog)
    try:
        order = select_band(rows, low, high, args.limit, args.chars)
    except ValueError as error:
        parser.error(str(error))
    read_refs(args.refs)
    font = font_file(args.font)
    args.out.mkdir(parents=True, exist_ok=True)
    settings = dict(refine=args.refine, goal=args.goal, rounds=args.rounds, start=args.start, limit=args.limit,
                    catalog=hashlib.sha256(args.catalog.read_bytes()).hexdigest(),
                    refs=hashlib.sha256(args.refs.read_bytes()).hexdigest(),
                    search=hashlib.sha256(SEARCH.encode()).hexdigest())
    if args.rebuild:
        settings["rebuild"] = True
    if args.redraw:
        settings["redraw"] = True
    if args.chars is not None:
        settings["chars"] = sorted(set(args.chars))
    if args.band:
        settings["band"] = args.band
    stamp = args.out / "settings.json"
    if stamp.exists() and json.loads(stamp.read_text()) != settings:
        parser.error("inputs changed, specify a new --out directory")
    output = args.out / "routes.jsonl"
    if output.resolve() == args.catalog.resolve():
        parser.error("choose a separate output directory")
    stamp.write_text(json.dumps(settings))
    start = time.monotonic()
    with multiprocessing.Pool(args.workers, initializer=init, initargs=(font,args.refs)) as pool:
        for variant in range(args.start, args.start+args.passes):
            folder = args.out / str(variant)
            folder.mkdir(exist_ok=True)
            todo = []
            for c in order:
                if rows[c]["score"] >= args.goal:
                    continue
                path = folder / (c+".json")
                if not path.exists():
                    todo.append((rows[c],variant,args.rounds,args.goal,args.refine,args.redraw,args.rebuild))
                    continue
                data = json.loads(path.read_text(encoding="utf8"))
                if data["input"] != route_id(rows[c]) or data["row"]["char"] != c:
                    raise ValueError(f"stale result for {c}")
                validate(data["row"])
                rows[c] = data["row"]
            for i, best in enumerate(pool.imap_unordered(work, todo),1):
                c = best["char"]
                path = folder / (c+".json")
                tmp = path.with_suffix(".tmp")
                tmp.write_text(json.dumps(dict(input=route_id(rows[c]),row=best)))
                tmp.replace(path)
                rows[c] = best
                if i%25==0 or i==len(todo):
                    hits = sum(r["score"]>=args.goal for r in rows.values())
                    print(variant,i,len(todo),hits,round(time.monotonic()-start,1),flush=True)
                    if i < len(todo):
                        save(rows,output)
            save(rows,output)


if __name__ == "__main__":
    main()
