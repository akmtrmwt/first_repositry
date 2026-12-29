"""Reduce stroke count before submitting a Windows route to the duel UI."""
import argparse
import json
from multiprocessing import Pool
from pathlib import Path
import shutil

import joint_routes as j
from auto_pass import check
from site_catalog import MAX_DUEL_STROKES, WINDOWS_CATALOG, load, route_id


def cap(task):
    base, root = task
    c = base["char"]
    dest = root/f"{c}.json"
    if dest.exists():
        return c, json.loads(dest.read_text(encoding="utf8"))["row"]["score"]
    h = j.bind(j.render,c,j.models[c])
    try:
        paths = h.evaluate(j.SEARCH, dict(char=c, paths=base["paths"], speed=base["speed"],
            variant=72111, cells=True, timed=True, plateau=True, budget=True,
            pointLimit=500, limit=9, reuseCanvas=True, strokeLimit=MAX_DUEL_STROKES))
        row = check(h, c, paths) if len(paths)<=MAX_DUEL_STROKES else None
        if not row:
            paths = base["paths"].copy()
            while len(paths)>MAX_DUEL_STROKES:
                paths.remove(min(paths,key=len))
            row = check(h,c,paths)
        if not row:
            raise ValueError(c)
        state = dict(input=route_id(base),before=base["score"],row=row,stages=["cap"])
        tmp = dest.with_suffix(".tmp")
        tmp.write_text(json.dumps(state,ensure_ascii=False),encoding="utf8")
        tmp.replace(dest)
        return c,row["score"]
    finally:
        h.dispose()


def publish_capped(root):
    from floor_checkpoint import verified
    from inverse_checkpoint import publish
    before = load(root/"base.jsonl")
    current = load(WINDOWS_CATALOG)
    details = []
    for char, old in before.items():
        if old["lines"] <= MAX_DUEL_STROKES:
            continue
        state = json.loads((root/f"{char}.json").read_text(encoding="utf8"))
        new = verified(old, state, None)
        if current[char] not in (old, new):
            raise ValueError(f"Catalog changed independently for {char}")
        current[char] = new
        details.append(dict(char=char, old_strokes=old["lines"], strokes=new["lines"],
                            before=old["score"], after=new["score"],
                            gain=round(new["score"]-old["score"], 2),
                            seconds=new["seconds"], points=new["points"], route_id=route_id(new)))
    if any(r["lines"] > MAX_DUEL_STROKES for r in current.values()):
        raise ValueError("Unresolved stroke limit")
    publish(current, details, "windows-strokes80", 99)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--publish", action="store_true", help="Publish a completed pass")
    args = p.parse_args()
    if args.publish:
        publish_capped(args.out)
        raise SystemExit(0)
    args.out.mkdir(exist_ok=True,parents=True)
    snapshot=args.out/"base.jsonl"
    if not snapshot.exists():
        shutil.copyfile(WINDOWS_CATALOG,snapshot)
    rows = sorted((r for r in load(snapshot).values() if r["lines"]>MAX_DUEL_STROKES),key=lambda r:-r["lines"])
    with Pool(4,initializer=j.init,initargs=(Path("runs/model.woff2"),Path("runs/windows/refs.zip"))) as pool:
        for n,result in enumerate(pool.imap_unordered(cap,[(r,args.out) for r in rows]),1):
            print(n,*result,flush=True)
