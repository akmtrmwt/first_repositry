"""全国対戦用の専用ブラウザと戦績管理"""
import argparse
from contextlib import contextmanager
import re
import signal
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import Error, TimeoutError as PlaywrightTimeout, sync_playwright

from adaptive_score import (AdaptiveScore, CHROME_HAND_CATALOG, HAND_CATALOG, INITIAL_TARGET,
                            load_handwriting, shape_for_target)
from audit_duel import match_summary
from draw import SITE, draw
from duel_history import data_dir, history, new_match, save
from watch_ratings import INTERVAL, snapshot, fetch as fetch_chrome
from tor_duel import Page as TorPage, TorError, open_profile
from site_catalog import duel_catalog, load_duel, route_id

DUEL = SITE + "#duel"
FIND = "対戦相手を探す"
RULE_CHANGE = "対戦ルールが変わりました"


def browser_option(parser):
    parser.add_argument("--browser", choices=("tor", "chrome"), default="tor",
                        help="対戦ブラウザ（既定は tor。chrome は通常回線で接続）")


@contextmanager
def browser_page(browser, root, show):
    """Never switch browsers or reuse the user's everyday Chrome profile."""
    if browser == "tor":
        print("対戦ブラウザ Tor Browser")
        context = open_profile()
        try:
            yield context.pages[0]
        finally:
            context.close()
        return
    if browser != "chrome":
        raise ValueError(browser)
    profile = (root / "chrome").resolve()
    profile.mkdir(mode=0o700, parents=True, exist_ok=True)
    print("対戦ブラウザ Google Chrome（Tor経由ではありません）", profile)
    with sync_playwright() as pw:
        try:
            context = pw.chromium.launch_persistent_context(
                user_data_dir=str(profile), channel="chrome", handle_sigint=False,
                headless=not show, viewport={"width": 900, "height": 960}, locale="ja-JP")
        except Error as exc:
            raise SystemExit("Google Chrome を起動できません。インストール状況と"
                             f"対戦用プロフィールの二重起動を確認してください。{exc}") from None
        try:
            yield context.pages[0] if context.pages else context.new_page()
        finally:
            context.close()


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


def capture_rating(page, report):
    # The queue shows the rating carried into this match. Never read the
    # result board here: it has already advanced to the post-match value.
    text = page.evaluate("""() => {
        const status = document.querySelector('h2[role="status"]');
        if (status?.textContent.trim() !== '対戦相手を探しています'
            && !document.querySelector('.brush-clock')) return '';
        if (document.querySelector('.brush-verdict')) return '';
        return document.querySelector('#rankings')?.innerText || '';
    }""")
    match = re.search(r"自分のレート\s*([0-9]+)", text)
    if match:
        report["match_rating"] = int(match[1])
        report["rating_source"] = "live"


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
            if report.get("rated") and "match_rating" not in report:
                before = re.search(r"レート\s*([0-9]+)\s*→", report["rating"])
                if before:
                    report["match_rating"] = int(before[1])
                    report["rating_source"] = "result_before"
            report["scores"] = page.locator(".brush-gallery button").evaluate_all(
                "els=>els.map(e=>e.getAttribute('aria-label'))")
            return True
        if report.get("rated") and not seen and "match_rating" not in report:
            capture_rating(page, report)
        state = current(page)
        if state and state["index"] not in seen:
            detected = time.monotonic()
            seen.add(state["index"])
            char = state["char"]
            row = rows.get(char)
            entry = dict(state)
            report["rounds"].append(entry)
            if not row:
                entry["status"] = "unsupported"
                continue
            if "target" in report:
                entry["target"] = report["target"]
                row = shape_for_target(row, report["target"])
                entry.update(hand_style=row["style"], hand_form=row["hand_form"],
                             strokes=row["lines"], speed=row["speed"])
                if "hand_target" in row:
                    entry["hand_target"] = row["hand_target"]
                if abs(row["score"]-report["target"]) > 2:
                    print(f"{char} は目標±2点の候補なし。最も近い予測 {row['score']:.2f}点を使用", flush=True)
            entry["estimated"] = row["seconds"]
            if "score" in row:
                entry["predicted"] = row["score"]
                entry["route_id"] = route_id(row)
            if row["seconds"]+1 > state["left"]:
                entry["status"] = "late"
                print(entry, flush=True)
                continue
            paper = page.locator('.brush-sheet[data-closed="false"] canvas')
            start = time.monotonic()
            if isinstance(page, TorPage):
                if not page.draw_route(paper, row, deadline=detected+state["left"]-.35):
                    entry["status"] = "late"
                    entry["seconds"] = round(time.monotonic()-start, 3)
                    print(entry, flush=True)
                    continue
            else:
                side = paper.bounding_box()["width"]
                paths = [[(x/100, y/100) for x, y in line] for line in row["paths"]]
                draw(page, paper, paths, 7*side/344, row["speed"]*side/344)
            entry["seconds"] = round(time.monotonic()-start, 3)
            now = current(page)
            entry["left_after_draw"] = now["left"] if now and now["index"] == state["index"] else None
            confirm = page.get_by_role("button", name=f"「{char}」を確定", exact=True)
            if now and now["index"] == state["index"] and confirm.is_enabled(timeout=800):
                try:
                    confirm.click(timeout=1000)
                    entry["status"] = "clicked"
                except PlaywrightTimeout:
                    entry["status"] = "auto"
            else:
                entry["status"] = "auto"
            entry["elapsed"] = round(time.monotonic()-detected, 3)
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


