"""Fixed-budget Windows rule 5 experiments for the entire 99.20-99.29 cohort."""
import argparse
import csv
import json
import multiprocessing
from pathlib import Path

import numpy as np

import joint_routes as j
from auto_pass import check
from site_catalog import WINDOWS_CATALOG, load, route_id
from staged_fit import beam, boxes, center_fit, graft, image, joint, skeleton


def select(rows):
    return [r for r in rows.values() if 99.20 <= r["score"] < 99.30]


def shape(line):
    pts = np.array(line, dtype=float)
    arc = np.r_[0, np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))]
    if arc[-1] < 8 or np.ptp(pts, axis=0).max() < 6:
        return None
    xy = np.stack([np.interp(np.linspace(0, arc[-1], 16), arc, v) for v in pts.T], axis=1)
    return (xy - xy.mean(axis=0))/np.ptp(pts,axis=0).max()


def library(rows):
    return [(c,i,s) for c,r in rows.items() if r["score"] == 99.95
            for i,l in enumerate(r["paths"]) if (s := shape(l)) is not None]


def match(row, donors):
    pairs = []
    for k,line in enumerate(row["paths"]):
        s = shape(line)
        if s is not None:
            pairs.extend((float(np.square(s-t).mean()), c,i,k) for c,i,t in donors)
    _,c,i,k = min(pairs)
    return c,[i],[k]


def init(font, refs, full):
    global donors, shapes
    donors = full
    shapes = library(full)
    j.init(font, refs)


def improve(h, base, seed, trials, coupled=True):
    return joint(h, base, seed, trials, coupled=coupled) or base


def retain(h, row, seed, trials, coupled=True):
    return max((row, improve(h,row,seed,trials,coupled)), key=lambda x:x["score"])


def experiment(base):
    c = base["char"]
    ref = j.models[c]
    h = j.bind(j.render,c,ref)
    try:
        initial = image(h,base)
        errors = int(np.count_nonzero(skeleton(initial)^skeleton(ref)))
        box = boxes(ref,initial["bounds"])[0]
        first = center_fit(h,base,box,71,160)
        pool = [base]
        if first:
            pool.append(first)
        center = beam(pool)[0]
        second = improve(h,center,715,200)
        pool.append(second)
        coupled = beam(pool)[0]

        # Fan out over three distinct routes when available. Fill vacant slots
        # from the best, with independent random seeds.
        parents = beam(pool)
        slots = (parents + [coupled]*2)[:3]
        branches = [improve(h,r,740+i,100) for i,r in enumerate(slots)]
        multi = beam(pool + branches)[0]

        mapping = match(multi,shapes)
        transfers = [r for p in graft(multi,donors,mapping)
                     if (r:=check(h,c,p)) is not None]
        if not transfers:
            raise ValueError(f"no playable transplant for {c}")
        direct = beam(transfers)[0]
        after = retain(h,direct,805,180)
        final = max((multi,after),key=lambda r:r["score"])
        no_transfer = retain(h,multi,805,180)

        # Repeat the same proposal budgets from the incumbent only.
        control = base
        controls = []
        for stage in [[(71,160)],[(715,200)],[(740,100),(741,100),(742,100)],[(805,180)]]:
            for seed,n in stage:
                control = retain(h,control,seed,n,False)
            controls.append(control["score"])
        return dict(char=c,before=base["score"],errors=errors,
                    center_candidate=first["score"] if first else None,
                    center=center["score"],joint=coupled["score"],parents=len(parents),
                    beam=multi["score"],donor=mapping[0],source_index=mapping[1][0],
                    target_index=mapping[2][0],direct=direct["score"],
                    transfer=final["score"],no_transfer=no_transfer["score"],
                    control1=controls[0],control2=controls[1],control3=controls[2],
                    control=controls[3],route_id=route_id(final),row=final,baseline=control)
    finally:
        h.dispose()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog",type=Path,default=WINDOWS_CATALOG)
    parser.add_argument("--refs",type=Path,required=True)
    parser.add_argument("--font",type=Path,required=True)
    parser.add_argument("--out",type=Path,required=True)
    args=parser.parse_args()
    rows=load(args.catalog)
    target=select(rows)
    refs,_=j.read_refs(args.refs)
    if not target or not all(r["char"] in refs for r in target):
        parser.error("対象文字またはお手本が不足しています")
    j.font_file(args.font)
    args.out.mkdir(exist_ok=True,parents=True)
    full={c:r for c,r in rows.items() if r["score"]==99.95}
    with multiprocessing.Pool(4,initializer=init,initargs=(args.font,args.refs,full)) as pool:
        results={}
        for i,r in enumerate(pool.imap_unordered(experiment,target),1):
            c=r["char"]
            (args.out/f"{c}.json").write_text(json.dumps(r),encoding="utf8")
            print(i,c,r["before"],r["center"],r["joint"],r["parents"],r["beam"],
                  r["transfer"],r["control"],r["no_transfer"],flush=True)
            results[c]={k:v for k,v in r.items() if k not in ("row","baseline")}
    with (args.out/"band.csv").open("w",encoding="utf-8-sig",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=list(next(iter(results.values()))),lineterminator="\n")
        writer.writeheader()
        writer.writerows(results[r["char"]] for r in target)


if __name__ == "__main__":
    main()
