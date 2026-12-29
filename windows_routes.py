"""Windows Chromium のお手本で再採点し、低得点の経路だけを再探索する。"""
import argparse
import base64
import hashlib
import json
import platform
import shutil
import zipfile
from pathlib import Path

from playwright.sync_api import sync_playwright

from diagnose_asai import font_file
from local_score import renderer
from refine_low import target97, target98
from site_catalog import CHARS, HASH, ROOT, WINDOWS_CATALOG, load, validate
from site_routes import measure


def pack(ref):
    return dict(ref, pixels=base64.b64encode(bytes(ref["pixels"])).decode())


def bind(handle, char, ref):
    """Pin the same reference in the JS search and Python acceptance test."""
    return handle.evaluate_handle("""(render, {char, ref}) => {
        ref.pixels = Array.from(atob(ref.pixels), c => c.charCodeAt(0));
        return data => {
            if (data.char !== char) throw Error('reference mismatch');
            const out = render(data);
            if (out.ref) out.ref = {...ref};
            if (data.mode === "timed") {
                out.duel_rules = 5;
                out.char = char;
            }
            return out;
        };
    }""", dict(char=char, ref=pack(ref)))


def read_refs(path):
    with zipfile.ZipFile(path) as archive:
        if "summary.json" in archive.namelist():
            env = json.loads(archive.read("summary.json"))["environment"]
            refs = {"浅": json.loads(archive.read("old-fixed.json"))["images"]["ref"]}
        else:
            env = json.loads(archive.read("environment.json"))
            refs = json.loads(archive.read("refs.json"))
            for ref in refs.values():
                ref["pixels"] = list(base64.b64decode(ref["pixels"], validate=True))
    if env["os"] != "Windows" or env["font"] != HASH:
        raise ValueError("Windows・配布フォントの組み合わせが必要です")
    for char, ref in refs.items():
        if (len(char) != 1 or char not in CHARS or len(ref["pixels"]) != 128**2
                or not any(bytes(ref["pixels"])) or len(ref["bounds"]) != 2
                or not all(0 < x <= 256 for x in ref["bounds"])):
            raise ValueError(f"お手本が不正です {char}")
    return refs, env


def export_refs(handle, version, path):
    if platform.system() != "Windows":
        raise ValueError("お手本の生成は Windows で実行してください")
    env = dict(os="Windows", chromium=version, font=HASH)
    refs = {}
    for i, char in enumerate(CHARS, 1):
        refs[char] = handle.evaluate("""(render, char) => {
            const ref = render({char, strokes:[[{x:.5,y:.5,width:.029}]]}).ref;
            ref.pixels = btoa(String.fromCharCode(...ref.pixels));
            return ref;
        }""", char)
        if i % 100 == 0:
            print("お手本", i, "/", len(CHARS), flush=True)
    tmp = path.with_suffix(".partial")
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("environment.json", json.dumps(env))
        archive.writestr("refs.json", json.dumps(refs))
    tmp.replace(path)


def uses_custom_model(row):
    # A new route still needs the same site-specific reference, absent from font ZIPs.
    return row["char"] == "氏"


def evaluate(handle, row, ref, optimize=False, *, target=97):
    if uses_custom_model(row):
        return row
    char = row["char"]
    pinned = bind(handle, char, ref)
    try:
        before = dict(row, **measure(pinned, char, row["paths"], limit=9 if row["speed"] == 285 else 7.3))
        validate(before)
        if not optimize or before["score"] >= target:
            return before
        if char == "浅":
            seed = json.loads((ROOT / "profiles/windows-asai.json").read_text(encoding="utf8"))
            seed.update(measure(pinned, char, seed["paths"]))
            validate(seed)
            if seed["score"] > before["score"]:
                before = seed
        if target == 98:
            best = target98(pinned, before)
        else:
            best = before if before["score"] >= 97 else target97(pinned, before)
        actual = measure(pinned, char, best["paths"], limit=9 if best["speed"] == 285 else 7.3)
        if any(best[k] != v for k, v in actual.items()):
            raise ValueError(f"再現できない経路 {char}")
        return best
    finally:
        pinned.dispose()


