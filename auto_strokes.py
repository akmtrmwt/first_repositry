"""Extract folded-stroke guides directly from normalized Windows reference ink."""
import numpy as np

from site_routes import chains, reduce_line


def extract(ref, *, max_slope=.22):
    mask = np.asarray(ref["pixels"]).reshape(128, 128) / 255
    lines = [np.asarray(line, dtype=float) for line in chains(mask)]
    guides = []
    for i, line in enumerate(lines):
        points = line.copy()
        points[1:-1] = (line[:-2] + 2*line[1:-1] + line[2:])/4
        guide = np.asarray(reduce_line(points, 1.05))
        if len(guide) == 2 and np.linalg.norm(guide[0]-guide[-1]) < 2:
            continue

        # A junction should stay on the other stroke. Extend free ends along
        # the local tangent to compensate for the lost caps after thinning.
        if not np.array_equal(line[0], line[-1]):
            for end, near in [(0, min(6, len(line)-1)), (-1, -min(7, len(line)))]:
                if any(np.min(np.linalg.norm(other-line[end], axis=1)) <= 3
                       for j, other in enumerate(lines) if j != i):
                    continue
                tangent = line[end]-line[near]
                guide[end] += 2.5*tangent/max(1, np.linalg.norm(tangent))

        # Only nearly straight horizontal runs can be folded by a y-offset.
        # The range test prevents doubling back on hooks and closed boxes.
        width, height = np.ptp(guide, axis=0)
        horizontal = width >= 18 and height < width*max_slope
        axis = int(height > width)
        if guide[-1, axis] < guide[0, axis]:
            guide = guide[::-1]
        guides.append((guide.tolist(), bool(horizontal)))
    return guides
