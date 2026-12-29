"""Monitor the public monthly duel TOP100, independently of the game profile."""
import argparse
from datetime import datetime
import json
import os
import re
import shutil
import subprocess
import time

from playwright.sync_api import Error, sync_playwright

from duel_history import data_dir

INTERVAL = 600
SITE = "https://mana11.app/bimoji/"


def fetch(browser):
    page = browser.new_page()
    try:
        page.goto(SITE, wait_until="domcontentloaded")
        with page.expect_response(lambda r: r.url.split("?")[0] == "https://api.mana11.app/bimoji/live"
                                  and r.request.method == "GET" and r.status == 200) as response:
            page.get_by_text("全国対戦 TOP100", exact=True).first.click()
        return response.value.json()
    finally:
        page.close()


def snapshot(raw, now):
    month = raw["month"]
    if not re.fullmatch(r"\d{4}-\d{2}", month) or not 1 <= len(raw["top"]) <= 100:
        raise ValueError("月または件数が不正です")
    players = {}
    for row in raw["top"]:
        ref, rating, rank = row["ref"], row["value"], row["rank"]
        if (not isinstance(ref, str) or not ref or ref in players or
                not isinstance(rating, int) or not isinstance(rank, int) or not 1 <= rank <= 100):
            raise ValueError("ランキングの形式を確認してください")
        name = "".join(c for c in (row["name"] or "匿名") if c.isprintable())[:30]
        players[ref] = dict(name=name, rating=rating, rank=rank)
    return dict(month=month, time=now, players=players)


def link_candidates(previous, current):
    """Propagate tentative matches only across adjacent monthly polls."""
    if (previous["month"] != current["month"] or
            abs(current["time"] - previous["time"] - INTERVAL) > 90):
        return
    old, new = previous["players"], current["players"]
    for ref in old.keys() & new.keys():
        new[ref]["track"] = old[ref].get("track", ref)

    # Updated entries may have new public refs. Restrict tentative matches
    # to disappeared/new entries sharing the displayed name. Ties stay unknown.
    def closest(player, entries, keys):
        candidates = sorted((abs(entries[k]["rating"] - player["rating"]), k)
                            for k in keys if entries[k]["name"] == player["name"])
        if not candidates or candidates[0][0] > 200:
            return None
        if len(candidates) > 1 and candidates[0][0] == candidates[1][0]:
            return None
        return candidates[0][1]

    gone, added = old.keys() - new.keys(), new.keys() - old.keys()
    for ref in added:
        match = closest(new[ref], old, gone)
        if match and closest(old[match], new, added) == ref:
            new[ref]["track"] = old[match].get("track", match)


def compare(history, current, short=50, hourly=100):
    """Compare to the last poll and the poll closest to one hour ago."""
    for previous, later in zip(history, history[1:]+[current]):
        link_candidates(previous, later)
    alerts = []
    for seconds, threshold in [(INTERVAL, short), (6*INTERVAL, hourly)]:
        target = current["time"] - seconds
        choices = [s for s in history if s["month"] == current["month"]
                   and abs(s["time"] - target) <= 90]
        if not choices:
            continue
        base = min(choices, key=lambda s: abs(s["time"] - target))
        tracks = {p.get("track", k): p for k, p in base["players"].items()}
        for ref, player in current["players"].items():
            track = player.get("track", ref)
            old = base["players"].get(ref)
            label = "" if old else "【候補】"
            if not old:
                old = tracks.get(track)
            if not old or player["rating"] - old["rating"] < threshold:
                continue
            # Suppress repeated rolling-hour alerts until another threshold is gained.
            if seconds == 3600 and any(
                    track in s.get("hourly", {}) and player["rating"] < s["hourly"][track] + hourly
                    for s in history if s["time"] >= target):
                continue
            if seconds == 3600:
                current.setdefault("hourly", {})[track] = player["rating"]
            alerts.append(f'{label}{player["rank"]}位 {player["name"]} '
                          f'{old["rating"]}→{player["rating"]} '
                          f'(+{player["rating"]-old["rating"]} / {seconds//60}分)')
    return alerts


def notify(message):
    print("\a" + message, flush=True)
    if os.name == "nt":
        # Keep untrusted display names out of the PowerShell source.
        script = """
        Add-Type -AssemblyName System.Windows.Forms
        $icon = New-Object System.Windows.Forms.NotifyIcon
        $icon.Icon = [System.Drawing.SystemIcons]::Information
        $icon.Visible = $true
        $icon.ShowBalloonTip(10000, 'Bimoji TOP100', $env:BIMOJI_ALERT, 'Info')
        Start-Sleep -Seconds 12
        $icon.Dispose()
        """
        subprocess.Popen(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                         creationflags=subprocess.CREATE_NO_WINDOW,
                         env=dict(os.environ, BIMOJI_ALERT=message[:240]))


def poll(browser, root, short, hourly):
    state = root/"history.json"
    raw = fetch(browser)
    current = snapshot(raw, int(time.time()))
    history = json.loads(state.read_text(encoding="utf8")) if state.exists() else []
    history = [s for s in history if s["month"] == current["month"]
               and 0 < current["time"] - s["time"] <= 3690]
    alerts = compare(history, current, short, hourly)
    stamp = datetime.fromtimestamp(current["time"]).astimezone().isoformat(timespec="seconds")
    print(stamp, current["month"], len(current["players"]), "件",
          "初回記録" if not history else f"上昇通知 {len(alerts)}件", flush=True)
    if alerts:
        with (root/"alerts.jsonl").open("a", encoding="utf8") as f:
            print(json.dumps(dict(time=stamp, alerts=alerts), ensure_ascii=False), file=f)
    tmp = state.with_suffix(".tmp")
    tmp.write_text(json.dumps((history+[current])[-8:], ensure_ascii=False), encoding="utf8")
    tmp.replace(state)
    if alerts:
        notify("\n".join(alerts))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--short", type=int, default=50, help="10分の上昇幅")
    parser.add_argument("--hourly", type=int, default=100, help="60分の上昇幅")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--test-notify", action="store_true")
    args = parser.parse_args()
    if args.test_notify:
        notify("美文字ランキング 通知テスト")
        return
    if min(args.short, args.hourly) <= 0:
        parser.error("上昇幅は正の整数を指定してください")
    root = data_dir()/"ranking"
    root.mkdir(parents=True, exist_ok=True)
    print("監視データ", root, flush=True)
    with sync_playwright() as pw:
        while True:
            start = time.monotonic()
            try:
                browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
                try:
                    poll(browser, root, args.short, args.hourly)
                finally:
                    browser.close()
            except (Error, ValueError, KeyError, TypeError, OSError) as exc:
                if args.once:
                    raise
                print(datetime.now(), "監視エラー。次回再試行", str(exc)[:180], flush=True)
            if args.once:
                return
            time.sleep(max(1, INTERVAL - (time.monotonic() - start)))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("監視を停止しました")
