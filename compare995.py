"""Explain Windows scores against the fixed 99.50 threshold, before a pass."""
import argparse
import csv
import multiprocessing
from pathlib import Path

import numpy as np

import joint_routes as j
from site_catalog import DUEL_SPEED, load, route_id
from site_routes import measure
from skeleton import features
from windows_routes import uses_custom_model


def shape_stats(points):
    # The orientation features are the cosine and sine of twice the angle,
    # scaled by local anisotropy. Ignore weak directions at junctions.
    u, v = points[:, 2], points[:, 3]
    strong = np.hypot(u, v) >= .65
    diagonal = strong & (np.abs(v) > np.abs(u))
    return len(points), int(strong.sum()), int(diagonal.sum())


def report(row):
    c = row["char"]
    ref = j.models[c]
    h = j.bind(j.render, c, ref)
    try:
        metrics = {}
        result = measure(h, c, row["paths"], speed=DUEL_SPEED, report=metrics)
        if row["score"] != result["score"]:
            raise ValueError(f"replay score mismatch for {c}")
        points = features(np.asarray(ref["pixels"]).reshape(128, 128)/255)
        return record(row, shape_stats(points), metrics)
    finally:
        h.dispose()


def record(row, counts, metrics):
    size, strong, diagonal = counts
    return dict(char=row["char"], score=row["score"], route_id=route_id(row),
                seconds=row["seconds"], points=row["points"], skeleton=size,
                oriented=strong, diagonal=diagonal,
                **{k: round(float(metrics[k]), 6) for k in
                   ("layout", "agreement", "direction_loss", "mass_loss",
                    "worst_cell_loss", "size_loss", "offset_loss", "wobble_loss")})


def write(path, records):
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(records[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("catalog", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--refs", type=Path, default=Path("runs/windows/refs.zip"))
    p.add_argument("--font", type=Path, default=Path("runs/model.woff2"))
    args = p.parse_args()
    rows = [r for r in load(args.catalog).values() if not uses_custom_model(r)]
    with multiprocessing.Pool(4, initializer=j.init, initargs=(args.font, args.refs)) as pool:
        write(args.output, pool.map(report, rows))
