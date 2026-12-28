"""Offline cross-platform replay of the historical 浅 drawing."""
import argparse
import gzip
import hashlib
import json
import os
import platform
import shutil
import tempfile
import subprocess
import zipfile
from datetime import datetime
from importlib.metadata import version
from pathlib import Path

import numpy as np
from playwright.sync_api import sync_playwright

from benchmark_ki import practice_page, run
from local_score import mouse_widths, renderer, score
from optimize_ki import samples
from site_catalog import HASH, ROOT, TIMED_WIDTH, check_font, duel_catalog, load, route_id, validate
from skeleton import component_count, thin

FIXTURE = ROOT / "fixtures/asai-linux.json.gz"
HISTORICAL_ID = "6ce5d550f488ff6f0690"
URL = "https://mana11.app/bimoji/assets/model-B2ELnnlW.woff2"
FIELDS = ("ref", "path", "ink")


def font_file(path):
    if path is None:
        path = ROOT / "runs/model.woff2"
        if not path.exists():
            print("配布フォントを取得します", URL, flush=True)
            raw = subprocess.check_output(["curl", "-fsSL", "--max-time", "30", URL])
            if hashlib.sha256(raw).hexdigest() != HASH:
                raise ValueError("配布フォントの版が違います。取得したファイルは保存しません")
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as f:
                f.write(raw)
    check_font(path)
    return path


def planned(row):
    return samples(row["paths"], speed=row["speed"], char="浅")["strokes"]


def render(handle, strokes):
    data = dict(char="浅", mode="timed", strokes=[mouse_widths(s, TIMED_WIDTH) for s in strokes])
    return handle.evaluate("(paint, data) => paint(data)", data)


def metrics(images):
    report = {}
    result = score(images, report=report, details=True)
    for key in FIELDS:
        image = images[key]
        pixels = bytes(image["pixels"])
        mask = np.frombuffer(pixels, dtype=np.uint8).reshape(128, 128)/255
        info = dict(sha256=hashlib.sha256(pixels).hexdigest(),
                    bounds=image["bounds"], origin=image["origin"])
        if key != "ink":
            info.update(skeleton=int(thin(mask).sum()), groups2=component_count(mask, 2),
                        groups3=component_count(mask, 3))
        report[key] = info
    return dict(**result, report=report)


def compare_images(cloud, local):
    """Swap a single rendering component at a time, retaining its bounds."""
    tests = {}
    for key in (*FIELDS, "wobble"):
        tests[key] = score({**cloud, key: local[key]})["score"]
    return tests


def retime(reference, captured):
    if list(map(len, reference)) != list(map(len, captured)):
        return None
    return [[dict(point, t=ideal["t"]) for point, ideal in zip(line, ref)]
            for line, ref in zip(captured, reference)]


def baseline():
    with gzip.open(FIXTURE, "rt", encoding="utf8") as f:
        fixture = json.load(f)
    row = fixture["row"]
    validate(row)
    if row["char"] != "浅" or route_id(row) != HISTORICAL_ID or fixture["font"] != HASH:
        raise ValueError("当時の描画条件と一致しません")
    return fixture


def experiment(browser, font, output, repeats):
    fixture = baseline()
    old, cloud = fixture["row"], fixture["images"]
    current = load(duel_catalog())["浅"]
    handle = renderer(browser, font)
    page = practice_page(browser)
    info = dict(os=platform.system(), release=platform.release(), python=platform.python_version(),
                chromium=browser.version, packages={k: version(k) for k in ("playwright", "numpy", "scipy")},
                dpr=page.evaluate("devicePixelRatio"), canvas=page.locator("canvas").bounding_box(),
                font=HASH, cloud_chromium=fixture["chromium"])
    summary = dict(environment=info, historical_id=HISTORICAL_ID, current_id=route_id(current),
                   cloud_score=old["score"], cloud_masks=metrics(cloud), runs=[])
    print(f"浅  旧経路 {HISTORICAL_ID}  クラウド予測 {old['score']:.2f}")
    print(f"同じクラウド画像をこのPCで採点  {summary['cloud_masks']['score']:.2f}")
    with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        def store(name, obj):
            archive.writestr(name + ".json", json.dumps(obj, ensure_ascii=False))

        store("routes", dict(old=old, current=current))
        for name, row, count in [("old", old, repeats), ("current", current, 1)]:
            standard = fixture["strokes"] if name == "old" else planned(row)
            images = render(handle, standard)
            fixed = metrics(images)
            summary[name] = fixed
            store(name + "-fixed", dict(strokes=standard, images=images))
            if name == "old":
                swaps = compare_images(cloud, images)
                summary["single_swaps"] = swaps
                print(f"旧経路の固定入力をこのPCで描画  {fixed['score']:.2f}")
                print("クラウド画像から1項目だけ置換  " +
                      "  ".join(f"{k}={v:.2f}" for k, v in swaps.items()))
                print("画素が異なる層  " + ("、".join(
                    k for k in FIELDS if cloud[k]["pixels"] != images[k]["pixels"]) or "なし"))
            else:
                print(f"現行経路 {route_id(row)}  予測 {row['score']:.2f}  固定入力 {fixed['score']:.2f}")
            for i in range(1, count+1):
                result = run(page, handle, row["paths"], row["speed"], char="浅", mode="timed")
                captured = page.evaluate("window.lines")
                actual = render(handle, captured)
                measured = metrics(actual)
                if result["score"] != measured["score"]:
                    raise ValueError("同じ入力の再描画結果が一致しません")
                aligned = retime(standard, captured)
                controlled = metrics(render(handle, aligned)) if aligned else None
                record = dict(route=name, trial=i, points=result["points"], seconds=result["seconds"],
                              measured=measured, retimed=controlled, counts=list(map(len, captured)))
                summary["runs"].append(record)
                store(f"{name}-{i}", dict(strokes=captured, images=actual))
                timing = f"{controlled['score']:.2f}" if controlled else "入力点数が異なるため省略"
                print(f"  {i}回目  マウス {measured['score']:.2f}  時刻だけ固定 {timing}  "
                      f"{result['points']}点入力  {result['seconds']:.3f}秒  "
                      f"分断減点 {measured['report']['split_loss']:.2f}", flush=True)
        store("summary", summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--font", type=Path, default=os.getenv("BIMOJI_FONT"))
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--repeat", type=int, default=3)
    args = parser.parse_args()
    if args.repeat < 1:
        parser.error("--repeat must be positive")
    font = font_file(args.font)
    folder = ROOT / "runs"
    folder.mkdir(exist_ok=True)
    output = folder / datetime.now().strftime("asai-%Y%m%d-%H%M%S-%f.zip")
    with sync_playwright() as pw, tempfile.TemporaryDirectory(dir=folder) as temp:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"), headless=args.headless)
        try:
            experiment(browser, font, Path(temp)/output.name, args.repeat)
        finally:
            browser.close()
        (Path(temp)/output.name).rename(output)
    print("診断結果", output)


if __name__ == "__main__":
    main()
