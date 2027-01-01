"""Fit KanjiVG strokes in writing order to the Windows centerline, offline only."""
from xml.etree import ElementTree

import numpy as np
from scipy.spatial import cKDTree
from svgpathtools import parse_path

from site_routes import reduce_line


def guide(archive, char):
    svg = archive.read(f"{archive.namelist()[0]}kanji/{ord(char):05x}.svg")
    root = ElementTree.fromstring(svg)
    paths = []
    for node in root.findall(".//{*}path"):
        curve = parse_path(node.attrib["d"])
        line = [curve.point(t) for t in np.linspace(0, 1, max(4, int(curve.length()/2)+1))]
        paths.append(np.array([[v.real, v.imag] for v in line]))
    return paths


def align(paths, model):
    # Preserve pen lifts and direction. Pull nearby parts of the guide together
    # so bends do not change into sharp zigzags near a crossing.
    segments = []
    for line in model:
        for a, b in zip(line, line[1:]):
            segments.extend(np.linspace(a, b, max(2, int(np.linalg.norm(np.subtract(b, a))*2))))
    ref = np.array(segments)
    tree = cKDTree(ref)
    xy = np.vstack(paths)
    xy = (xy-xy.min(0))/np.maximum(np.ptp(xy, axis=0), 1)*np.ptp(ref, axis=0)+ref.min(0)
    for radius in (12, 8, 5, 3, 2):
        distance, nearest = tree.query(xy)
        shifts = ref[nearest]-xy
        dist, idx = cKDTree(xy).query(xy, min(len(xy), 24))
        weights = np.exp(-.5*(dist/radius)**2)
        xy += .85*(weights[:, :, None]*shifts[idx]).sum(1)/weights.sum(1)[:, None]
    result = []
    for line in np.split(xy, np.cumsum(list(map(len, paths)))[:-1]):
        simple = np.asarray(reduce_line(line, .85))
        result.append(simple.round(3).tolist())
    return result


def refine(lines, model):
    """Snap a stroke to a matching whole centerline only when endpoints agree."""
    from scipy.optimize import linear_sum_assignment

    costs = []
    oriented = []
    for stroke in lines:
        start, end = np.array(stroke)[[0, -1]]
        row, paths = [], []
        for candidate in model:
            forward = np.linalg.norm(start-candidate[0])+np.linalg.norm(end-candidate[-1])
            reverse = np.linalg.norm(start-candidate[-1])+np.linalg.norm(end-candidate[0])
            path = candidate if forward <= reverse else candidate[::-1]
            row.append(min(forward, reverse))
            paths.append(path)
        costs.append(row)
        oriented.append(paths)
    result = lines.copy()
    for i, j in zip(*linear_sum_assignment(costs)):
        if costs[i][j] < 17:
            result[i] = oriented[i][j]
    return result
