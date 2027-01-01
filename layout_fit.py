"""Propose small layout edits offline. Verify each winner with the Windows renderer."""
import argparse
import base64
import ctypes as ct
import json
import math
import multiprocessing
import shutil
from pathlib import Path

import numpy as np

import joint_routes as j
from local_score import blur
from auto_pass import check
from optimize_ki import GAP, SIDE, samples
from site_catalog import DUEL_SPEED, MAX_DUEL_STROKES, WINDOWS_CATALOG, load, route_id, validate
from skeleton import compare_points, features, grid


fine_fit = None
skeleton_fit = None


def init(library, custom, fine_brush=False, normal_brush=False):
    global fine_fit, skeleton_fit
    global fit, center_fit, cell_fit, projection_fit, mixed_fit, recover_fit, stamps
    j.init(Path("runs/model.woff2"), Path("runs/windows/refs.zip"))
    j.models["氏"] = json.loads(custom.read_text(encoding="utf8"))
    native = ct.CDLL(str(library.resolve()))
    fit = native.fit_candidates
    fit.restype = ct.c_double
    fit.argtypes = ([ct.c_int] + [ct.c_void_p]*7 +
                    [ct.c_int, ct.c_int, ct.c_double, ct.c_void_p, ct.c_int])
    center_fit = getattr(native, "fit_center", None)
    cell_fit = getattr(native, "fit_worst_cell", None)
    projection_fit = getattr(native, "fit_projection", None)
    recover_fit = getattr(native, "fit_recover", None)
    mixed_fit = getattr(native, "fit_mixed_projection", None)
    skeleton_fit = getattr(native, "fit_skeleton", None)
    for fn in (skeleton_fit, center_fit, cell_fit, projection_fit, mixed_fit, recover_fit):
        if fn is not None:
            fn.restype = fit.restype
            fn.argtypes = fit.argtypes
    fine_fit = native.fit_fine if fine_brush else None
    if normal_brush:
        fine_fit = native.fit_normal
    if fine_fit is not None:
        fine_fit.restype = fit.restype
        fine_fit.argtypes = fit.argtypes + [ct.c_int]*4
    stamps = brush_atlas(j.render, 128 if fine_fit is not None else 32)


def brush_atlas(render, n):
    """Chromium stamps at n fractional offsets per pixel in both directions."""
    if n not in (32, 128):
        raise ValueError("Unsupported brush resolution")
    # Encode 1024 stamps at a time to stay within the JS argument limit.
    blocks = render.evaluate("""(_, n) => {
        const rows=1024/n, blocks=[];
        const c=new OffscreenCanvas(10*n,10*rows).getContext('2d');
        for(let start=0;start<n;start+=rows){
            c.clearRect(0,0,10*n,10*rows);
            for(let y=0;y<rows;y++) for(let x=0;x<n;x++){
                c.beginPath();
                c.arc(10*x+4+x/n,10*y+4+(start+y)/n,3.712,0,2*Math.PI);
                c.fill();
            }
            const a=c.getImageData(0,0,10*n,10*rows).data;
            const alpha=new Uint8Array(102400).map((v,i)=>a[4*i+3]);
            blocks.push(btoa(String.fromCharCode(...alpha)));
        }
        return blocks;
    }""", n)
    raw = b"".join(base64.b64decode(block, validate=True) for block in blocks)
    atlas = np.frombuffer(raw, dtype=np.uint8).reshape(n, 10, n, 10)
    return atlas.transpose(0, 2, 1, 3).copy()


def area_gradient(ref, image):
    """First-order change in rule 6 overlap at each normalized pixel."""
    a, b = [np.where(m > 20, m/255, 0) for m in (ref, image)]
    gradient = np.zeros_like(a)
    mix = 0.
    for sigma, floor, scale, weight in ((3.2, .08, .86, .46), (1.5, .12, .88, .2)):
        x, y = blur(a, sigma), blur(b, sigma)
        level = max(floor, (a*x).sum()/a.sum())*scale
        recall = (a*np.minimum(1, y/level)).sum()/a.sum()
        precision = (b*np.minimum(1, x/level)).sum()/b.sum()
        dr = blur(a*(y < level), sigma)/(level*a.sum())
        dp = (np.minimum(1, x/level)-precision)/b.sum()
        total = max(1e-12, recall+precision)
        mix += weight*2*recall*precision/total
        gradient += weight*2*(precision**2*dr+recall**2*dp)/total**2
        if sigma == 3.2:
            union = np.maximum(x, y).sum()
            iou = np.minimum(x, y).sum()/union
            mix += .34*iou
            gradient += .34*blur((y < x)-iou*(y > x), sigma)/union
    return mix**.94, gradient*(.94*max(mix, .01)**(-.06)/255)


