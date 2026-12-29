"""Apply complete blocks of verified Windows traces to the timed catalog."""
import argparse
import csv
import json
from pathlib import Path
import re
from statistics import mean

from inverse_batch import cohort
from site_catalog import DUEL_SPEED, WINDOWS_CATALOG, load, route_id, validate
from site_routes import estimate
from windows_routes import save


def boundaries(count):
    return [*range(100, count, 100), count] if count else []


def verified(root, old, proof):
    c = old["char"]
    state = json.loads((root/f"{c}.json").read_text(encoding="utf8"))
    r = state["row"]
    validate(r)
    if (state["input"] != route_id(old) or state["before"] != old["score"] or
            r["char"] != c or (c, route_id(r), r["score"]) != proof or
            r["speed"] != DUEL_SPEED or r["seconds"] > 9 or r["points"] > 500 or
            round(estimate(r["paths"], speed=DUEL_SPEED)[1], 3) != r["seconds"]):
        raise ValueError(f"Inconsistent replay for {c}")
    final = r if r["score"] > old["score"] else old
    return final, dict(char=c, before=old["score"], span=state["span"],
                       tolerance=state["tolerance"], initial=state["history"][0],
                       passes=len(state["history"])-1, replay=r["score"],
                       after=final["score"], gain=round(final["score"]-old["score"], 2),
                       seconds=final["seconds"], points=final["points"],
                       route_id=route_id(final))


def write_csv(path, rows):
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    tmp.replace(path)


def checkpoint(root, count):
    base = load(root/"base.jsonl")
    targets = cohort(base, 99.30, 99.70)
    if count not in boundaries(len(targets)):
        raise ValueError("Expected a block of 100 or the remaining characters")
    checks = (root/"check").read_text(encoding="utf8").splitlines(keepends=True)
    if len(checks) < count or not checks[count-1].endswith("\n"):
        raise ValueError("Incomplete verification log")
    live = load(WINDOWS_CATALOG)
    details = []
    for old, line in zip(targets[:count], checks):
        c, rid, score = line.split()
        chosen, report = verified(root, old, (c, rid, float(score)))
        if live[c] != old and live[c] != chosen:
            raise ValueError(f"Catalog changed independently for {c}")
        live[c] = chosen
        details.append(report)
    publish(live, details, "windows-inverse990", 99.70)


def publish(live, details, name, goal):
    sheet = Path("docs/windows-scores.csv")
    with sheet.open(encoding="utf-8-sig") as f:
        data = list(csv.DictReader(f))
    if len(data) != len(live) or set(d["char"] for d in data) != set(live):
        raise ValueError("Incomplete score sheet")
    for d in data:
        row = live[d["char"]]
        d.update(after=row["score"], seconds=row["seconds"], route_id=route_id(row),
                 gain=round(row["score"]-float(d["before"]), 2))
    scores = [r["score"] for r in live.values()]
    summary = (f"Windows用の全{len(scores):,}字で平均{mean(scores):.3f}点、最低{min(scores):.2f}点、"
               f"99.50点以上は{sum(v>=99.5 for v in scores):,}字です。")
    readme = Path("README.md")
    text = re.sub("Windows用の全1,068字で平均.*?字です。", summary, readme.read_text(encoding="utf8"))
    if "windows-inverse990.csv" not in text:
        text = text.replace("目標点は `--goal`", "[99.30〜99.69点の逆算結果](docs/windows-inverse990.csv)も掲載しています。目標点は `--goal`")
    save(live, WINDOWS_CATALOG)
    write_csv(sheet, data)
    write_csv(Path("docs") / f"{name}.csv", details)
    readme.write_text(text, encoding="utf8")
    print(len(details), "verified", sum(d["gain"]>0 for d in details), "improved",
          sum(d["after"]>=goal for d in details), f"reached {goal:.2f}", summary, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("count", type=int)
    parser.add_argument("--root", type=Path, default=Path("runs/inv990"))
    args = parser.parse_args()
    checkpoint(args.root, args.count)
