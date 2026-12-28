"""Fit one folded stroke to the normalized Windows centerline of 一."""
import argparse
import json
import shutil
from pathlib import Path

import numpy as np
from playwright.sync_api import sync_playwright

from benchmark_ki import practice_page, run
from diagnose_asai import font_file
from local_score import renderer
from optimize_site import SEARCH
from site_catalog import WINDOWS_CATALOG, load, route_id, validate
from site_routes import measure
from skeleton import thin
from windows_routes import bind, read_refs


def inverse_seed(ref, gap=.95):
    mask = np.asarray(ref["pixels"]).reshape(128, 128) / 255
    y, x = np.where(thin(mask))
    if not x.size or not np.array_equal(np.sort(x), np.arange(x.min(), x.max()+1)):
        raise ValueError("一の中心線が1列1点になっていません")
    height = dict(zip(x, y))
    # Sample more densely at the caps and extend the stroke past the skeleton.
    # The small left hook is fitted during refinement.
    columns = [14, 16, 20, 25, 31, 36, 41, 49, 55, 61, 68, 73, 78, 85, 90, 95, 100, 106, 110, 113]
    scale = .675  # 104 normalized pixels span 70.2 percent of the paper.
    def point(col, side):
        center = height[min(x.max(), max(x.min()+1, col))]
        return [round(50+(col-63.5)*scale, 2), round(50+(center-63.5)*scale+side*gap, 2)]

    return [[point(col, side) for side in (-1, 1) for col in columns[::-side]]]


def fit(handle, ref, rounds=1200, seed=44):
    result = handle.evaluate(SEARCH, dict(char="一", paths=inverse_seed(ref), timed=True,
                                          inverse=True, variant=seed, rounds=rounds))
    paths = result["paths"]
    report = {}
    row = dict(char="一", paths=paths, source="inverse", **measure(handle, "一", paths, report=report))
    validate(row)
    return row, result["attempts"], report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refs", type=Path, required=True)
    parser.add_argument("--font", type=Path)
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--output", type=Path, help="候補1字を新規JSONに保存")
    args = parser.parse_args()
    if args.repeat < 0:
        parser.error("--repeat must be nonnegative")
    ref = read_refs(args.refs)[0]["一"]
    font = font_file(args.font)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        handle = bind(renderer(browser, font), "一", ref)
        row, attempts, report = fit(handle, ref)
        current = load(WINDOWS_CATALOG)["一"]
        print("探索回数", attempts, "予測", row["score"], "経路", route_id(row),
              "保存済み経路と一致", route_id(row) == route_id(current))
        print("分布", report["layout"], "位置・向き", report["agreement"])
        if args.repeat:
            page = practice_page(browser)
            for _ in range(args.repeat):
                print(run(page, handle, row["paths"], row["speed"], char="一", mode="timed"))
        if args.output:
            with args.output.open("x", encoding="utf8") as out:
                print(json.dumps(row, ensure_ascii=False), file=out)
        browser.close()


if __name__ == "__main__":
    main()
