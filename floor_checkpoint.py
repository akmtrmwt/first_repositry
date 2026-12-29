"""Publish Windows floor improvements only after independent replay."""
import argparse
import json
import shutil
from pathlib import Path

from floor_routes import TARGET
from inverse_batch import cohort
from inverse_checkpoint import publish
from site_catalog import DUEL_SPEED, WINDOWS_CATALOG, load, route_id, validate
from site_routes import estimate


def verified(old, state, proof):
    row = state["row"]
    validate(row)
    c = old["char"]
    if (state["input"] != route_id(old) or state["before"] != old["score"] or
            row["char"] != c or (c, route_id(row), row["score"]) != proof or
            row["speed"] != DUEL_SPEED or row["points"] > 500 or row["seconds"] > 9 or
            round(estimate(row["paths"], speed=DUEL_SPEED)[1], 3) != row["seconds"]):
        raise ValueError(f"Inconsistent replay for {c}")
    return row if row["score"] > old["score"] else old


def checkpoint(root):
    original = load(root/"base.jsonl")
    targets = cohort(original, 0, TARGET)
    checks = (root/"check").read_text(encoding="utf8").splitlines()
    current = load(WINDOWS_CATALOG)
    previous = root/"published.jsonl"
    published = load(previous) if previous.exists() else original
    details = []
    for old, proof in zip(targets, checks, strict=True):
        c, rid, score = proof.split()
        state = json.loads((root/f"{old['char']}.json").read_text(encoding="utf8"))
        chosen = verified(old, state, (c, rid, float(score)))
        if current[c] not in (published[c], chosen) or chosen["score"] < current[c]["score"]:
            raise ValueError(f"Catalog changed independently for {c}")
        current[c] = chosen
        details.append(dict(char=c, before=old["score"], after=chosen["score"],
                            gain=round(chosen["score"]-old["score"], 2),
                            seconds=chosen["seconds"], points=chosen["points"],
                            route_id=route_id(chosen)))
    if not details:
        return
    publish(current, details, "windows-floor995", TARGET)
    shutil.copyfile(WINDOWS_CATALOG, previous)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("runs/floor995"))
    checkpoint(parser.parse_args().root)
