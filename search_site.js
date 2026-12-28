// Offline ranking proxy. Final acceptance always uses site_routes.measure.
(render, {char, paths, rounds, fine=false, restart=false, folds=null, goal=.973}) => {
    const ref = render({char, strokes:[[{x:.5,y:.5,width:.029}]]}).ref;
    const size = 128*128;
    const offsets = [-128,-127,1,129,128,127,-1,-129];
    const disk = [];
    for (let y=-5;y<=5;y++) for (let x=-5;x<=5;x++)
        if (x*x+y*y<=25) disk.push([128*y+x,x*x,y*y,x*y]);

    // Precompute both Zhang-Suen deletion rules for all neighbor patterns.
    const rules = [new Uint8Array(256), new Uint8Array(256)];
    for (let code=1;code<256;code++) {
        const bits = offsets.map((_,i)=>(code>>i)&1);
        const count = bits.filter(Boolean).length;
        if (count<2 || count>6 || bits.filter((v,i)=>v && !bits[(i+7)%8]).length!==1) continue;
        const [n,,e,,s,,w] = bits;
        rules[0][code] = !(s && e && (n || w));
        rules[1][code] = !(n && w && (e || s));
    }
    function groups(mask) {
        const left = mask.slice(), queue = new Int32Array(size);
        const near = [...offsets,2,-2,256,-256];
        const result = [];
        for (let i=0;i<size;i++) {
            if (!left[i]) continue;
            left[i]=0;
            queue[0]=i;
            let end=1;
            for (let j=0;j<end;j++) for (const d of near) {
                const k=queue[j]+d;
                if (left[k]) {
                    left[k]=0;
                    queue[end++]=k;
                }
            }
            if (end>=32) result.push(queue.slice(0,end));
        }
        return result;
    }
    const ratio = (box,k)=>Math.max(.14,box[k]/Math.max(...box));
    function features(image) {
        const mask = new Uint8Array(size), active = [], removed = [];
        for (let i=0;i<size;i++) if (image.pixels[i]>=115) {
            mask[i]=1;
            active.push(i);
        }
        const parts = groups(mask);
        let before;
        do {
            before=active.length;
            for (const rule of rules) {
                let keep=0;
                for (const p of active) {
                    let code=0;
                    for (let i=0;i<8;i++) code |= mask[p+offsets[i]]<<i;
                    if (rule[code]) removed.push(p);
                    else active[keep++]=p;
                }
                for (const p of removed) mask[p]=0;
                removed.length=0;
                active.length=keep;
            }
        } while (active.length<before);
        const stretch = [0,1].map(k=>Math.max(1/1.28,Math.min(1.28,
            ratio(ref.bounds,k)/ratio(image.bounds,k))));
        const grid = new Float64Array(48);
        let length=0;
        for (const p of active) {
            let xx=0,yy=0,xy=0;
            for (const m of disk) if (mask[p+m[0]]) {
                xx+=m[1]; yy+=m[2]; xy+=m[3];
            }
            const sum=Math.max(1,xx+yy), u=(xx-yy)/sum, v=2*xy/sum;
            const weight=(1+.28*v*v)*Math.min(1,140/sum);
            length+=weight;
            const x=((p%128)-64)*stretch[0]/26+1.5, y=((p>>7)-64)*stretch[1]/26+1.5;
            for (let j=Math.max(0,Math.floor(y));j<4 && j<y+1;j++)
                for (let i=Math.max(0,Math.floor(x));i<4 && i<x+1;i++) {
                    const w=weight*(1-Math.abs(x-i))*(1-Math.abs(y-j)), k=3*(4*j+i);
                    grid[k]+=w*u; grid[k+1]+=w*v; grid[k+2]+=w;
                }
        }
        return {parts, length, grid:grid.map(v=>v/length)};
    }
    const target=features(ref);
    function samples(line) {
        const points=[{x:line[0][0]/100,y:line[0][1]/100}];
        for (let i=1;i<line.length;i++) {
            const [a,b]=line[i-1], dx=line[i][0]-a, dy=line[i][1]-b;
            const n=Math.max(1,Math.ceil(Math.hypot(dx,dy)*344/700));
            for (let j=1;j<=n;j++) {
                const x=(a+dx*j/n)/100,y=(b+dy*j/n)/100,last=points.at(-1);
                if (Math.hypot(x-last.x,y-last.y)>=.0025) points.push({x,y});
            }
        }
        return points;
    }
    function evaluate(lines) {
        const {path,wobble}=render({char,strokes:lines.map(samples),pathOnly:true});
        const {parts,length,grid}=features(path);
        let loss=.8*Math.max(0,Math.abs(Math.log(length/target.length))-.11);
        for (let i=0;i<48;i+=3)
            loss+=.28*Math.abs(grid[i+2]-target.grid[i+2])+
                .31*Math.hypot(grid[i]-target.grid[i],grid[i+1]-target.grid[i+1]);
        const extra=Math.max(0,parts.length-target.parts.length);
        return {lines,parts,path,extra,value:(1-loss)*(1-wobble)-.055*extra};
    }
    const round = v=>Math.round(v*100)/100;
    // Join nearby groups at the closest ink pixels, favoring gaps covered by the reference.
    function bridge(state) {
        const {parts,path}=state;
        let best=Infinity, pair;
        for (let i=1;i<parts.length;i++) for (let j=0;j<i;j++)
            for (const a of parts[i]) for (const b of parts[j]) {
                const dx=(b%128)-(a%128), dy=(b>>7)-(a>>7), d=dx*dx+dy*dy;
                if (d>=best || d>100) continue;
                const mid=a+Math.round(dx/2)+128*Math.round(dy/2);
                const cost=d+(255-ref.pixels[mid])*.12;
                if (cost<best) {best=cost; pair=[a,b];}
            }
        if (!pair) return null;
        const scale=Math.max(...path.bounds)/104;
        return pair.map(p=>[p%128,p>>7].map((v,k)=>round(
            (path.origin[k]+path.bounds[k]/2+(v-63.5)*scale)*100/256)));
    }
    let best=evaluate(paths);
    // Compare folded alternatives on the same reference grid. Keep the original
    // as a benchmark, but refine only a route that actually contains a return.
    let focus=[];
    if (folds) {
        const baseline=best.value;
        let winner=null;
        for (const {indices, lines} of folds) {
            const trial=paths.slice();
            indices.forEach((index,k)=>trial[index]=lines[k]);
            const state=evaluate(trial);
            if (!winner || state.value>winner.value) {
                winner=state;
                focus=indices;
            }
        }
        if (!winner || winner.value<baseline-.018) return null;
        best=winner;
    }
    for (let i=0;i<5 && !folds && best.extra;i++) {
        const line=bridge(best);
        if (!line) break;
        const next=evaluate([...best.lines,line]);
        if (next.extra>=best.extra) break;
        best=next;
    }
    let seed=char.codePointAt(0)+(fine?1000003:0)+(restart?7919:0);
    const random=()=>((seed=(Math.imul(seed,1664525)+1013904223)>>>0)/4294967296);
    const base=best.lines;
    for (let step=0;step<rounds;step++) {
        let trial;
        if (!fine && step<4) {
            const scale=[1.025,1.05,.975,1.015][step];
            trial=base.map(line=>line.map(p=>p.map(v=>round(50+(v-50)*scale))));
        } else {
            trial=best.lines.slice();
            const i=focus.length && step%3
                ? focus[Math.floor(random()*focus.length)]
                : Math.floor(random()*paths.length);
            const line=trial[i]=trial[i].slice(), j=Math.floor(random()*line.length);
            const amplitude=fine ? [.35,.65,1,.5][step%4] : 1;
            const move=[random()*2-1,random()*2-1].map(d=>d*amplitude);
            for (let k=Math.max(0,j-1);k<=Math.min(j+1,line.length-1);k++)
                line[k]=line[k].map((v,axis)=>round(v+move[axis]*(k===j?1:.3)));
        }
        const next=evaluate(trial);
        if (next.value>best.value) {
            best=next;
            if (fine && best.value>=goal) break;
        }
    }
    return best.lines;
}
