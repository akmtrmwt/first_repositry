"""Refine the hand-traced outlines of 鬱 and 議 against full local scores."""
import argparse
import copy
import json
import math
import random
import shutil
from pathlib import Path

from playwright.sync_api import sync_playwright

from draw import DENSE
from fit_ta import evaluate
from local_score import renderer


def search(handle, char, rounds):
    rng = random.Random(7)
    base = DENSE[char]
    speeds = [300]*len(base)

    def merit(paths):
        result = evaluate(handle, paths, speeds, char)
        if result["seconds"] > 8.2:
            return -1
        return result["score"] + 10*result["area"]

    best = base
    high = merit(best)
    print("start", high, flush=True)
    for i in range(rounds):
        trial = copy.deepcopy(best)
        j = rng.randrange(len(base))
        k = rng.randrange(len(base[j]))
        trial[j][k][rng.randrange(2)] += rng.gauss(0, .42)
        trial[j][k] = [round(v, 2) for v in trial[j][k]]
        if math.dist(trial[j][k], base[j][k]) > 1.5:
            continue
        value = merit(trial)
        if value > high:
            best, high = trial, value
            print(i, high, flush=True)
    return best


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("char", choices=DENSE)
    parser.add_argument("font", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--rounds", type=int, default=120)
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        route = search(renderer(browser, args.font), args.char, args.rounds)
        args.output.write_text(json.dumps({args.char: route}, ensure_ascii=False)+"\n")
        browser.close()
