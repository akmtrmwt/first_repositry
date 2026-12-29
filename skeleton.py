"""Compare normalized 128px glyphs by centerline geometry."""
import math

import numpy as np
from scipy.ndimage import correlate
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree


def thin(mask):
    """Zhang-Suen thinning, alternating the two deletion rules."""
    ink = mask >= .45
    ink[[0, -1], :] = ink[:, [0, -1]] = False
    while True:
        count = ink.sum()
        for second in (False, True):
            padded = np.pad(ink, 1)
            neighbors = [padded[1+dy:129+dy, 1+dx:129+dx] for dy, dx in
                         [(-1,0), (-1,1), (0,1), (1,1), (1,0), (1,-1), (0,-1), (-1,-1)]]
            n, e, s, w = neighbors[::2]
            keep = n & w & (e | s) if second else s & e & (n | w)
            degree = sum(neighbors)
            transitions = sum(p & ~neighbors[i-1] for i, p in enumerate(neighbors))
            ink &= keep | (degree < 2) | (degree > 6) | (transitions != 1)
        if count == ink.sum():
            return ink


def features(mask):
    pixels = thin(mask)
    y, x = np.nonzero(pixels)
    dy, dx = np.mgrid[-5:6, -5:6]
    disk = dx*dx + dy*dy <= 25

    def moment(kernel):
        return correlate(pixels.astype(float), kernel*disk, mode="constant")[pixels]

    xx, yy, xy = moment(dx*dx), moment(dy*dy), moment(dx*dy)
    total = np.maximum(xx+yy, 1)
    u, v = (xx-yy)/total, 2*xy/total
    weight = (1+.28*v*v)*np.minimum(1, 140/total)
    return np.column_stack((x-64, y-64, u, v, weight))


def compare_points(a, b):
    scale = np.array([1, 1, 5, 5])
    distance = cKDTree(b[:, :4]*scale).query(a[:, :4]*scale)[0]
    error = np.minimum(distance**2, 400)
    values = [1/(1+error/94), np.clip((error-72)/90, 0, 1), np.clip((error-170)/100, 0, 1)]
    return np.average(values, weights=a[:, 4], axis=1)


def crossings(mask):
    counts = []
    for axis in (0, 1):
        runs = np.diff((mask > .4).astype(int), axis=axis) == 1
        counts.extend(runs.sum(axis=axis).reshape(8, 16).sum(axis=1))
    return np.array(counts)


def bars(points):
    groups = []
    for x, y, u, _, _ in points:
        if u < .6:
            continue
        height = y + .06*x
        for line in groups:
            if abs(line[0]-height) < 6:
                line[1] += 1
                line[0] += (height-line[0])/line[1]
                line[2], line[3] = min(x, line[2]), max(x, line[3])
                break
        else:
            groups.append([height, 1, x, x])
    return sorted((h, r-l) for h, n, l, r in groups if r-l >= 30 and n > .45*(r-l))


def bar_loss(a, b):
    def nearest(line, lines):
        return min((v for v in lines if abs(v[0]-line[0]) < 10),
                   key=lambda v: abs(v[0]-line[0]), default=None)

    left, right = bars(a), bars(b)
    penalty = 0
    for first, second in zip(left, left[1:]):
        p, q = nearest(first, right), nearest(second, right)
        if not p or not q or nearest(p, left) != first or nearest(q, left) != second:
            continue
        d1, d2 = first[1]-second[1], p[1]-q[1]
        if d1*d2 < 0:
            penalty = max(penalty, .025*(min(abs(d1), abs(d2))-4))
    return min(.28, penalty)


def grid(points):
    """Bilinear accumulation of direction and length in 4 by 4 cells."""
    centers = np.indices((4, 4))[::-1].reshape(2, -1).T
    delta = centers[:, None, :] - (points[:, :2]/26 + 1.5)
    weights = np.maximum(0, 1-abs(delta)).prod(axis=2)*points[:, 4]
    return weights @ np.column_stack((points[:, 2:4], np.ones(len(points))))


def component_count(mask, radius):
    """Count groups of at least 32 ink pixels connected within a Euclidean radius."""
    points = np.argwhere(mask >= .45)
    if len(points) < 32:
        return 0
    pairs = cKDTree(points).query_pairs(radius, output_type="ndarray")
    edges = coo_matrix((np.ones(len(pairs), dtype=bool), pairs.T),
                       shape=(len(points), len(points)))
    _, labels = connected_components(edges, directed=False)
    return int(np.count_nonzero(np.bincount(labels) >= 32))