def fetch(context):
    """Keep ranking requests in the selected browser context."""
    if isinstance(context.pages[0], TorPage):
        return context.pages[0].rankings()
    return fetch_chrome(context)


def version(page):
    return page.locator('script[src*="/bimoji/assets/index-"]').evaluate_all(
        "els => els.map(e => new URL(e.src).pathname.split('/').pop()).join(',')")


def rating_box(page):
    return page.get_by_role("checkbox", name="月間レート戦に参加", exact=True)


def lobby(page, rated=None):
    if isinstance(page, TorPage):
        page.open_lobby()
    else:
        page.goto("about:blank")
        page.goto(SITE, wait_until="domcontentloaded", timeout=30000)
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


def rival_rating(raw, name):
    board = snapshot(raw, int(time.time()))
    ratings = [p["rating"] for p in board["players"].values() if p["name"] == name]
    if not ratings:
        raise ValueError("指定名がTOP100にありません")
    return board["month"], max(ratings)


class RatingGoal:
    def __init__(self, name, wait=False, require_name=None):
        self.name = name
        self.repeat = wait
        self.playing = not wait
        self.require_name = require_name
        self.month = None
        self.match_rating = None

    def allow(self, page, stopping):
        while not stopping():
            if page.url != DUEL:
                return False
            try:
                status = page.locator(".brush-rating")
                mine = int(status.locator("strong").inner_text().strip())
                if "初期値" in status.inner_text():
                    raise SystemExit("対戦履歴のないプロフィールのため申し込みません")
                if self.require_name:
                    field = page.get_by_label("月間ランキング名", exact=True)
                    if field.count() != 1 or field.input_value() != self.require_name:
                        raise SystemExit("既存の月間ランキング名を確認できないため、改名も申込も行いません")
                if self.match_rating is not None:
                    mine = self.match_rating
                month, rival = rival_rating(fetch(page.context), self.name)
                page.bring_to_front()
                if self.month is not None and self.month != month:
                    raise SystemExit("月が変わったため連戦を終了します")
                self.month = month
                source = "試合開始時" if self.match_rating is not None else "待機画面"
                print(f"自分（{source}） {mine} / {self.name} {rival}", flush=True)
                # A tie preserves the current phase. Only a strict lead switches it.
                if mine < rival or (mine == rival and self.playing):
                    self.playing = True
                    return True
                if not self.repeat:
                    print("相手のレートを超えたため次の試合には申し込みません", flush=True)
                    return False
                self.playing = False
                self.match_rating = None
                print("監視中。10分後に再確認します。終了は Ctrl+C", flush=True)
                delay = INTERVAL
            except (Error, ValueError, KeyError, TypeError, AttributeError) as exc:
                print("レートを確認できないため60秒後に再確認します", str(exc)[:120], flush=True)
                delay = 60
            for _ in range(delay*4):
                if stopping() or page.url != DUEL:
                    return False
                page.wait_for_timeout(250)
            if stopping():
                return False
            lobby(page, True)
        return False