def render_path(handle, data):
    """Transfer the mouse samples as one JSON value, like rank_candidates."""
    payload = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return handle.evaluate("""(render,text)=>{
        const data=JSON.parse(text);
        for(const line of data.strokes) for(const p of line) p.width=.029;
        const z=render({...data,pathOnly:true}).path;
        z.pixels=btoa(String.fromCharCode(...z.pixels));
        return z;
    }""", payload)


def propose(handle, row, seed, steps, goal, paired, *, center=False, cell=False, project=False, mixed=False,
            skeleton=False, guide_pixels=None):
    validate(row)
    char = row["char"]
    data = samples(row["paths"], DUEL_SPEED, char=char)
    out = render_path(handle, data)
    ref = j.models[char]
    a, b = np.array(ref["bounds"]), np.array(out["bounds"])
    stretch = np.clip(np.maximum(.14, a/a.max())/np.maximum(.14, b/b.max()), 1/1.28, 1.28)
    args = np.array([*stretch, *out["origin"], *b], dtype=np.float64)
    pixels = np.frombuffer(base64.b64decode(out["pixels"]), dtype=np.uint8)
    target = np.ascontiguousarray(ref["pixels"], dtype=np.uint8).reshape(128, 128)
    f = features(target/255)
    hist = np.ascontiguousarray(grid(f)/f[:, 4].sum(), dtype=np.float64)
    lengths = np.array(list(map(len, row["paths"])), dtype=np.intc)
    points = np.concatenate(row["paths"]).astype(np.float64)
    if (np.any(args[2:4] < 0) or np.any(args[2:4] + b > 256) or np.any(b <= 0) or
            pixels.size != 128**2 or args.size != 6 or hist.size != 48 or
            points.shape != (lengths.sum(), 2) or not 1 <= len(lengths) <= 80 or
            lengths.min() < 2 or DUEL_SPEED != 570):
        raise ValueError(f"Invalid native input for {char}")
    # The radius-five moment calculation assumes the normalizer's blank border.
    mask = pixels.reshape(128, 128)
    if (mask[:6].max() >= 115 or mask[-6:].max() >= 115 or
            mask[:, :6].max() >= 115 or mask[:, -6:].max() >= 115):
        raise ValueError("Missing normalization margin")
    overlap, gradient = area_gradient(target, mask)
    weight = np.clip((f[:, 4].sum()-320)/170, 0, 1)
    current = features(mask/255)
    current[:, :2] *= stretch
    qa, ga, _ = compare_points(f, current)
    qb, gb, _ = compare_points(current, f)
    disagreement = (.31*(1-.65*min(qa, qb)-.35*max(qa, qb)) +
                    .85*(abs(ga-gb)+.22*min(ga, gb)))
    args = np.r_[args, overlap, weight, gradient.ravel(), len(f), disagreement, f.ravel()]
    variants = 4 if paired else 1
    points = np.tile(points, (variants, 1))
    stats = np.zeros(4)
    search = center_fit if center else cell_fit if cell else fit
    if project:
        search = (mixed_fit if mixed else projection_fit) if cell else recover_fit
    extra = ()
    if fine_fit is not None:
        if stamps.shape != (128, 128, 10, 10):
            raise ValueError("Missing high resolution brush")
        search = fine_fit
        extra = (center and not project, cell and not center, project, project and mixed)
    if skeleton:
        if paired or fine_fit is None or skeleton_fit is None:
            raise ValueError("Skeleton restarts need a rebuilt library, fine brush and one proposal")
        # Override only the intermediate thinning objective. Agreement, layout
        # and the final score always use the unmodified reference.
        if guide_pixels is not None:
            if guide_pixels.shape != (128, 128) or guide_pixels.dtype != np.uint8:
                raise ValueError("Expected a 128 by 128 uint8 guide")
            target = np.ascontiguousarray(guide_pixels)
        search = skeleton_fit
        extra = ()
    if search is None:
        raise ValueError("Rebuild layout_fit.cpp for this search mode")
    buffers = (lengths, points, pixels, target, stamps, args, hist)
    search(len(lengths), *(z.ctypes.data for z in buffers), seed, steps, goal, stats.ctypes.data, variants, *extra)
    return [[line.tolist() for line in np.split(proposal, lengths.cumsum()[:-1])]
            for proposal in np.split(points, variants)]


