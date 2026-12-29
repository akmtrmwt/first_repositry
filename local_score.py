"""Independent offline replay of normalized, width-bearing handwriting samples."""
import argparse
import base64
import hashlib
import json
import math
import shutil
from pathlib import Path

import numpy as np
from playwright.sync_api import sync_playwright
from scipy.ndimage import convolve1d

from skeleton import geometry
from verify_reference import RENDER
from draw import GLYPHS
from site_catalog import CHARS, HASH, TIMED_WIDTH


def rounded(x):
    return math.floor(x + .5)


def blur(mask, sigma):
    radius = math.ceil(3*sigma)
    weights = np.exp(-.5*(np.arange(-radius, radius+1)/sigma)**2)
    kernel = (weights.astype(np.float32)/weights.sum()).astype(np.float32)
    for axis in (1, 0):
        mask = convolve1d(mask, kernel, axis=axis, mode="constant", output=np.float32)
    return mask.astype(float)


def overlap(ref, ink, a, b, minimum, factor):
    level = max(minimum, (ref*a).sum()/ref.sum()) * factor
    recall = (ref * np.minimum(1, b/level)).sum()/ref.sum()
    precision = (ink * np.minimum(1, a/level)).sum()/ink.sum()
    return recall, precision, 2*recall*precision/max(1e-12, recall+precision)


def solid_square(mask):
    solid = mask > .7
    size = 0
    while solid.any():
        size += 1
        solid = solid[1:, 1:] & solid[:-1, :-1] & solid[1:, :-1] & solid[:-1, 1:]
    return size


def ink_cap(a, b, fine, ink, coverage, shape):
    def ramp(value):
        return min(1, max(0, value))

    center = np.s_[12:-12, 12:-12]
    extra = ink[center][fine[center] < .15]
    spill = ramp(((extra.mean() if extra.size else 0)-.15)/.12)*ramp((coverage-.24)/.1)
    dense = (b[center] > .7).sum()
    block = ramp((solid_square(b)-max(15, solid_square(a)+4))/11) if dense >= 256 else 0
    growth = ramp(((dense-(a[center] > .7).sum())/104**2-.055)/.1)
    excess = max(spill*ramp((.9-shape)/.15), block, growth)
    return min(max(400, 10000-550*max(0, rounded(coverage*100)-47)), rounded(10000-8400*excess))


def placement(shape, offset, ratio, *, side=None, rules=5):
    # Position and size are quantized before applying the two penalties.
    distance = math.hypot(*(rounded(v*512) for v in offset))/512
    size = (math.floor if ratio < 1 else math.ceil)(ratio*1000)
    if side is not None and 100 < abs(size-1000) < 440:
        gap = abs(size-1000)
        relief = math.floor(min((gap-100)*(.55 if rules == 6 and size > 1000 else .35), (440-gap)/2))
        span = side*1000/179.2
        size = (min(size+relief, math.ceil(span*math.sqrt(2))) if size < 1000
                else max(size-relief, math.floor(span/math.sqrt(2))))
    position_loss = max(0, distance-.02)/.1
    size_loss = max(0, abs(size-1000)/1000-.05)/.26
    def penalty(value):
        squared = value**2
        return squared if side is None else squared*min(1, .25+squared/3)
    weight = .4 + .6*min(1, position_loss/.8)**2 if rules == 6 else 1
    return rounded(shape/(1+weight*penalty(position_loss))/(1+penalty(size_loss)))


def central_gap_factor(path):
    # A gap between the two verticals is part of this glyph.
    mass = path[26:83].sum(axis=0)
    def axis(start, end):
        peak = start + np.argmax(mass[start:end])
        xs = np.arange(peak-5, peak+6)
        w = np.maximum(0, mass[xs]-18)
        return rounded(np.average(xs, weights=w)) if w.sum() else -1
    left, right = axis(35, 63), axis(65, 95)
    if left >= 0 and right-left >= 13:
        excess = path[25:88, left+5:right-4].sum()
        return 1-.45*np.clip((excess-48)/70, 0, 1)
    return 1.0


