"""Keep inverse candidates and search iterations in a single Chromium page."""
import json
import time

import joint_routes as j
from auto_pass import check
from inverse_batch import PRESETS, seeds
from site_catalog import DUEL_SPEED, route_id
from windows_routes import pack


def init(font, refs):
    j.init(font, refs)
    global runner
    runner = j.render.evaluate_handle("""render=>{
        const search = (""" + j.SEARCH + """);
        return raw=>{
            const {char,ref,options,speed,seed,rounds,passes,target=99.70,continuous=false,align=0,patience=0}=JSON.parse(raw);
            ref.pixels = Array.from(atob(ref.pixels), c=>c.charCodeAt(0));
            const fixed = data=>data.pathOnly || data.inkOnly ? render(data) :
                {ref,duel_rules:6,char};
            const params={char,speed,timed:true,reuseCanvas:true,pointLimit:continuous?500:0,cells:true,plateau:true,limit:9};
            const inspect=paths=>search(fixed,{...params,paths,variant:seed,inspect:true});
            const ranks=options.map(inspect);
            const index=ranks.indexOf(Math.max(...ranks));
            let paths=options[index], value=ranks[index];
            if (align) {
                paths=search(fixed,{...params,paths,variant:seed,align,joint:true,budget:true});
                value=inspect(paths);
            }
            const candidates=[{index,paths,value,i:0}];
            let tried=0;
            for(let i=0;i<passes && value<target;i++){
                if (patience && tried-candidates.at(-1).i>=patience) break;
                const {paths:next,score}=search(fixed,{...params,paths,variant:seed+i,rounds,returnScore:true,
                    budget:true,fine:true,joint:true,diverse:true,refine:true,
                    redraw:true,rebuild:i%3===2,coupled:i%2===0,goal:continuous ? target/100+.00005 : .9995});
                tried++;
                if (next===paths) continue;
                if (continuous ? score<=value : Math.floor(score*100)<=Math.floor(value*100)) continue;
                paths=next;
                value=score;
                candidates.push({index,paths,value,i:tried});
            }
            return JSON.stringify({candidates,tried});
        };
    }""")


def optimize(task):
    base, args = task
    c = base["char"]
    file = args.out/f"{c}.json"
    if file.exists():
        state = json.loads(file.read_text(encoding="utf8"))
        if state["input"] != route_id(base):
            raise ValueError(c)
        return state
    started = time.monotonic()
    ref = json.loads(args.custom.read_text()) if j.uses_custom_model(base) else j.models[c]
    options = list(seeds(ref, "standard"))
    if not options:
        raise ValueError(f"No feasible span for {c}")
    result = json.loads(runner.evaluate("(f,d)=>f(d)", json.dumps(dict(char=c, ref=pack(ref), speed=DUEL_SPEED,
        options=[lines for _,_,lines in options], seed=PRESETS["standard"][-1],
        rounds=args.rounds, passes=args.passes))))
    h = j.bind(j.render, c, ref)
    try:
        for item in reversed(result["candidates"]):
            row = check(h, c, item["paths"])
            if row:
                break
        if not row:
            raise ValueError(f"Invalid trace for {c}")
    finally:
        h.dispose()
    span, tolerance, _ = options[item["index"]]
    history = []
    for cand in result["candidates"]:
        if cand["i"] > item["i"]:
            break
        while len(history)<cand["i"]:
            history.append(history[-1])
        history.append(int(cand["value"]*100)/100)
    history[-1] = row["score"]
    history.extend([row["score"]]*(result["tried"]+1-len(history)))
    state = dict(input=route_id(base), before=base["score"], row=row, history=history,
                 span=span, tolerance=tolerance, candidates=len(options), preset="fast",
                 elapsed=round(time.monotonic()-started,2))
    tmp = file.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf8")
    tmp.replace(file)
    return state
