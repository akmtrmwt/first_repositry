"""採点せずに「木」のお手本と推定インクの差からマウス経路を決める。"""
import argparse
import base64
import json
import shutil
from pathlib import Path

import numpy as np
from playwright.sync_api import sync_playwright
from scipy.ndimage import gaussian_filter
from scipy.optimize import minimize

from verify_reference import RENDER

# 用紙に対する百分率。横、縦、右払いは幅を調整するため往復する。
SEED = [
    [(22, 37.8), (25, 38.25), (38, 37.65), (65, 36.1), (73.6, 35.4),
     (75.9, 36.7), (70, 36.45), (43, 38.05), (26, 38.85), (23.5, 38.7)],
    [(46.5, 17), (47.8, 19.3), (47.8, 76), (47.45, 81.4),
     (48.95, 83.1), (48.95, 18.5), (47.5, 17.5)],
    [(47, 38.25), (44.2, 43.6), (40, 49.55), (36.8, 53.7), (32, 59.15),
     (27, 64.1), (21, 69.3), (16.65, 72.35)],
    [(49.5, 38.5), (55, 46.1), (61, 52.3), (66, 57.1), (72, 62.1), (79.8, 67.45),
     (83.1, 68.7), (80, 68.8), (73, 63.7), (66, 57.75), (60, 51.8), (54, 45)],
]


def reference(font):
    script = """async data => {
        const face = new FontFace("Bimoji Klee", "url(data:font/woff2;base64,"+data+")",
                                  {weight:"600"});
        document.fonts.add(await face.load());
    """ + RENDER + """
        return Array.from(render("木", '"Bimoji Klee"', 104).pixels);
    }"""
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        page = browser.new_page(offline=True)
        alpha = page.evaluate(script, base64.b64encode(font.read_bytes()).decode())
        browser.close()
    return np.array(alpha).reshape(128, 128) / 255


def region(start, end):
    # 128pxの中央104pxが用紙の70%に相当。線分の周囲7pxだけを更新する。
    lo = ((np.minimum(start, end) - 50) * 104 / 70).astype(int) + 57
    hi = ((np.maximum(start, end) - 50) * 104 / 70).astype(int) + 71
    return np.s_[lo[1]:hi[1], lo[0]:hi[0]]


def fit(target):
    initial = np.concatenate(SEED)
    split = np.cumsum(list(map(len, SEED)))[:-1]
    segments = [i for i in range(len(initial)-1) if i+1 not in split]
    y, x = (np.mgrid[:128, :128] - 63.5) * 70 / 104 + 50

    def loss(flat):
        points = flat.reshape(-1, 2)
        ink = np.zeros_like(x)
        samples = []
        for i in segments:
            a, b = points[i:i+2]
            area = region(a, b)
            dx, dy = x[area]-a[0], y[area]-a[1]
            u, v = b - a
            t = np.clip((dx*u + dy*v) / max(1e-6, u*u+v*v), 0, 1)
            rx, ry = dx-t*u, dy-t*v
            radius = np.maximum(1e-5, np.hypot(rx, ry))
            # 線幅を用紙の3.8%と近似。重なる部分は最大濃度を使う。
            mask = np.clip(.5 + (1.9-radius), 0, 1)
            ink[area] = np.maximum(ink[area], mask)
            samples.append((area, t, rx/radius, ry/radius, mask))

        error = ink - target
        gradient = 2*gaussian_filter(error, 2.7) + .15*error
        value = .5*(error*gradient).sum() + .4*((points-initial)**2).sum()
        # 輪郭の残差を、線分上の投影位置に応じて両端に分配する。
        update = .8*(points-initial)
        for i, (area, t, nx, ny, mask) in zip(segments, samples):
            weight = gradient[area] * ((mask == ink[area]) & (mask > 0) & (mask < 1))
            for j, normal in enumerate((nx, ny)):
                update[i, j] += (weight*normal*(1-t)).sum()
                update[i+1, j] += (weight*normal*t).sum()
        return value, update.ravel()

    start = initial.ravel()
    result = minimize(loss, start, jac=True, method="L-BFGS-B",
                      bounds=[(v-.75, v+.75) for v in start], options={"maxiter": 40})
    if not np.isfinite(result.fun) or result.fun >= loss(start)[0]:
        raise RuntimeError("経路を改善できませんでした")
    return [line.tolist() for line in np.split(result.x.reshape(-1, 2).round(2), split)]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("font", type=Path, help="木を収録した Klee One SemiBold の WOFF2")
    print(json.dumps(fit(reference(parser.parse_args().font))))
