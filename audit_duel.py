"""保存済みの対戦の各字を対戦時の経路の予測点と照合する。通信・対戦なし。"""
import argparse
import csv
import json
import re
from decimal import Decimal
from pathlib import Path

from duel_history import data_dir
from site_catalog import ROOT, duel_catalog, load_duel, route_id


def compare(report, baseline, current=None):
    rounds = {r["index"]: r for r in report["rounds"]}
    for label in report.get("scores", []):
        match = re.search(r"(\d+)字目「(.)」\s*自分\s*(\d+(?:\.\d+)?)点", label or "")
        if not match:
            continue
        index, char, actual = match.groups()
        entry = rounds.get(int(index), {})
        if entry.get("char") != char or entry.get("status") != "clicked":
            continue
        if current is not None:
            if char not in current or entry.get("route_id") != route_id(current[char]):
                continue
            prediction = current[char]["score"]
        else:
            prediction = entry.get("predicted", baseline.get(char))
        if prediction is None:
            continue
        predicted = Decimal(str(prediction))
        yield index, char, predicted, Decimal(actual), Decimal(actual)-predicted


def match_summary(report):
    """Use recorded predictions only. Never substitute a newer catalog here."""
    pairs = list(compare(report, {}))
    if not pairs:
        return "照合可能な確定済みの文字がありません"
    lines = ["字順 文字 予測 実得点 差（実得点−予測）"]
    for index, char, predicted, actual, delta in pairs:
        lines.append(f"{index} {char} {predicted:.2f} {actual:.2f} {delta:+.2f}")
    predicted = sum(item[2] for item in pairs)
    actual = sum(item[3] for item in pairs)
    errors = [abs(item[4]) for item in pairs]
    within = sum(value <= Decimal("0.01") for value in errors)
    lines.append(f"照合した{len(pairs)}字の小計 {predicted:.2f} {actual:.2f} {actual-predicted:+.2f}")
    lines.append(f"誤差0.01点以内 {within}/{len(pairs)}字、最大絶対誤差 {max(errors):.2f}点")
    if len(pairs) != len(report["scores"]) or len(pairs) != len(report["rounds"]):
        lines.append("照合できなかった文字は小計から除外しました")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*", type=Path, help="result.json（省略時は全履歴）")
    parser.add_argument("--current", action="store_true", help="現在の描画経路と一致する記録のみ")
    parser.add_argument("--catalog", type=Path, help="--current の比較対象")
    parser.add_argument("--rated-only", action="store_true", help="レート戦と記録された試合のみ")
    parser.add_argument("--csv", type=Path, help="照合結果を新規CSVに保存")
    args = parser.parse_args()
    if args.catalog and not args.current:
        parser.error("--catalog は --current と併用してください")
    current = load_duel(args.catalog or duel_catalog()) if args.current else None
    paths = args.files or sorted((data_dir()/"matches").glob("*/result.json"))
    baseline = json.loads((ROOT/"profiles/site-baseline.json").read_text(encoding="utf8"))
    errors = []
    records = []
    for path in paths:
        report = json.loads(path.read_text(encoding="utf8"))
        if args.rated_only and report.get("rated") is not True:
            continue
        if not report.get("scores"):
            continue
        print(path.parent.name, " ".join(report.get("builds", [])), "字順 文字 予測 実得点 実得点−予測")
        rows = list(compare(report, baseline, current))
        rounds = {entry["index"]: entry for entry in report["rounds"]}
        for index, char, predicted, actual, delta in rows:
            entry = rounds[int(index)]
            records.append([report.get("start"), report.get("rated"), " ".join(report.get("builds", [])),
                            index, char, entry.get("route_id"), predicted, actual, delta])
            print(f"{index} {char} {predicted:.2f} {actual:.2f} {delta:+.2f}")
            errors.append(abs(delta))
        if len(rows) != len(report["scores"]):
            print("照合条件を満たさない文字を除外しました")
    if args.csv:
        with args.csv.open("x", encoding="utf-8-sig", newline="") as out:
            writer = csv.writer(out)
            writer.writerow(["start", "rated", "builds", "index", "char", "route_id",
                             "predicted", "actual", "delta"])
            writer.writerows(records)
    if errors:
        print(f"{len(errors)}字中 {sum(e <= Decimal('0.01') for e in errors)}字が誤差0.01点以内、"
              f"平均絶対誤差 {sum(errors)/len(errors):.3f}点、最大 {max(errors):.2f}点")
    else:
        print("照合できる確定済みの文字がありません")


if __name__ == "__main__":
    main()
