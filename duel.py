"""全国対戦用の専用ブラウザと戦績管理"""
import argparse
import re
import shutil
import signal
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import TimeoutError as PlaywrightTimeout, sync_playwright

from audit_duel import match_summary
from draw import SITE, draw
from duel_history import data_dir, history, new_match, save
from site_catalog import duel_catalog, load, route_id

DUEL = SITE + "#duel"
FIND = "対戦相手を探す"
RULE_CHANGE = "対戦ルールが変わりました"


class RulesChanged(Exception):
    """Entry was rejected before a game started."""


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
            ratings = page.locator(".brush-final-score + strong").all_text_contents()
            report["rating"] = " ".join(ratings)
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
            if "score" in row:
                entry["predicted"] = row["score"]
                entry["route_id"] = route_id(row)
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
        elif not state and not seen and page.get_by_text(RULE_CHANGE).first.is_visible():
            if not page.locator(".brush-clock").is_visible():
                raise RulesChanged
        elif not state and page.get_by_role("button", name=FIND, exact=True).is_visible():
            text = page.locator("body").inner_text()
            if re.search("接続できません|見つかりません|通信エラー|接続が切れ", text):
                report["error"] = text[:540]
                return False
        page.wait_for_timeout(150)
    report["error"] = page.locator("body").inner_text()[:540]
    return False


def open_profile(pw, root, show):
    profile = root/"chromium"
    profile.mkdir(mode=0o700, parents=True, exist_ok=True)
    return pw.chromium.launch_persistent_context(
        user_data_dir=str(profile.resolve()), executable_path=shutil.which("chromium"),
        handle_sigint=False, headless=not show, viewport={"width": 900, "height": 960}, locale="ja-JP")


def version(page):
    return page.locator('script[src*="/bimoji/assets/index-"]').evaluate_all(
        "els => els.map(e => new URL(e.src).pathname.split('/').pop()).join(',')")


def rating_box(page):
    return page.get_by_role("checkbox", name="月間レート戦に参加", exact=True)


def lobby(page, rated=None):
    page.goto("about:blank")
    # Revalidate the application shell without deleting the player's browser data.
    def revalidate(route):
        route.fallback(headers={**route.request.headers, "cache-control": "no-cache"})

    page.route(SITE, revalidate)
    try:
        page.goto(SITE, wait_until="domcontentloaded", timeout=30000)
    finally:
        page.unroute(SITE, revalidate)
    page.get_by_text("全国対戦", exact=True).first.click()
    page.wait_for_url(DUEL)
    page.get_by_text("月間レート戦に参加", exact=True).first.wait_for()
    page.get_by_text("自分のレートを確認中…").first.wait_for(state="hidden", timeout=15000)
    page.get_by_role("button", name=FIND, exact=True).wait_for()
    box = rating_box(page)
    if rated is not None:
        box.set_checked(rated)
    mode = "月間レート戦" if box.is_checked() else "練習対戦"
    rules = re.search(r"1字\s*\d+秒", page.locator("body").inner_text())
    print("全国対戦", mode, rules[0] if rules else "時間不明",
          "配信版", version(page) or "不明", flush=True)


def enter_match(page, rows, report, rated, stopping):
    for attempt in range(2):
        if page.url != DUEL or report["rounds"]:
            raise SystemExit("対戦の状態を確認できないため再申込を停止しました")
        if rating_box(page).is_checked() != rated:
            raise SystemExit("画面の対戦モードが指定と異なるため申し込みません")
        build = version(page)
        report.setdefault("builds", []).append(build)
        try:
            if page.get_by_text(RULE_CHANGE).first.is_visible():
                raise RulesChanged
            if stopping():
                return None
            page.get_by_role("button", name=FIND, exact=True).click()
            page.wait_for_timeout(500)
            return play(page, rows, report)
        except RulesChanged:
            if attempt or report["rounds"] or page.locator(".brush-clock").is_visible():
                report["error"] = "対戦ルールの更新通知が続くため停止しました。時間を置いて再実行してください。"
                raise SystemExit(report["error"]) from None
            print("対戦ルール変更の通知を検出。配信版を再確認します。", flush=True)
            report["rule_refresh"] = True
            lobby(page, rated)
            refreshed = version(page)
            if not build or not refreshed or build == refreshed:
                report["error"] = "新しい配信版を確認できません。再申込せず停止します。"
                raise SystemExit(report["error"])
            print("配信版が更新されたため1回だけ再試行します。", flush=True)


