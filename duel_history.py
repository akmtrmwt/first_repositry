"""Local match summaries. Browser data lives outside the checkout."""
import csv
import json
import os
import re
from datetime import datetime
from pathlib import Path


def data_dir():
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_DATA_HOME")
    return (Path(base) if base else Path.home()/".local"/"share")/"BimojiDuel"


def new_match(root):
    folder = root/"matches"/datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    folder.mkdir(parents=True)
    return folder


def save(folder, report):
    tmp = folder/"result.tmp"
    tmp.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
    tmp.replace(folder/"result.json")


def summary(report):
    if not report.get("rated", True) or not report.get("result") or report["result"] == "対戦中止":
        return None
    total = re.search(r"自分\s*([\d.]+)\s*対\s*相手\s*([\d.]+)", report.get("total", ""))
    rating = re.search(r"レート\s*(\d+)\s*→\s*(\d+)", report.get("rating", ""))
    verdict = report["result"]
    outcome = next((v for v in ("勝ち", "負け", "引き分け") if v in verdict), "不明")
    return dict(start=report["start"], result=outcome,
                mine=total[1] if total else "", opponent=total[2] if total else "",
                before=rating[1] if rating else "", after=rating[2] if rating else "")


def history(root):
    rows = []
    for path in sorted((root/"matches").glob("*/result.json")):
        row = summary(json.loads(path.read_text(encoding="utf8")))
        if row:
            rows.append(row)
    if not rows:
        print("完了した試合はありません")
        return
    scores = [float(r["mine"]) for r in rows if r["mine"]]
    wins = sum(r["result"] == "勝ち" for r in rows)
    known = sum(r["result"] != "不明" for r in rows)
    print(f"{len(rows)}試合 {wins}勝", end=" ")
    if known:
        print(f"勝率 {wins/known:.1%}", end=" ")
    if scores:
        print(f"平均合計 {sum(scores)/len(scores):.2f}点", end=" ")
    print("直近レート", rows[-1]["after"] or "未取得")
    try:
        tmp = root/"history.tmp"
        with tmp.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)
        tmp.replace(root/"history.csv")
    except PermissionError:
        print("CSVを閉じて --stats で再出力してください。試合記録は保存済みです。")
