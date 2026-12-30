"""Publish Windows floor improvements with optional independent replay."""
import argparse
import json
import shutil
from pathlib import Path

from floor_routes import TARGET, targets
from inverse_checkpoint import publish
from site_catalog import DUEL_SPEED, MAX_DUEL_STROKES, WINDOWS_CATALOG, load, route_id, validate
from site_routes import estimate
from optimize_ki import samples


def verified(old, state, proof):
    row = state["row"]
    validate(row)
    c = old["char"]
    if (state["input"] != route_id(old) or state["before"] != old["score"] or
            row["char"] != c or (proof is not None and (c, route_id(row), row["score"]) != proof) or
            row["points"] != sum(map(len, samples(row["paths"], DUEL_SPEED, char=c)["strokes"])) or
            row["lines"] > MAX_DUEL_STROKES or
            row["speed"] != DUEL_SPEED or row["points"] > 500 or row["seconds"] > 9 or
            round(estimate(row["paths"], speed=DUEL_SPEED)[1], 3) != row["seconds"]):
        raise ValueError(f"Inconsistent replay for {c}")
    return row if old["lines"] > MAX_DUEL_STROKES or row["score"] > old["score"] else old


def checkpoint(root, goal=TARGET, limit=None, local=False, *, name=None):
    original = load(root/"base.jsonl")
    rows = targets(original, goal)
    checks = [None]*len(rows) if local else (root/"check").read_text(encoding="utf8").splitlines()
    if limit is not None:
        if not 0 < limit <= len(rows):
            raise ValueError("Invalid checkpoint size")
        rows, checks = rows[:limit], checks[:limit]
    current = load(WINDOWS_CATALOG)
    previous = root/"published.jsonl"
    published = load(previous) if previous.exists() else original
    details = []
    for old, proof in zip(rows, checks, strict=True):
        c = old["char"]
        if proof is not None:
            letter, rid, score = proof.split()
            proof = (letter, rid, float(score))
        state = json.loads((root/f"{old['char']}.json").read_text(encoding="utf8"))
        chosen = verified(old, state, proof)
        if current[c] not in (published[c], chosen) or chosen["score"] < current[c]["score"]:
            raise ValueError(f"Catalog changed independently for {c}")
        current[c] = chosen
        details.append(dict(char=c, before=old["score"], after=chosen["score"],
                            gain=round(chosen["score"]-old["score"], 2),
                            seconds=chosen["seconds"], points=chosen["points"],
                            route_id=route_id(chosen)))
    if not details:
        return
    publish(current, details, name or f"windows-floor{round(10*goal)}", goal)
    shutil.copyfile(WINDOWS_CATALOG, previous)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path)
    parser.add_argument("--goal", type=float, choices=(99.00, 99.25, 99.50, 99.60, 99.70, 99.80), default=TARGET)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--local", action="store_true", help="Use the local score recorded during search")
    args = parser.parse_args()
    if args.goal in (99.25, 99.80) and not args.root:
        parser.error("Specify --root for the rule 6 pass")
    checkpoint(args.root or Path(f"runs/floor{round(10*args.goal)}"), args.goal, args.limit, args.local,
               name={99.25: "windows-fill", 99.80: "windows-rule6-998"}.get(args.goal))
