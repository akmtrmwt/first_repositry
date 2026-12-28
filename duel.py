"""Play one five-character match through the visible national duel UI."""
import argparse
import json
import re
import shutil
import time
from pathlib import Path

from playwright.sync_api import TimeoutError as PlaywrightTimeout, sync_playwright

from draw import SITE, draw
from site_catalog import load

DUEL = SITE + "#duel"
FIND = "対戦相手を探す"


def current(page):
    return page.evaluate(r"""() => {
        const tile = document.querySelector('.brush-tiles > b[aria-current="true"]');
        const sheet = document.querySelector('.brush-sheet[data-closed="false"] canvas');
        const clock = document.querySelector('.brush-clock [role=timer]');
        const match = clock?.textContent.match(/残り\s*(\d+)\s*秒/);
        if (!tile || !sheet || !match) return null;
        return {index: [...tile.parentElement.children].indexOf(tile)+1,
                char: tile.firstChild.textContent.trim(), left: Number(match[1])};
    }""")


def play(page, rows, report, timeout=180):
    """Do not enqueue, retry, or replay a submitted round here."""
    seen = set()
    end = time.monotonic()+timeout
    while time.monotonic() < end:
        if page.locator(".brush-verdict").is_visible():
            report["result"] = page.locator(".brush-verdict h2").inner_text()
            report["total"] = page.locator(".brush-final-score").inner_text()
            report["scores"] = page.locator(".brush-gallery button").evaluate_all(
                "els=>els.map(e=>e.getAttribute('aria-label'))")
            return True
        state = current(page)
        if state and state["index"] not in seen:
            seen.add(state["index"])
            char = state["char"]
            row = rows.get(char)
            entry = dict(state)
            report["rounds"].append(entry)
            if not row or row["seconds"]+1 > state["left"]:
                entry["status"] = "unsupported" if not row else "late"
                continue
            paper = page.locator('.brush-sheet[data-closed="false"] canvas')
            side = paper.bounding_box()["width"]
            paths = [[(x/100, y/100) for x, y in line] for line in row["paths"]]
            start = time.monotonic()
            draw(page, paper, paths, 7*side/344, row["speed"]*side/344)
            entry["seconds"] = round(time.monotonic()-start, 3)
            now = current(page)
            confirm = page.get_by_role("button", name=f"「{char}」を確定", exact=True)
            if now and now["index"] == state["index"] and confirm.is_enabled(timeout=800):
                try:
                    confirm.click(timeout=1000)
                    entry["status"] = "clicked"
                except PlaywrightTimeout:
                    entry["status"] = "auto"
            else:
                entry["status"] = "auto"
            print(entry, flush=True)
        elif not state and page.get_by_role("button", name=FIND, exact=True).is_visible():
            text = page.locator("body").inner_text()
            if re.search("接続できません|見つかりません|通信エラー|接続が切れ", text):
                report["error"] = text[:540]
                return False
        page.wait_for_timeout(150)
    report["error"] = page.locator("body").inner_text()[:540]
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rated-once", action="store_true", required=True,
                        help="月間レート戦に1回参加。TOP100入賞歴は匿名でも無期限公開・取消不可")
    parser.add_argument("--name", help="初戦終了後に保存する月間ランキング名")
    parser.add_argument("--show", action="store_true")
    args = parser.parse_args()
    if args.name and len(args.name.encode("utf-16-le")) > 20:
        parser.error("ランキング名は10文字以内")
    rows = load()
    folder = Path("runs")/time.strftime("duel-%Y%m%d-%H%M%S")
    folder.mkdir(parents=True)
    report = {"rounds": []}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"), headless=not args.show)
        page = browser.new_page(viewport={"width": 900, "height": 960}, locale="ja-JP")
        page.set_default_timeout(8000)
        page.on("websocket", lambda ws: ws.on("socketerror", lambda err: print("socket", err, flush=True)))
        try:
            page.goto(SITE, wait_until="domcontentloaded", timeout=30000)
            page.get_by_text("全国対戦", exact=True).first.click()
            page.wait_for_url(DUEL)
            page.get_by_text("月間レート戦に参加", exact=True).first.wait_for()
            page.get_by_text("自分のレートを確認中…").first.wait_for(state="hidden", timeout=15000)
            if args.show:
                page.bring_to_front()
                input("ブラウザで全国対戦の画面を確認し、この端末で Enter を押すと1試合開始します。中止は Ctrl+C ")
                if page.url != DUEL:
                    raise SystemExit("全国対戦画面から移動したため停止しました")
            print("全国対戦を1回申し込みます", flush=True)
            page.get_by_role("button", name=FIND, exact=True).click()
            page.wait_for_timeout(500)
            print(page.locator("body").inner_text()[:250], flush=True)
            if not play(page, rows, report):
                raise SystemExit("試合結果を確認できませんでした")
            page.locator(".brush-verdict").scroll_into_view_if_needed()
            page.screenshot(path=folder/"result.png")
            if args.name:
                field = page.get_by_label("月間ランキング名", exact=True)
                field.fill(args.name)
                if field.input_value() != args.name:
                    raise ValueError("ランキング名が一致しません")
                page.get_by_role("button", name="月間ランキング名を保存", exact=True).click()
                page.get_by_text("名前を保存しました。", exact=True).wait_for(timeout=15000)
                report["name_saved"] = True
        finally:
            print(report, flush=True)
            (folder/"result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
            if not page.is_closed():
                page.screenshot(path=folder/"last.png")
                if args.show and "result" in report:
                    page.locator(".brush-verdict").scroll_into_view_if_needed()
                    input("試合終了。端末で Enter を押すと閉じます ")
            browser.close()


if __name__ == "__main__":
    main()