def fragmentation_loss(ref, path, quality):
    if quality <= .55:
        return 0
    reference = component_count(ref, 2)
    extra = component_count(path, 2) - reference
    if extra <= 0:
        return 0
    # The second comparison also uses the radius-2 reference count.
    persistent = max(0, component_count(path, 3) - reference)
    return min(.14, .035*(extra + persistent), .6*(quality - .55))


def area_loss(quality, area, length):
    """Rule 6 discounts high geometry scores when the raster match is weak."""
    return np.clip((length-320)/170, 0, 1)*max(0, quality-.9)*min(.65, 5*max(0, .92-area))


def geometry(ref, path, ref_box, path_box, area, *, report=None, rule6=False, char=None):
    a, b = features(ref), features(path)
    if not len(a) or not 0 < len(b) <= 2400:
        return 0
    ratio = lambda box: np.maximum(.14, box/max(box))
    stretch = ratio(ref_box) / ratio(path_box)
    b[:, :2] *= stretch.clip(1/1.28, 1.28)
    aspect = abs(math.log(stretch[0]/stretch[1]))
    quality, gaps, remote = np.array([compare_points(a, b), compare_points(b, a)]).T
    similarity = .65*min(quality) + .35*max(quality)
    missing = np.ptp(gaps) + .22*min(gaps)
    distant = min(.22, .022*max(0, np.ptp(remote)/(1+min(remote)/5)-3))
    la, lb = a[:, 4].sum(), b[:, 4].sum()
    length = abs(math.log(lb/la))
    ra, rb = crossings(ref), crossings(path)
    changes = abs(ra-rb).sum()/max(1, np.maximum(ra, rb).sum())
    shape = max(0, similarity - .9*missing - min(.45, .32*max(0, aspect-.05))
                - min(.2, .124*max(0, length-.11)) - .73*max(0, changes-.11))

    ga, gb = grid(a), grid(b)
    mass = np.minimum(ga[:, 2], gb[:, 2])
    mean = lambda g: g[:, :2]/np.maximum(1e-15, g[:, 2:])
    delta = np.linalg.norm(mean(ga)-mean(gb), axis=1)*np.minimum(1, mass/18)
    local = min(.16, .42*max(0, delta.max()-.6))
    bars_penalty = bar_loss(a, b)
    penalty = max(bars_penalty, np.clip((la-320)/170, 0, 1)*local)
    mixed = (.89*shape+.11*area)*(1-distant)-penalty
    if mixed > .75:
        mixed = .75+.0999*(1-math.exp(-6*(mixed-.75)))
    strict = min(area, shape-2*max(gaps)-max(0, changes-.14)-distant-penalty)

    diff = ga/la-gb/lb
    layout = (1-.28*abs(diff[:, 2]).sum()-.31*np.linalg.norm(diff[:, :2], axis=1).sum()
              -.8*max(0, length-.11)-.36*max(0, aspect-.12)-max(0, changes-.12)
              -bars_penalty-distant)
    agreement = .69+.31*similarity-.85*missing-.4*penalty-distant
    quality = max(.11*area, mixed, strict, min(layout, agreement))
    adjusted = quality
    if rule6:
        if char == "丸":
            x, y, u, v = b[:, :4].T
            hook = (x > 6) & (x < 34) & (y > -15) & (y < 28) & (u < -.3)
            adjusted -= .09*min(1, hook.sum()/16)*max(0, 1-(abs(v[hook]) < .45).sum()/15)
        if char == "糸" and similarity < .9:
            xs = b[b[:, 1] > 21, 0]
            skew = abs(xs.max(initial=0) + xs.min(initial=0))
            adjusted -= min(1, (.9-similarity)/.08)*min(.06, .005*max(0, skew-4))
        adjusted -= area_loss(adjusted, area, la)
    split = fragmentation_loss(ref, path, adjusted)
    if report is not None:
        distribution = .28*abs(diff[:, 2])
        direction = .31*np.linalg.norm(diff[:, :2], axis=1)
        worst = int(np.argmax(distribution + direction))
        report.update(branch="layout" if quality == layout else
                      "agreement" if quality == agreement else "other",
                      layout=100*layout, agreement=100*agreement,
                      mass_loss=100*distribution.sum(), direction_loss=100*direction.sum(),
                      length_loss=80*max(0, length-.11),
                      aspect_loss=36*max(0, aspect-.12),
                      crossing_loss=100*max(0, changes-.12),
                      bar_loss=100*bars_penalty, distant_loss=100*distant,
                      worst_row=1+worst//4, worst_col=1+worst%4,
                      worst_cell_loss=100*(distribution[worst]+direction[worst]),
                      rule6_loss=100*(quality-adjusted), split_loss=100*split)
    return adjusted - split