def score(images, *, details=False, report=None):
    def mask(field):
        pixels = np.array(images[field]["pixels"]).reshape(128, 128)/255
        return np.where(pixels > .08, pixels, 0).astype(np.float32).astype(float)

    # Monthly duel rules 5 and 6 use the fixed-width raster for both masks.
    rules = images.get("duel_rules")
    duel = rules in (5, 6)
    if duel:
        images = dict(images, ink=images["path"])
    ref, ink, path = map(mask, ("ref", "ink", "path"))
    a, b = blur(ref, 3.2), blur(ink, 3.2)
    fine = blur(ref, 1.5)
    recall, precision, f1 = overlap(ref, ink, a, b, .08, .86)
    tight = overlap(ref, ink, fine, blur(ink, 1.5), .12, .88)[2]
    iou = np.minimum(a, b).sum()/np.maximum(a, b).sum()
    ratio = ink.sum()/ref.sum()
    coverage = (ink > .2).sum()/104**2
    limit = max(.52, 2.25*(ref > .2).sum()/104**2)
    fill = max(.15, 1-.85*max(0, coverage-limit)/max(.05, 1-limit))
    excess = max(.06, 1/(1+(1.2*max(0, ratio-1.38))**1.6))
    faint = np.clip((ratio/.48)**.9, .12, 1)

    box = np.array(images["ink"]["bounds"])
    target = np.array(images["ref"]["bounds"])
    target = target*(256-2*256*.15)/max(target)
    offset = (np.array(images["ink"]["origin"])+box/2-128)/256
    scale = math.hypot(*box)/math.hypot(*target)
    small = np.clip((max(box)/256-.04)/.2, .22, 1)
    aspect = (target[0]/target[1])/(box[0]/box[1])
    distortion = max(.55, 1-.26*max(0, max(aspect, 1/aspect)-1.4))
    penalty = excess*fill*small
    area = ((.46*f1+.34*iou+.2*tight)*penalty*faint*distortion)**.94
    side = max(box) if duel else None
    shape = geometry(ref, path, target, np.array(images["path"]["bounds"]), area,
                     report=report, rule6=rules == 6, char=images.get("char"))
    if duel and images.get("char") == "非":
        shape *= central_gap_factor(path)
    raw = math.floor(shape*(1-images["wobble"])*penalty*min(1, ratio/.3)*10000)
    cents = min(9995, raw, ink_cap(a, b, fine, ink, coverage, shape))
    result = dict(score=placement(cents, offset, scale, side=side, rules=rules)/100, recall=rounded(100*recall),
                precision=rounded(100*precision), ink=rounded(100*ratio),
                size=rounded(100*scale), offset=rounded(100*math.hypot(*offset)))
    if report is not None:
        centered = placement(cents, (0, 0), scale, side=side, rules=rules)/100
        # Diagnostic upper bound with the current ink, wobble and placement.
        # Replace only the geometry factor with 1. This never selects a route.
        ideal_raw = math.floor((1-images["wobble"])*penalty*min(1, ratio/.3)*10000)
        ideal_cap = ink_cap(a, b, fine, ink, coverage, 1)
        report["perfect_geometry"] = placement(min(9995, ideal_raw, ideal_cap), offset, scale, side=side, rules=rules)/100
        report.update(wobble_loss=100*shape*images["wobble"],
                      ink_and_rounding_loss=100*shape*(1-images["wobble"])-cents/100,
                      size_loss=cents/100-centered, offset_loss=centered-result["score"])
    if details:
        result.update(area=float(area), geometry=float(shape))
    return result


def renderer(browser, font):
    page = browser.new_page(offline=True)
    js = Path(__file__).with_name("raster.js").read_text(encoding="utf8")
    raw = font.read_bytes()
    # The site's subset has no 鬱. Avoid silently measuring a system fallback.
    subset = hashlib.sha256(raw).hexdigest() == HASH
    page.evaluate("""async data => {
        const face = new FontFace("Bimoji Klee","url(data:font/woff2;base64,"+data+")",
                                  {weight:"600"});
        document.fonts.add(await face.load());
    }""", base64.b64encode(raw).decode())
    return page.evaluate_handle("""({subset, chars}) => {""" + RENDER + """
        const paint = (""" + js + """);
        return data => {
            if (subset && (!data.char || data.char.length !== 1 || !chars.includes(data.char)))
                throw Error(data.char + ' requires a different font');
            if (data.mode === 'timed' && !subset) throw Error('timed requires the site font');
            return paint(data);
        };
    }""", dict(subset=subset, chars=CHARS))


def base_width(char):
    # Use the model character's stroke count, independent of pen lifts in a trial.
    count = len(GLYPHS[char])
    return .021 if count >= 22 else .025 if count >= 16 else .029 if count >= 11 else .033


def mouse_widths(stroke, base=.033):
    """Reconstruct mouse widths for retained samples (time in milliseconds)."""
    def brush(velocity):
        return base * (1.22 - .52*min(1, velocity/.0028))

    width = brush(.0005)*.94
    velocity = 0
    result = []
    for i, point in enumerate(stroke):
        if i:
            prev = stroke[i-1]
            dt = max(1, point["t"]-prev["t"])
            distance = math.hypot(point["x"]-prev["x"], point["y"]-prev["y"])
            velocity = .65*velocity + .35*distance/dt
            width = .45*width + .55*brush(velocity)
        if i >= 2 and i == len(stroke)-1:
            width *= .8
        result.append(dict(point, width=width))
    return result


def replay(handle, received, rebuild=False, *, details=False):
    timed = received.get("mode") == "timed"
    if received.get("legacy") or received.get("mode") not in ("full", "timed"):
        raise ValueError("現行の full と timed のみ対応")
    if timed and (len(received["char"]) != 1 or received["char"] not in CHARS):
        raise ValueError("配布フォントの対象外です")
    if not any(received["strokes"]):
        return dict.fromkeys(("score", "recall", "precision", "ink", "size", "offset"), 0)
    if rebuild:
        if not timed and received["char"] not in GLYPHS:
            raise ValueError("この文字のマウス線幅は未対応です")
        width = TIMED_WIDTH if timed else base_width(received["char"])
        received = dict(received, strokes=[mouse_widths(s, width) for s in received["strokes"]])
    return score(handle.evaluate("(render, input) => render(input)", received), details=details)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("font", type=Path)
    parser.add_argument("files", type=Path, nargs="+")
    parser.add_argument("--rebuild", action="store_true", help="座標と時刻からマウス線幅を復元")
    args = parser.parse_args()
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        handle = renderer(browser, args.font)
        for path in args.files:
            data = json.loads(path.read_text(encoding="utf8"))
            result = replay(handle, data.get("received", data), args.rebuild)
            if "expected" not in data:
                print(path.stem, result, flush=True)
                continue
            expected = data["expected"]
            diff = abs(rounded(100*result["score"])-rounded(100*expected["score"]))
            errors.append(diff)
            print(path.stem, expected["score"], result, f"diff={diff/100:.2f}", flush=True)
        browser.close()
    if not errors:
        return
    print(f"n={len(errors)} max={max(errors)/100:.2f} MAE={np.mean(errors)/100:.4f}")
    if max(errors) > 1:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