def subdivide(line):
    """Expose interpolated mouse positions as independently movable controls."""
    result = [line[0]]
    for a, b in zip(line, line[1:]):
        n = max(1, math.ceil(math.dist(a, b)*SIDE/100/GAP))
        for i in range(1, n):
            result.append([u+(v-u)*i/n for u, v in zip(a, b)])
        result.append(b)
    return result


# Send the nested candidate coordinates in one JSON string. Playwright's
# general-purpose serializer otherwise wraps each point and scalar separately.
_SEARCH_JSON = "(render, text) => JSON.stringify((" + j.SEARCH + "\n)(render, JSON.parse(text)))"


def rank_candidates(handle, params):
    payload = json.dumps(params, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return json.loads(handle.evaluate(_SEARCH_JSON, payload))


def refine_scale(handle, row, seed, steps, goal, loss, dense=False, *, wide=False, affine=False):
    """Restart from alternative raster sizes and retain only replayed improvements."""
    char = row["char"]
    best = source = row
    params = dict(char=char, speed=DUEL_SPEED, variant=seed, cells=True, timed=True,
                  budget=True, pointLimit=500, strokeLimit=MAX_DUEL_STROKES,
                  reuseCanvas=True, limit=9, plateau=True, goal=goal/100+.00005)
    if source["points"] > 460:
        reduced = rank_candidates(handle, dict(params, paths=source["paths"],
                                               compact=True, deepCompact=True))
        trial = check(handle, char, reduced["paths"])
        if trial and trial["score"] > best["score"]:
            best = trial
        if trial and trial["score"] > row["score"]-.13 and trial["points"] < row["points"]:
            source = trial
    if best["score"] >= goal:
        return best
    mode = "affine" if affine else "wide" if wide else True
    seeds = rank_candidates(handle, dict(params, paths=source["paths"], scaleSeeds=mode))
    for lines in seeds:
        current = check(handle, char, lines)
        if not current or current["score"] < 96.6:
            continue
        if current["score"] > best["score"]:
            best = current
        if dense:
            expanded = check(handle, char, [subdivide(line) for line in current["paths"]])
            if expanded and expanded["score"] >= current["score"]-.01:
                current = expanded
                if current["score"] > best["score"]:
                    best = current
        for k in range(21):
            if best["score"] >= goal:
                return best
            if (k >= 8 and current["score"] < 99.25) or (k >= 12 and current["score"] < 99.44):
                break
            variant = seed + 17327*k
            choices = propose(handle, current, variant, steps, loss, k % 3 != 0, center=k < 2)
            if all(p == current["paths"] for p in choices):
                continue
            paths = rank_candidates(handle, dict(params, paths=current["paths"],
                                                variant=variant, suggestions=choices, centerFirst=k < 2))
            if paths == current["paths"]:
                continue
            trial = check(handle, char, paths)
            if trial and (k < 2 or trial["score"] >= current["score"]-.015):
                current = trial
                if current["score"] > best["score"]:
                    best = current
    return best


def refine_projection(handle, row, seed, steps, goal, loss, mode, *, passes=None):
    """Alternate directional edits with full-layout recovery, retaining verified gains."""
    best = current = row
    char = row["char"]
    params = dict(char=char, speed=DUEL_SPEED, cells=True, timed=True, budget=True,
                  pointLimit=500, strokeLimit=MAX_DUEL_STROKES, reuseCanvas=True,
                  limit=9, plateau=True, goal=goal/100+.00005)
    split = mode in ("nodes", "expanded")
    mixed = mode == "mixed"
    if split:
        if row["lines"] > 68 or row["points"] > 458:
            compact = rank_candidates(handle, dict(params, paths=row["paths"], variant=seed,
                                                    compact=True, deepCompact=True))
            trial = check(handle, char, compact["paths"])
            if trial and trial["score"] >= row["score"]-.08:
                current = trial
                if trial["score"] > best["score"]:
                    best = trial
        if best["score"] >= goal:
            return best
        lines = rank_candidates(handle, dict(params, paths=current["paths"], variant=seed,
                                              splitStrokes=mode))
        trial = check(handle, char, lines)
        if not trial or trial["score"] < row["score"]-.19 or trial["lines"] <= current["lines"]:
            return best
        current = trial
        if trial["score"] > best["score"]:
            best = trial
    for k in range(passes if passes is not None else (21 if split else 19)):
        if best["score"] >= goal:
            break
        variant = seed + k*(12291 if split else 13479)
        focus = k in (0, 1, 4, 5, 8, 9)
        lines = current["paths"]
        source = [subdivide(line) for line in lines] if k % 2 == 0 else lines
        proposals = propose(handle, dict(current, paths=source), variant,
                            min(steps, 5850) if focus else steps,
                            min(.00045, loss) if focus else loss, k % 3 != 2,
                            cell=focus, project=True, mixed=mixed)
        if all(p == source for p in proposals):
            continue
        paths = rank_candidates(handle, dict(params, paths=source, variant=variant,
                                              suggestions=proposals, projectAxis=focus, mixMass=mixed))
        paths = [old if edit == expanded else edit for old, expanded, edit in
                 zip(lines, source, paths, strict=True)]
        if paths == lines:
            continue
        candidate = check(handle, char, paths)
        floor = max(row["score"]-.22, current["score"]-(.18 if focus else .015))
        if candidate and candidate["score"] >= floor:
            current = candidate
            if current["score"] > best["score"]:
                best = current
    return best


def improve(task):
    path, seed, steps, goal, margin, paired, *options = task
    center_first = bool(options and options[0])
    cell_first = len(options) > 1 and options[1]
    restart = options[2] if len(options) > 2 else None
    dense = len(options) > 3 and options[3]
    split = len(options) > 8 and options[8]
    wide = len(options) > 7 and options[7]
    projection = options[10] if len(options) > 10 else None
    affine = len(options) > 9 and options[9]
    scale = affine or wide or (len(options) > 6 and options[6])
    deep = len(options) > 5 and options[5]
    compact = deep or (len(options) > 4 and options[4])
    staged = center_first or cell_first or restart is not None or compact
    state = json.loads(path.read_text(encoding="utf8"))
    row = state["row"]
    char = row["char"]
    tag = f"layout-v2-{seed}-{steps}-{goal}-{margin}-{paired}"
    if fine_fit is not None:
        tag += "-normal-brush" if fine_fit.__name__ == "fit_normal" else "-fine-brush"
    if projection:
        tag += f"-projection-{projection}"
    if split:
        tag += "-split-overlap" if split == "overlap" else "-split"
    if scale:
        tag += "-affine" if affine else "-wide-scale" if wide else "-scale"
    if compact:
        tag += "-deep-compact" if deep else "-compact"
    if dense:
        tag += "-dense"
    if center_first:
        tag += "-center"
    if cell_first:
        tag += "-worst-cell"
    if restart is not None:
        if restart["char"] != char:
            raise ValueError(f"Wrong restart character for {char}")
        tag += f"-restart-{route_id(restart)}"
    if row["score"] >= goal or tag in state["stages"]:
        return char, row["score"], row["score"]
    handle = j.bind(j.render, char, j.models[char])
    try:
        loss = max(0, 1-(goal+margin)/100)
        # Walk a temporary route across a local minimum. Keep the best
        # verified score separately, including the original input.
        current = row
        rounds = 15 if center_first else 12 if cell_first else 1
        if projection:
            state["row"] = refine_projection(handle, row, seed, steps, goal, loss, projection)
            rounds = 0
        if scale:
            state["row"] = refine_scale(handle, row, seed, steps, goal, loss, dense,
                                        wide=wide, affine=affine)
            rounds = 0
        if restart is not None:
            # Only reuse coordinates. Scores, speeds and counts may be from
            # another rule or another platform.
            current = check(handle, char, restart["paths"])
            rounds = 14 if current is not None else 0
            if current is not None and current["score"] > row["score"]:
                state["row"] = current
        if split:
            params = dict(char=char, speed=DUEL_SPEED, variant=seed, cells=True, timed=True,
                          budget=True, pointLimit=500, strokeLimit=MAX_DUEL_STROKES,
                          reuseCanvas=True, limit=9, plateau=True, goal=goal/100+.00005)
            if row["points"] > 460 or row["lines"] > 70:
                reduced = rank_candidates(handle, dict(params, paths=row["paths"],
                                                       compact=True, deepCompact=True))
                trial = check(handle, char, reduced["paths"])
                if trial and trial["score"] >= row["score"]-.10:
                    current = trial
                    if trial["score"] > row["score"]:
                        state["row"] = trial
            rounds = 0
            if state["row"]["score"] < goal:
                lines = rank_candidates(handle, dict(params, paths=current["paths"], splitStrokes=split))
                if len(lines) > current["lines"]:
                    trial = check(handle, char, lines)
                    if trial and trial["score"] >= row["score"]-.19:
                        current = trial
                        rounds = 15
                        if trial["score"] > state["row"]["score"]:
                            state["row"] = trial
        if compact:
            reduced = handle.evaluate(j.SEARCH, dict(
                char=char, paths=row["paths"], speed=DUEL_SPEED, variant=seed, cells=True,
                timed=True, budget=True, pointLimit=500, strokeLimit=MAX_DUEL_STROKES,
                reuseCanvas=True, limit=9, plateau=True, compact=True, deepCompact=deep))
            trial = check(handle, char, reduced["paths"])
            if trial and trial["score"] >= row["score"] - (.075 if deep else .07):
                current = trial
                if trial["score"] > row["score"]:
                    state["row"] = trial
            rounds = 21 if deep else 18
        for k in range(rounds):
            if state["row"]["score"] >= goal:
                break
            center = center_first and k < 3
            cell = cell_first and k < 3
            variant = seed + (19493 if cell_first else 39195)*k
            pairs = k % 3 != 1 if staged else paired
            count = max(1, round(steps * 7800/11200)) if center else steps
            if cell:
                count = max(1, round(steps * 9600/7800))
            if restart is not None:
                variant = seed + 31511*k
                center = k < 2
                pairs = k % 3 != 0
                count = steps if k < 5 else round(steps*8800/6900)
            if compact:
                variant = seed + 13187*k
                center = k < 4 and not reduced["cell"]
                cell = k < 4 and reduced["cell"]
                pairs = k % 3 != 1 and not (k == 0 and center)
                count = min(steps, 4500) if deep else max(1, round(steps*.625))
                if k >= 4:
                    count = steps
            if split:
                variant = seed + 17327*k
                center = k < 2
                pairs = k % 3 != 0
                count = min(steps, 4700) if center else steps
            source = current
            if dense:
                source = dict(current, paths=[subdivide(line) for line in current["paths"]])
            proposals = propose(handle, source, variant, count, loss, pairs, center=center, cell=cell)
            if all(p == source["paths"] for p in proposals):
                continue
            params = dict(char=char, paths=source["paths"], speed=DUEL_SPEED, variant=variant,
                          cells=True, timed=True, budget=True, pointLimit=500,
                          strokeLimit=MAX_DUEL_STROKES, reuseCanvas=True, limit=9,
                          plateau=True, goal=goal/100+.00005, suggestions=proposals,
                          centerFirst=center, worstCellFirst=cell)
            paths = rank_candidates(handle, params)
            if dense:
                # Keep unedited strokes byte-for-byte, then replay the actual saved input.
                paths = [old if edit == expanded else edit for old, expanded, edit in
                         zip(current["paths"], source["paths"], paths, strict=True)]
            if paths == current["paths"]:
                continue
            candidate = check(handle, char, paths)
            if candidate is None:
                continue
            if candidate["score"] > state["row"]["score"]:
                state["row"] = candidate
                if candidate["score"] >= goal:
                    break
            floor = 97.1 if center else 98.4 if cell else current["score"] - (.01 if cell_first else .02)
            if compact:
                floor = 97.0 if k < 4 else current["score"] - .015
            if split:
                floor = current["score"] - (1 if center else .015)
            if candidate["score"] >= floor:
                current = candidate
    finally:
        handle.dispose()
    state["stages"].append(tag)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf8")
    tmp.replace(path)
    return char, row["score"], state["row"]["score"]


def prepare(root, goal):
    """Snapshot the original Windows routes once and resume without resetting scores."""
    root.mkdir(parents=True, exist_ok=True)
    snapshot = root/"base.jsonl"
    if not snapshot.exists():
        shutil.copyfile(WINDOWS_CATALOG, snapshot)
    for c, row in load(snapshot).items():
        dest = root/f"{c}.json"
        if row["score"] >= goal or dest.exists():
            continue
        state = dict(input=route_id(row), before=row["score"], row=row, stages=[])
        tmp = dest.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf8")
        tmp.replace(dest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="completed fill_routes.py output")
    parser.add_argument("--prepare", action="store_true",
                        help="Initialize missing results from the Windows snapshot")
    parser.add_argument("--library", type=Path, required=True)
    parser.add_argument("--custom", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--steps", type=int, default=11000)
    parser.add_argument("--goal", type=float, default=99.50)
    parser.add_argument("--margin", type=float, default=.035)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--center-first", action="store_true",
                      help="Prioritize centerlines for 3 rounds and recover layout for up to 12")
    mode.add_argument("--worst-cell-first", action="store_true",
                      help="Prioritize the worst grid cell for 3 rounds, then restore overall layout")
    mode.add_argument("--paired", action="store_true", help="Combine edits on separate strokes")
    mode.add_argument("--compact-first", action="store_true",
                      help="Free mouse samples, then refine the centerline or worst cell before recovery")
    mode.add_argument("--deep-compact", action="store_true",
                      help="Allow more pruning before up to 21 refinement rounds")
    mode.add_argument("--scale-first", action="store_true",
                      help="Try two nearby raster sizes, then refine each for up to 21 rounds")
    mode.add_argument("--wide-scale", action="store_true",
                      help="Try up to three larger scale changes before refining each route")
    mode.add_argument("--affine-first", action="store_true",
                      help="Sample 340 scale, translation and shear combinations and refine up to two")
    mode.add_argument("--split-first", action="store_true",
                      help="Split long strokes into independent sections before refining them")
    mode.add_argument("--split-overlap", dest="split_first", action="store_const", const="overlap",
                      help="Try gaps and overlaps between the two ends of a split stroke")
    mode.add_argument("--project", choices=("direct", "mixed", "expanded", "nodes"),
                      help="Refine directional residuals, optionally splitting samples or control points")
    mode.add_argument("--restart-from", type=Path, metavar="CATALOG",
                      help="Rescore an alternate JSONL catalog and refine its coordinates for up to 14 rounds")
    brush = parser.add_mutually_exclusive_group()
    brush.add_argument("--normal-brush", action="store_true",
                       help="Use the fine brush and adjust points relative to the stroke direction")
    brush.add_argument("--fine-brush", action="store_true",
                       help="Use 128 subpixel brush offsets per axis instead of 32")
    parser.add_argument("--dense", action="store_true",
                        help="Move individual interpolated mouse positions along long segments")
    parser.add_argument("--chars", help="optional subset of the saved results")
    args = parser.parse_args()
    if (min(args.seed, args.steps, args.workers) < 1 or not 0 < args.goal <= 99.95
            or not 0 <= args.margin <= 1):
        parser.error("Invalid search parameters")
    if not args.custom.is_file() or not args.library.is_file():
        parser.error("Missing custom reference or layout library")
    if args.project and args.dense:
        parser.error("--project already alternates dense and ordinary controls")
    if args.normal_brush and not hasattr(ct.CDLL(str(args.library.resolve())), "fit_normal"):
        parser.error("Rebuild layout_fit.cpp for --normal-brush")
    if args.fine_brush and not hasattr(ct.CDLL(str(args.library.resolve())), "fit_fine"):
        parser.error("Rebuild layout_fit.cpp for --fine-brush")
    if args.prepare:
        prepare(args.root, args.goal)
    base = load(args.root/"base.jsonl")
    alternates = load(args.restart_from) if args.restart_from else {}
    tasks = []
    for path in args.root.glob("?.json"):
        c = path.stem
        if args.chars and c not in args.chars:
            continue
        state = json.loads(path.read_text(encoding="utf8"))
        if (state["input"] != route_id(base[c]) or state["row"]["char"] != c or
                state["before"] != base[c]["score"]):
            raise ValueError(f"Wrong route snapshot for {c}")
        if state["row"]["score"] < args.goal:
            tasks.append((state["row"]["score"], path))
    low_first = (args.center_first or args.worst_cell_first or alternates or args.dense
                 or args.compact_first or args.deep_compact or args.scale_first or args.wide_scale
                 or args.split_first or args.affine_first or args.project)
    work = [(path, args.seed, args.steps, args.goal, args.margin, args.paired, args.center_first,
             args.worst_cell_first, alternates.get(path.stem), args.dense, args.compact_first,
             args.deep_compact, args.scale_first, args.wide_scale, args.split_first, args.affine_first, args.project)
            for _, path in sorted(tasks, reverse=not low_first)]
    if not work:
        return
    with multiprocessing.Pool(args.workers, initializer=init,
                              initargs=(args.library, args.custom, args.fine_brush, args.normal_brush)) as pool:
        for i, result in enumerate(pool.imap_unordered(improve, work), 1):
            print(i, *result, flush=True)


if __name__ == "__main__":
    main()
