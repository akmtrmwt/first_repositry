"""保存済みの対戦の各字を対戦時の経路の予測点と照合する。通信・対戦なし。"""
import argparse
import json
import re
from decimal import Decimal
from pathlib import Path

from duel_history import data_dir
from site_catalog import ROOT


def compare(report, baseline):
    rounds = {r["index"]: r for r in report["rounds"]}
    for label in report.get("scores", []):
        match = re.search(r"(\d+)字目「(.)」\s*自分\s*(\d+(?:\.\d+)?)点", label or "")
        if not match:
            continue
        index, char, actual = match.groups()
        entry = rounds.get(int(index), {})
        if entry.get("char") != char or entry.get("status") != "clicked":
            continue
        prediction = entry.get("predicted", baseline.get(char))
        if prediction is None:
            continue
        predicted = Decimal(str(prediction))
        yield index, char, predicted, Decimal(actual), Decimal(actual)-predicted


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*", type=Path, help="result.json（省略時は全履歴）")
    args = parser.parse_args()
    paths = args.files or sorted((data_dir()/"matches").glob("*/result.json"))
    baseline = json.loads((ROOT/"profiles/site-baseline.json").read_text(encoding="utf8"))
    errors = []
    for path in paths:
        report = json.loads(path.read_text(encoding="utf8"))
        if not report.get("scores"):
            continue
        print(path.parent.name, " ".join(report.get("builds", [])), "字順 文字 予測 実得点 実得点−予測")
        rows = list(compare(report, baseline))
        for index, char, predicted, actual, delta in rows:
            print(f"{index} {char} {predicted:.2f} {actual:.2f} {delta:+.2f}")
            errors.append(abs(delta))
        if len(rows) != len(report["scores"]):
            print("未確定・未描画・読取不能の文字を除外しました")
    if errors:
        print(f"{len(errors)}字中 {sum(e <= Decimal('0.01') for e in errors)}字が誤差0.01点以内、"
              f"平均絶対誤差 {sum(errors)/len(errors):.3f}点、最大 {max(errors):.2f}点")
    else:
        print("照合できる確定済みの文字がありません")


if __name__ == "__main__":
    main()