def enter_match(page, rows, report, rated, stopping, goal=None):
    for attempt in range(2):
        if page.url != DUEL or report["rounds"]:
            raise SystemExit("対戦の状態を確認できないため再申込を停止しました")
        if attempt and goal and not goal.allow(page, stopping):
            return None
        if page.url != DUEL or rating_box(page).is_checked() != rated:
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
            matches=None, stopping=lambda: False, goal=None, before_match=None, after_match=None, adaptive=None):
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
        if goal and not goal.allow(page, stopping):
            return
        if before_match:
            before_match(page)
        folder = new_match(root)
        report = dict(start=datetime.now().astimezone().isoformat(), rated=rated, rounds=[])
        if adaptive is not None:
            report["target"] = adaptive.target
            if adaptive.win_rate is not None:
                report["win_rate_goal"] = adaptive.win_rate
            print(f"今回の目標 1字 {adaptive.target:.2f}点", flush=True)
        try:
            result = enter_match(page, rows, report, rated, stopping, goal)
            if result is None:
                report["error"] = "申込前に停止"
                return
            if not result:
                raise SystemExit("試合結果を確認できませんでした。再申込は行いません")
            print(report["result"], report["total"], report["rating"])
            if goal and "match_rating" in report:
                source = "試合中の表示" if report["rating_source"] == "live" else "結果の矢印左側"
                print(f"判定用レート {report['match_rating']}（{source}）", flush=True)
            if adaptive is not None:
                adaptive.record(report["result"])
                report["recent"] = list(adaptive.recent)
                report["next_target"] = adaptive.target
                print(f"直近 {'・'.join(adaptive.recent)} 次の目標 {adaptive.target:.2f}点", flush=True)
            save(folder, report)
            if after_match:
                after_match(report)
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
        if goal:
            if "match_rating" not in report:
                raise SystemExit("試合開始時のレートが不明のため連戦を終了します")
            goal.match_rating = report["match_rating"]
            print(f"{completed}試合完了。5秒後にレートを再確認します", flush=True)
        else:
            print(f"{completed}試合完了。5秒後に次のレート戦へ進みます。終了は Ctrl+C", flush=True)
        for _ in range(20):
            page.wait_for_timeout(250)
            if stopping() or page.url != DUEL:
                return
        lobby(page, rated)