def save(rows, path):
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf8") as f:
        for row in rows.values():
            print(json.dumps(row, ensure_ascii=False, separators=(",", ":")), file=f)
    load(tmp)
    tmp.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refs", type=Path, help="Windowsで生成済みのZIP")
    parser.add_argument("--font", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT / "runs/windows")
    parser.add_argument("--target98", action="store_true",
                        help="Windows対戦用の経路を再採点し、98点未満を段階的に探索")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--export-only", action="store_true")
    mode.add_argument("--score-only", action="store_true")
    mode.add_argument("--asai-only", action="store_true", help="浅の診断ZIPで1字だけ検証")
    mode.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    target = 98 if args.target98 else 97
    folder = args.out
    folder.mkdir(parents=True, exist_ok=True)
    path = args.refs or folder / "refs.zip"
    catalog = folder / "site.jsonl"
    progress = folder / "progress.jsonl"
    if not (args.resume or args.export_only or args.asai_only) and (catalog.exists() or progress.exists()):
        parser.error("既存結果があります。--resume または別の --out を指定してください")
    if args.resume and not path.exists():
        parser.error("再開には同じお手本ZIPが必要です")
    if not args.refs and not args.resume and platform.system() != "Windows":
        parser.error("Windowsで生成した --refs を指定してください")
    font = font_file(args.font)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"),
                                    headless=platform.system() != "Windows")
        handle = renderer(browser, font)
        if not args.refs and not args.resume and not path.exists():
            export_refs(handle, browser.version, path)
        refs, env = read_refs(path)
        print("Windows Chromium", env["chromium"], len(refs), "字", path, flush=True)
        if args.export_only:
            return
        rows = load(WINDOWS_CATALOG) if args.target98 else load()
        if args.asai_only:
            before = evaluate(handle, rows["浅"], refs["浅"])
            best = evaluate(handle, before, refs["浅"], optimize=True, target=target)
            print("浅", before["score"], "->", best["score"])
            (folder / "asai.json").write_text(json.dumps(best, ensure_ascii=False), encoding="utf8")
            return
        if set(refs) != set(rows):
            raise SystemExit("全字のお手本が必要です")
        stamp = folder / "reference.sha256"
        digest = hashlib.sha256(b"duel-5\0" + path.read_bytes()).hexdigest()
        if args.resume and catalog.exists():
            if stamp.read_text(encoding="ascii") != digest:
                parser.error("再開時のお手本ZIPまたは採点ルールが前回と異なります")
            rows = load(catalog)
        else:
            for i, (char, row) in enumerate(rows.items(), 1):
                rows[char] = evaluate(handle, row, refs[char])
                if i % 50 == 0:
                    print("再採点", i, "/", len(rows), flush=True)
            stamp.write_text(digest, encoding="ascii")
            save(rows, folder / "before.jsonl")
            save(rows, catalog)
        low = sorted((r for r in rows.values() if r["score"] < target), key=lambda r: r["score"])
        print(f"{target}点未満", len(low), "字", catalog, flush=True)
        if args.score_only:
            return
        done = set()
        if args.resume and progress.exists():
            history = map(json.loads, progress.read_text(encoding="utf8").splitlines())
            done = {entry["char"] for entry in history if entry.get("target", 97) >= target}
        with progress.open("a", encoding="utf8") as f:
            for row in low:
                char = row["char"]
                if char in done:
                    continue
                best = evaluate(handle, row, refs[char], optimize=True, target=target)
                if best["score"] > row["score"]:
                    rows[char] = best
                    save(rows, catalog)
                print(json.dumps(dict(char=char, target=target, before=row["score"], after=best["score"]),
                                 ensure_ascii=False), file=f, flush=True)
                print(char, row["score"], "->", best["score"], flush=True)
        print(f"完了 {target}点未満", sum(r["score"] < target for r in rows.values()), "字", catalog)


if __name__ == "__main__":
    main()
