"""保存済みの対戦の各字を対戦時の経路の予測点と照合する。通信・対戦なし。"""
import argparse
import csv
import json
import re
from decimal import Decimal
from pathlib import Path

from duel_history import data_dir
from site_catalog import ROOT, duel_catalog, load_duel, route_id


def scored_letters(report):
    for label in report.get("scores", []):
        match = re.search(r"(\d+)字目「(.)」\s*自分\s*(\d+(?:\.\d+)?)点", label or "")
        if match:
            index, char, actual = match.groups()
            yield index, char, Decimal(actual)


def compare(report, baseline, current=None):
    rounds = {r["index"]: r for r in report["rounds"]}
    for index, char, actual in scored_letters(report):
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
        yield index, char, predicted, actual, actual-predicted


def compare_target(report):
    if "target" in report:
        target = Decimal(str(report["target"]))
        for index, char, actual in scored_letters(report):
            yield index, char, target, actual, actual-target


def match_summary(report):
    """Use recorded predictions only. Never substitute a newer catalog here."""
    lines = []
    if "target" in report:
        # A timeout also counts against the target, even without a submitted route.
        errors = []
        lines.append("字順 文字 目標 実得点 差（実得点−目標）")
        for index, char, target, actual, delta in compare_target(report):
            errors.append(abs(delta))
            lines.append(f"{index} {char} {target:.2f} {actual:.2f} {delta:+.2f}")
        if errors:
            hits = sum(e <= 2 for e in errors)
            lines.append(f"目標±2点以内 {hits}/{len(errors)}字、最大絶対差 {max(errors):.2f}点")
        if len(errors) != len(report.get("scores", [])):
            lines.append("実得点を読み取れなかった文字は集計から除外しました")
    pairs = list(compare(report, {}))
    if not pairs:
        return "\n".join(lines + ["照合可能な確定済みの文字がありません"])
    lines.append("字順 文字 予測 実得点 差（実得点−予測）")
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
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--target", action="store_true", help="手書き調整モードの実得点と目標点を比較")
    mode.add_argument("--current", action="store_true", help="現在の描画経路と一致する記録のみ")
    parser.add_argument("--catalog", type=Path, help="--current の比較対象")
    parser.add_argument("--rated-only", action="store_true", help="レート戦と記録された試合のみ")
    parser.add_argument("--csv", type=Path, help="照合結果を新規CSVに保存")
    args = parser.parse_args()
    if args.catalog and not args.current:
        parser.error("--catalog は --current と併用してください")
    current = load_duel(args.catalog or duel_catalog()) if args.current else None
    paths = args.files or sorted((data_dir()/"matches").glob("*/result.json"))
    label = "目標" if args.target else "予測"
    baseline = json.loads((ROOT/"profiles/site-baseline.json").read_text(encoding="utf8"))
    errors = []
    records = []
    for path in paths:
        report = json.loads(path.read_text(encoding="utf8"))
        if args.rated_only and report.get("rated") is not True:
            continue
        if not report.get("scores") or (args.target and "target" not in report):
            continue
        print(path.parent.name, " ".join(report.get("builds", [])), f"字順 文字 {label} 実得点 実得点−{label}")
        rows = list(compare_target(report) if args.target else compare(report, baseline, current))
        rounds = {entry["index"]: entry for entry in report["rounds"]}
        for index, char, predicted, actual, delta in rows:
            entry = rounds.get(int(index), {})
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
                             "target" if args.target else "predicted", "actual", "delta"])
            writer.writerows(records)
    if errors:
        tolerance = Decimal("2" if args.target else "0.01")
        print(f"{len(errors)}字中 {sum(e <= tolerance for e in errors)}字が誤差{tolerance}点以内、"
              f"平均絶対誤差 {sum(errors)/len(errors):.3f}点、最大 {max(errors):.2f}点")
    else:
        print("照合できる確定済みの文字がありません")


if __name__ == "__main__":
    main()
