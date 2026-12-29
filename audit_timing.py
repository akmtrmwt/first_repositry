"""Audit local duel timing and zero scores without opening the game."""
import argparse
from collections import Counter
import csv
import json
import math
from pathlib import Path
import re
from statistics import mean

from duel_history import data_dir
from site_catalog import duel_catalog, load_duel, route_id


def route_cost(row):
    # draw() sends all moves. The game's distance filter runs after delivery.
    moves = len(row["paths"]) + sum(
        max(1, math.ceil(math.dist(a, b)*344/700))
        for line in row["paths"] for a, b in zip(line, line[1:]))
    return dict(char=row["char"], route_id=route_id(row), predicted=row["score"],
                estimated=row["seconds"], points=row["points"], moves=moves,
                strokes=len(row["paths"]), mouse_calls=moves+2*len(row["paths"]))


def records(report, routes):
    rounds = {(r["index"], r["char"]): r for r in report.get("rounds", [])}
    scores = {}
    for label in report.get("scores", []):
        m = re.search(r"(\d+)字目「(.)」\s*自分\s*(\d+(?:\.\d+)?)点", label or "")
        if m:
            scores[int(m[1]), m[2]] = float(m[3])
    for key in sorted(rounds.keys() | scores.keys()):
        i, c = key
        r = rounds.get(key, {})
        rid = r.get("route_id")
        cost = routes.get(c, {})
        same = bool(rid and rid == cost.get("route_id"))
        yield dict(start=report.get("start"), index=i, char=c, actual=scores.get(key),
                   status=r.get("status", "unknown" if r else "unseen"),
                   left=r.get("left"), estimated=r.get("estimated", cost.get("estimated") if same else None),
                   seconds=r.get("seconds"), left_after_draw=r.get("left_after_draw"),
                   elapsed=r.get("elapsed"), route_id=rid, current=same)


def export(path, rows):
    if path and rows:
        with path.open("x", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*", type=Path, help="result.json（省略時はこのPCの全戦績）")
    parser.add_argument("--catalog", type=Path, default=duel_catalog())
    parser.add_argument("--routes-csv", type=Path, help="全字の推定値を新規保存")
    parser.add_argument("--csv", type=Path, help="各試合の実測値を新規保存")
    parser.add_argument("--current", action="store_true", help="現行経路IDの記録に限定")
    args = parser.parse_args()
    costs = {c: route_cost(r) for c, r in load_duel(args.catalog).items()}
    routes = sorted(costs.values(), key=lambda r: -r["estimated"])
    print(f'{len(routes)}字の推定描画時間 平均{mean(r["estimated"] for r in routes):.3f}秒',
          f'最大{routes[0]["estimated"]:.3f}秒 残り9秒で見送る経路{sum(r["estimated"]>8 for r in routes)}字')
    print("推定時間上位", " ".join(f'{r["char"]} {r["estimated"]:.3f}' for r in routes[:10]))
    export(args.routes_csv, routes)
    paths = args.files or sorted((data_dir()/"matches").glob("*/result.json"))
    rows = [r for path in paths for r in records(json.loads(path.read_text(encoding="utf8")), costs)
            if not args.current or r["current"]]
    if not rows:
        print("該当する戦績がありません")
        return
    export(args.csv, rows)
    zeros = [r for r in rows if r["actual"] == 0]
    drawn = [r for r in rows if r["seconds"] is not None]
    print("戦績", len(rows), "字", dict(Counter(r["status"] for r in rows)))
    print("0点", len(zeros), "字", dict(Counter(r["status"] for r in zeros)))
    if drawn:
        print("実測9秒以上", sum(r["seconds"]>=9 for r in drawn), "字 / 描画", len(drawn), "字")
    print("直近の0点と描画時間上位（秒）")
    print("日時 文字 得点 状態 開始時残り 推定 描画 検出から確定処理終了まで 現行経路")
    for r in zeros[-10:] + sorted(drawn, key=lambda r: -r["seconds"])[:5]:
        print(*(r[k] if r[k] is not None else "-" for k in
                ("start", "char", "actual", "status", "left", "estimated", "seconds", "elapsed", "current")))


if __name__ == "__main__":
    main()
