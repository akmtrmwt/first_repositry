"""Offline, cumulative comparison of Windows rule 5 route refinements."""
import argparse
import csv
import json
import math
import multiprocessing
from pathlib import Path
import time

import numpy as np

import joint_routes as j
from auto_pass import check
from optimize_ki import samples
from site_catalog import DUEL_SPEED, WINDOWS_CATALOG, load, route_id
from skeleton import thin

CHARS = "山皿丁末手打休林"


def image(handle, row):
    data = samples(row["paths"], speed=DUEL_SPEED, char=row["char"])
    return handle.evaluate("""(render,d)=>{
        const p=render({...d,pathOnly:true}).path;
        return {origin:p.origin,bounds:p.bounds,pixels:Array.from(p.pixels)}
    }""", data)


def skeleton(p):
    return thin(np.array(p["pixels"]).reshape(128, 128)/255)


def boxes(ref, current):
    """Rank feasible integer boxes by aspect error, breaking ties by movement."""
    w,h = ref["bounds"]
    candidates = {(round(w*s/max(w,h)), round(h*s/max(w,h))) for s in range(171,189)}
    return sorted(candidates, key=lambda b: (abs(math.log(b[0]*h/(b[1]*w))),
                                             math.dist(b,current)))


def center_fit(handle, row, box, seed, rounds):
    c = row["char"]
    paths = row["paths"]
    p = image(handle, row)
    if list(box) != p["bounds"]:
        # Move all points together so a new integer box preserves normalized positions.
        center = [(o+b/2)/2.56 for o,b in zip(p["origin"], p["bounds"])]
        scale = max(box)/max(p["bounds"])
        paths = [[[round(50+(v-m)*scale, 2) for m,v in zip(center,q)] for q in line]
                 for line in paths]
    for k in range(2):
        options = dict(box=box, tips=k>0 or list(box)==p["bounds"],
                       patch=k>0, boundary=k>0)
        if options["tips"]:
            options["center"] = handle.evaluate("""(render,d)=>{
                const p=render({...d,pathOnly:true}).path;
                return p.origin.map((v,i)=>(v+p.bounds[i]/2)/2.56)
            }""", samples(paths, speed=DUEL_SPEED, char=c))
        result = handle.evaluate(j.SEARCH, dict(char=c, paths=paths, timed=True,
            inverse=options, split=True, speed=DUEL_SPEED, variant=seed+100*k, rounds=rounds//2))
        paths = result["paths"]
        if not result["errors"]:
            break
    return check(handle, c, paths)


def joint(handle, row, seed, rounds, coupled=True):
    paths = handle.evaluate(j.SEARCH, dict(char=row["char"], paths=row["paths"],
        fine=True, cells=True, timed=True, budget=True, joint=True, plateau=True,
        rounds=rounds, variant=seed, goal=.9995, refine=True, redraw=True, rebuild=True,
        speed=DUEL_SPEED, limit=9, coupled=coupled))
    return check(handle, row["char"], paths) if paths != row["paths"] else row


def start(task):
    row,out,donors = task
    c = row["char"]
    ref = j.models[c]
    h = j.bind(j.render, c, ref)
    try:
        p = image(h,row)
        sk = skeleton(ref)
        error = int(np.count_nonzero(sk ^ skeleton(p)))
        t0 = time.monotonic()
        targets = boxes(ref,p["bounds"])
        near = tuple(p["bounds"])
        trials = [near] if error else []
        trials.extend(b for b in targets if b!=near)
        candidates = [row]
        for i, box in enumerate(trials[:3]):
            r = center_fit(h,row,box,71+i,1200)
            if r:
                candidates.append(r)
                if r["score"] >= 99.95:
                    break
        best = max(candidates,key=lambda r:r["score"])
        mismatch = int(np.count_nonzero(sk ^ skeleton(image(h,best))))
        times = [time.monotonic()-t0]
        scores = [row["score"], best["score"]]
        print(c, "center", scores, flush=True)
        for i in range(3):
            if best["score"] >= 99.95:
                break
            option = joint(h,best,715+i,420)
            if option:
                candidates.append(option)
                if option["score"] > best["score"]:
                    best = option
        scores.append(best["score"])
        times.append(time.monotonic()-t0)
        print(c, "joint", scores[-1], flush=True)
        # Retain the incumbent and two distinct routes, including ties.
        if best["score"] < 99.95:
            for i in range(3):
                option = joint(h,best,735+i,300)
                if option:
                    candidates.append(option)
            for i in range(2):
                pool = beam(candidates)
                for n, parent in enumerate(pool):
                    option = joint(h,parent,761+3*i+n,350)
                    if option:
                        candidates.append(option)
                best = beam(candidates)[0]
                if best["score"] >= 99.95:
                    break
        scores.append(best["score"])
        times.append(time.monotonic()-t0)
        print(c, "beam", scores[-1], flush=True)
        transfer = []
        if best["score"] < 99.95 and c in PARTS:
            for paths in graft(best, donors):
                option = check(h,c,paths)
                if option:
                    transfer.append(option)
            for n, parent in enumerate(beam(transfer)[:2]):
                for i in range(2):
                    option = joint(h,parent,805+2*n+i,350)
                    if option and option["score"]>parent["score"]:
                        parent=option
                candidates.append(parent)
            best = beam(candidates)[0]
        scores.append(best["score"])
        times.append(time.monotonic()-t0)
        print(c, "transfer", scores[-1], flush=True)

        control = row
        baseline = []
        t1 = time.monotonic()
        rounds = 0
        for deadline in times:
            # Finish the current batch, giving the control at least as much time.
            while time.monotonic()-t1 < deadline and control["score"] < 99.95:
                option = joint(h,control,715+rounds,420,coupled=False)
                rounds += 1
                if option and option["score"]>control["score"]:
                    control = option
            baseline.append(control["score"])
        elapsed=time.monotonic()-t1
        final_image = image(h,best)
        data = dict(row=best, control=control, scores=scores, baseline=baseline,
                    before_errors=error, center_errors=mismatch,
                    errors=int(np.count_nonzero(sk ^ skeleton(final_image))),
                    box=p["bounds"], final_box=final_image["bounds"], seconds=times,
                    control_seconds=elapsed, control_rounds=rounds,
                    direct=max((r["score"] for r in transfer), default=None))
        (out/f"{c}.json").write_text(json.dumps(data),encoding="utf8")
        print(c, scores, baseline, flush=True)
        return data
    finally:
        h.dispose()


def beam(rows):
    unique = {route_id(r): r for r in rows}
    return sorted(unique.values(), key=lambda r: (-r["score"],r["seconds"]))[:3]


# Correspondences were chosen on the frozen input catalog. The experiment
# measures transfer given a known component, not automatic radical recognition.
PARTS = {
    "丁": ("一", [0], [0]),
    "末": ("木", [1], [0]),
    "手": ("一", [0], [3]),
    "打": ("丁", [0,1], [1,2]),
    "休": ("木", [1], [0]),
    "林": ("木", [0,1,2,3], [6,7,8,9]),
}


def graft(row, donors, mapping=None):
    name, src, dst = mapping or PARTS[row["char"]]
    donor = donors[name]["paths"]
    paths = row["paths"]
    left = np.vstack([donor[i] for i in src])
    right = np.vstack([paths[i] for i in dst])
    scale = np.ptp(right,axis=0)/np.maximum(.01,np.ptp(left,axis=0))
    for weight in (1, .4, .15, .05):
        trial = paths.copy()
        for i,k in zip(src,dst):
            line = (np.array(donor[i])-left.min(axis=0))*scale+right.min(axis=0)
            if weight < 1:
                # Interpolate the donor at the target's normalized arc lengths.
                target = np.array(paths[k])
                def arc(x):
                    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(x,axis=0),axis=1))]
                    return s/s[-1]
                curve = np.stack([np.interp(arc(target),arc(line),v) for v in line.T],axis=1)
                line = target + weight*(curve-target)
            trial[k] = line.round(2).tolist()
        yield trial


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, default=WINDOWS_CATALOG)
    parser.add_argument("--font", type=Path, required=True)
    parser.add_argument("--refs", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args=parser.parse_args()
    rows=load(args.catalog)
    j.font_file(args.font)
    refs,_=j.read_refs(args.refs)
    if not set(CHARS)<=refs.keys():
        parser.error("8字分のお手本が必要です")
    args.out.mkdir(parents=True,exist_ok=True)
    donors={c:rows[c] for c in "木一丁"}
    with multiprocessing.Pool(4,initializer=j.init,initargs=(args.font,args.refs)) as pool:
        results=pool.map(start,[(rows[c],args.out,donors) for c in CHARS])
    write_report(results,args.out)


def write_report(results,out):
    with (out/"stages.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f,lineterminator="\n")
        w.writerow(["char","before","center","joint","beam","transfer","direct_graft",
                    "control_center","control_joint","control_beam","control_end",
                    "error_before","error_center","error_end","box_before","box_end",
                    "seconds","control_seconds","route_id"])
        for d in results:
            w.writerow([d["row"]["char"],*d["scores"],d["direct"],*d["baseline"],
                        d["before_errors"],d["center_errors"],d["errors"],d["box"],d["final_box"],
                        round(d["seconds"][-1],3),round(d["control_seconds"],3),route_id(d["row"])])


if __name__ == "__main__":
    main()
