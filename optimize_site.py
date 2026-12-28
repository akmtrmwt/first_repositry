"""Improve the saved site routes offline, keeping only verified gains."""
import argparse
import json
import shutil
from functools import partial
from pathlib import Path

from playwright.sync_api import sync_playwright

from local_score import renderer
from site_catalog import CATALOG, check_font, load, validate
from site_routes import measure, reference, trace

SEARCH = Path(__file__).with_name("search_site.js").read_text(encoding="utf8")


def search(handle, row, initial, rounds, *, fine=False, restart=False):
    char = row["char"]
    params = dict(char=char, paths=initial, rounds=rounds, fine=fine, restart=restart)
    paths = handle.evaluate(SEARCH, params)
    if paths == row["paths"]:
        return row
    trial = dict(char=char, source="fine" if fine else "search", paths=paths, **measure(handle, char, paths))
    if trial["score"] <= row["score"] or trial["seconds"] > min(7.3, row["seconds"]+.5):
        return row
    try:
        validate(trial)
    except ValueError:
        return row
    return trial


def optimize(handle, row, rounds=40):
    if row["score"] > 95:
        return row
    best = search(handle, row, row["paths"], rounds)
    if best is row or best["score"] < 90:
        mask = reference(handle, row["char"])
        for threshold, tolerance in ((.3, .9), (.6, 1.3), (.45, 1.65), (.75, 1.05)):
            candidate = search(handle, row, trace(mask >= threshold, tolerance), rounds)
            if candidate["score"] > best["score"]:
                best = candidate
            if best["score"] >= 90 and best is not row:
                break
        if best is row:
            best = search(handle, row, trace(mask >= .8, 1.5), rounds*5//2)
    return best


def refine_97(handle, row, rounds=40, *, band=96):
    """Refine one score band, using the original prediction for selection."""
    if not band <= row["score"] < band+1:
        return row
    best = search(handle, row, row["paths"], rounds, fine=True)
    best = retry_97(handle, row, best, rounds)
    if band == 95 and 96.8 <= best["score"] < 97:
        # Revisit the original sequence of moves on the newly improved path.
        trial = search(handle, row, best["paths"], rounds, fine=True)
        if trial["score"] > best["score"]:
            return trial
    return best


def retry_97(handle, row, best, rounds):
    if best["score"] >= 97:
        return best
    # Compare duration with the original so two passes share one time budget.
    trial = search(handle, row, best["paths"], rounds, fine=True, restart=True)
    return trial if trial["score"] > best["score"] else best


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("font", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--catalog", type=Path, default=CATALOG)
    parser.add_argument("--fine-97", action="store_true", help="97点以上に向けて微調整")
    parser.add_argument("--band", type=int, choices=(95, 96), help="--fine-97 の対象点数帯（既定は96点台）")
    parser.add_argument("--rounds", type=int, default=40)
    parser.add_argument("--shard", type=int, default=0)
    parser.add_argument("--shards", type=int, default=1)
    args = parser.parse_args()
    if not 0 <= args.shard < args.shards or args.rounds < 1:
        parser.error("invalid shard or rounds")
    if args.band is not None and not args.fine_97:
        parser.error("--band は --fine-97 と併用してください")
    check_font(args.font)
    rows = load(args.catalog)
    improve = partial(refine_97, band=args.band or 96) if args.fine_97 else optimize
    with sync_playwright() as pw, args.output.open("x", encoding="utf8") as out:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        handle = renderer(browser, args.font)
        for row in list(rows.values())[args.shard::args.shards]:
            best = improve(handle, row, args.rounds)
            print(json.dumps(best, ensure_ascii=False), file=out, flush=True)
        browser.close()


if __name__ == "__main__":
    main()
