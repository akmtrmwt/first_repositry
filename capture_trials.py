"""Record only the mouse strokes entering the offline solo scorer and visible metrics."""
import argparse
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

from draw import SITE, sync_playwright
from experiment import trial

BUNDLE = "https://mana11.app/bimoji/assets/index-BylnO94f.js"
CASES = {
    "fitted": (225, 7, 1, 0, "fitted"),
    "base": (200, 8, 1, 0),
    "small": (230, 8, .8, 0),
    "sweep": (240, 9, 1, 4),
    "balanced": (210, 7, 1, 0, "balanced"),
    "large": (260, 8, 1.16, 0, "aligned"),
}


HOLDOUT = {
    "shift": ((240, 8, 1, 0, "fitted"), 6, -4),
    "compact": ((180, 5, .65, 0), -3, 2),
    "taper": ((220, 7, 1, 0, "brush"), 0, 0),
}


def observe(page, session):
    # A non-pausing logpoint on the versioned scorer entry. No change to inputs or outputs.
    scripts = {}
    session.on("Debugger.scriptParsed", lambda s: scripts.update({s["url"]: s["scriptId"]}))
    session.send("Debugger.enable")
    if BUNDLE not in scripts:
        raise RuntimeError("配信版が変わりました。採点関数の入口を再確認してください")
    script = scripts[BUNDLE]
    source = session.send("Debugger.getScriptSource", {"scriptId": script})["scriptSource"]
    signature = 'async function Cg(c,d,o,r="full",f=!1){'
    prefix = source[:source.index(signature) + len(signature)]
    location = dict(scriptId=script, lineNumber=prefix.count("\n"),
                    columnNumber=len(prefix.split("\n")[-1].encode("utf-16-le")) // 2)
    records = []

    def collect(message):
        if message.type == "debug" and message.text.startswith("trial-input "):
            records.append(json.loads(message.text[12:]))

    page.on("console", collect)
    session.send("Debugger.setBreakpoint", {
        "location": location,
        "condition": """(console.debug("trial-input "+JSON.stringify({
            char:c.char,strokes:d,mode:r,legacy:f})),false)""",
    })
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--holdout", action="store_true")
    cases = HOLDOUT if parser.parse_args().holdout else {
        name: (options, 0, 0) for name, options in CASES.items()
    }
    folder = Path("runs") / datetime.now(timezone.utc).strftime("match-%Y%m%dT%H%M%S%f")
    folder.mkdir(parents=True)
    print(folder, flush=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        ctx = browser.new_context(service_workers="block", viewport={"width": 950, "height": 1000})
        page = ctx.new_page()
        page.goto(SITE, wait_until="domcontentloaded")
        page.locator("canvas:visible").wait_for(timeout=15000)
        page.evaluate("document.fonts.ready")
        ctx.set_offline(True)
        ctx.route("**/*", lambda route: route.abort())
        records = observe(page, ctx.new_cdp_session(page))
        for i, (name, (settings, dx, dy)) in enumerate(cases.items()):
            if i:
                page.get_by_role("button", name="もう一度書く").first.click()
            row = trial(page, folder, name, settings, dx, dy)
            row.update(dx=dx, dy=dy)
            if len(records) != 1:
                raise RuntimeError(f"入力記録の件数が異なります: {len(records)}")
            record = records.pop()
            if record["legacy"] or record["mode"] != "full" or record["char"] != "木":
                raise RuntimeError("対象外の採点方式です")
            data = dict(bundle=BUNDLE, browser=browser.version, received=record, expected=row)
            (folder / f"{name}.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf8")
            print(row, flush=True)
        browser.close()


if __name__ == "__main__":
    main()