def run_series(page, rows, root, name, matches, goal=None, *, before_match=None, after_match=None, adaptive=None):
    stop = False

    def request_stop(signum, frame):
        nonlocal stop
        stop = True

    print("自動連戦を開始します。Ctrl+C で次の申込を停止します。", flush=True)
    previous = signal.signal(signal.SIGINT, request_stop)
    try:
        session(page, rows, root, series=True, show=True, name=name,
                matches=matches, stopping=lambda: stop, goal=goal,
                before_match=before_match, after_match=after_match, adaptive=adaptive)
    finally:
        signal.signal(signal.SIGINT, previous)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    browser_option(parser)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--rated-once", action="store_true", help="月間レート戦に1回参加")
    modes.add_argument("--series", action="store_true", help="ブラウザを表示し月間レート戦に自動で連続参加")
    modes.add_argument("--practice-once", action="store_true", help="レートに影響しない練習対戦を1回")
    modes.add_argument("--check", action="store_true", help="全国対戦画面の更新と確認のみ。申込なし")
    modes.add_argument("--stats", action="store_true", help="戦績を表示しCSVを再出力")
    parser.add_argument("--adaptive", nargs="?", type=float, const=INITIAL_TARGET, metavar="初期点",
                        help=f"1字の初期目標（0〜99.95、省略時{INITIAL_TARGET}点）。一筆ずつ描き、直近3試合の2敗以上で+3点、3連勝で−2点")
    parser.add_argument("--win-rate", type=int, metavar="目標勝率",
                        help="--adaptive の調整を勝率指定に切り替えます（1〜99％の整数）。82なら勝ち−0.45点、負け＋2.05点")
    parser.add_argument("--matches", type=int, help="--series の試合数上限（省略時は無制限）")
    parser.add_argument("--name", help="試合終了後に保存する月間ランキング名")
    parser.add_argument("--show", action="store_true")
    parser.add_argument("--catalog", type=Path, help="再採点済みの全字カタログ")
    parser.add_argument("--until-above", metavar="相手名", help="指定名の最高レートを超えたら連戦を終了")
    parser.add_argument("--wait-overtake", action="store_true", help="抜かれたら連戦し、上回ったら監視に戻る")
    parser.add_argument("--require-name", help="既存の月間ランキング名が一致する場合だけ連戦する")
    args = parser.parse_args()
    adaptive = None
    if args.win_rate is not None and args.adaptive is None:
        parser.error("--win-rate には --adaptive が必要です")
    if args.adaptive is not None:
        if not (args.series or args.practice_once):
            parser.error("--adaptive は --series または --practice-once と併用してください")
        try:
            adaptive = AdaptiveScore(args.adaptive, win_rate=args.win_rate)
        except ValueError as exc:
            parser.error(str(exc))
    if args.until_above is not None and (not args.series or not args.until_above.strip()):
        parser.error("--until-above は --series と空でない相手名を指定してください")
    if args.wait_overtake and not args.until_above:
        parser.error("--wait-overtake には --until-above が必要です")
    if args.require_name is not None and (not args.until_above or not args.require_name.strip() or args.name is not None):
        parser.error("--require-name は --until-above と併用し、--name は外してください")
    goal = RatingGoal(args.until_above, args.wait_overtake, args.require_name) if args.until_above else None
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
    hand_catalog = CHROME_HAND_CATALOG if args.browser == "chrome" else HAND_CATALOG
    catalog = args.catalog or (hand_catalog if adaptive is not None else duel_catalog())
    loader = load_handwriting if adaptive is not None else load_duel
    rows = loader(catalog)
    if adaptive is not None:
        print("手書き調整モード（各筆画を一度ずつ描画、Windows用の予測点）", catalog)
    else:
        print("対戦用の描画経路", catalog, next(iter(rows.values()))["speed"], "px/秒")
    try:
        with browser_page(args.browser, root, show) as page:
            if args.check:
                lobby(page)
                if page.get_by_text(RULE_CHANGE).first.is_visible():
                    raise SystemExit("対戦ルール変更の通知が表示されています")
                print("対戦申込は行っていません")
                return
            if args.series:
                def refresh_routes(_page):
                    # Load the complete catalog before replacing the last good snapshot.
                    try:
                        latest = loader(catalog)
                    except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
                        print(f"描画経路を更新できません。前回の経路で続行します。{exc}", flush=True)
                        return
                    if latest != rows:
                        rows.update(latest)
                        print("最新の描画経路を反映しました", catalog, flush=True)

                return run_series(page, rows, root, args.name, args.matches, goal,
                                  before_match=refresh_routes, adaptive=adaptive)
            session(page, rows, root, show=show, name=args.name,
                    rated=not args.practice_once, adaptive=adaptive)
    except (TorError, Error, OSError) as exc:
        raise SystemExit(f"{args.browser} での対戦を停止しました。{exc}") from None


if __name__ == "__main__":
    main()
