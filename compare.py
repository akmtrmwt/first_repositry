"""「木」の外接枠を揃え、各画の中心線のずれを用紙幅の百分率で測る。"""
import argparse
import csv
import sys

import numpy as np
from PIL import Image


def coordinates(path):
    with Image.open(path) as image:
        rgba = np.asarray(image.convert("RGBA"))
    # 罫線、赤い目印、透明部分を除外
    y, x = np.where((rgba[:, :, :3].max(axis=2) < 90) & (rgba[:, :, 3] >= 128))
    if not len(x) or min(np.ptp(x), np.ptp(y)) < 20:
        raise ValueError(f"文字の範囲を検出できません: {path}")
    factor = 70 / max(np.ptp(x), np.ptp(y))
    return tuple((axis - (axis.min() + axis.max()) / 2) * factor + 50 for axis in (x, y))


def sections(x, y):
    # 交点を避けて各画を横断する
    for pos in (25, 30, 35, 40, 55, 60, 65, 70, 75):
        near = abs(x - pos) < .6
        yield "横", pos, y[near & (y > 31) & (y < 43)]
        yield "左払い" if pos < 50 else "右払い", pos, y[near & (y > 43)]
    for pos in (22, 30, 57, 65, 75):
        yield "縦", pos, x[(abs(y - pos) < .6) & (abs(x - 49) < 5)]


def differences(reference, sample):
    for (stroke, pos, target), (_, _, actual) in zip(sections(*reference), sections(*sample)):
        if not len(target) or not len(actual):
            raise ValueError(f"{stroke}の断面を検出できません: {pos}")
        yield stroke, pos, round(float(actual.mean() - target.mean()), 3)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference")
    parser.add_argument("sample")
    args = parser.parse_args()
    writer = csv.writer(sys.stdout)
    writer.writerow(("stroke", "position", "delta"))
    writer.writerows(differences(coordinates(args.reference), coordinates(args.sample)))