def set_name(page, name):
    field = page.get_by_label("月間ランキング名", exact=True)
    field.wait_for()
    if field.input_value() == name:
        return
    field.fill(name)
    if field.input_value() != name:
        raise ValueError("ランキング名が一致しません")
    page.get_by_role("button", name="月間ランキング名を保存", exact=True).click()
    page.get_by_text("名前を保存しました。", exact=True).wait_for(timeout=15000)


def session(page, rows, root, *, series=False, show=False, name=None, rated=True,
            matches=None, stopping=lambda: False):
    page.set_default_timeout(8000)
    lobby(page, rated)
    if show:
        page.bring_to_front()
    if show and not series:
        input("全国対戦画面を確認し、端末で Enter を押すと1試合開始します。中止は Ctrl+C ")
    completed = 0
    while not stopping():
        if page.url != DUEL:
            raise SystemExit("全国対戦画面から移動したため停止しました")
        folder = new_match(root)
        report = dict(start=datetime.now().astimezone().isoformat(), rated=rated, rounds=[])
        try:
            result = enter_match(page, rows, report, rated, stopping)
            if result is None:
                report["error"] = "申込前に停止"
                return
            if not result:
                raise SystemExit("試合結果を確認できませんでした。再申込は行いません")
            print(report["result"], report["total"], report["rating"])
            save(folder, report)
            if report.get("scores"):
                print(match_summary(report), flush=True)
            page.locator(".brush-verdict").scroll_into_view_if_needed()
            page.screenshot(path=folder/"result.png")
            if series and "中止" in report["result"]:
                raise SystemExit("試合が中止されたため連戦を停止しました")
            if name:
                set_name(page, name)
                report["name_saved"] = True
                name = None
        finally:
            save(folder, report)
            history(root)
        if show:
            page.locator(".brush-verdict").scroll_into_view_if_needed()
        if not series:
            if show:
                input("試合終了。Enter で閉じます ")
            return
        completed += 1
        if completed == matches or stopping():
            return
        print(f"{completed}試合完了。5秒後に次のレート戦へ進みます。終了は Ctrl+C", flush=True)
        for _ in range(20):
            page.wait_for_timeout(250)
            if stopping() or page.url != DUEL:
                return
        lobby(page, rated)


def run_series(page, rows, root, name, matches):
    stop = False

    def request_stop(signum, frame):
        nonlocal stop
        stop = True

    print("自動連戦を開始します。Ctrl+C で次の申込を停止します。", flush=True)
    previous = signal.signal(signal.SIGINT, request_stop)
    try:
        session(page, rows, root, series=True, show=True, name=name,
                matches=matches, stopping=lambda: stop)
    finally:
        signal.signal(signal.SIGINT, previous)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--rated-once", action="store_true", help="月間レート戦に1回参加")
    modes.add_argument("--series", action="store_true", help="ブラウザを表示し月間レート戦に自動で連続参加")
    modes.add_argument("--practice-once", action="store_true", help="レートに影響しない練習対戦を1回")
    modes.add_argument("--check", action="store_true", help="全国対戦画面の更新と確認のみ。申込なし")
    modes.add_argument("--stats", action="store_true", help="戦績を表示しCSVを再出力")
    parser.add_argument("--matches", type=int, help="--series の試合数上限（省略時は無制限）")
    parser.add_argument("--name", help="試合終了後に保存する月間ランキング名")
    parser.add_argument("--show", action="store_true")
    parser.add_argument("--catalog", type=Path, help="再採点済みの全字カタログ")
    args = parser.parse_args()
    if args.matches is not None and (not args.series or args.matches < 1):
        parser.error("--matches は --series と一緒に1以上の整数で指定してください")
    root = data_dir()
    print("対戦データ", root)
    if args.stats:
        history(root)
        return
    if args.name and args.practice_once:
        parser.error("練習対戦は月間ランキング名を変更しません")
    if args.name and len(args.name.encode("utf-16-le")) > 20:
        parser.error("ランキング名は10文字以内")
    if args.rated_once or args.series:
        print("TOP100入賞歴は匿名でも無期限公開・取消不可。試合中の退出は負けになります。")
    show = args.show or args.series
    catalog = args.catalog or duel_catalog()
    rows = load(catalog)
    print("対戦用の描画経路", catalog)
    with sync_playwright() as pw:
        context = open_profile(pw, root, show)
        try:
            page = context.pages[0] if context.pages else context.new_page()
            if args.check:
                lobby(page)
                if page.get_by_text(RULE_CHANGE).first.is_visible():
                    raise SystemExit("対戦ルール変更の通知が表示されています")
                print("対戦申込は行っていません")
                return
            if args.series:
                return run_series(page, rows, root, args.name, args.matches)
            session(page, rows, root, show=show, name=args.name,
                    rated=not args.practice_once)
        finally:
            context.close()


if __name__ == "__main__":
    main()
