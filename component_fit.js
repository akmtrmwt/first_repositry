(render, options) => {
    const {char, paths, graph, rounds, variant, bounds:[w,h], origin:[left,top]} = options;
    const search = (/* SEARCH */);
    return search(render, {...options, graph: {...graph, fitComponent: solve}});

    function solve(samples, features) {
        // Keep the scale and crop of the whole character while drawing one island.
        const ctx = new OffscreenCanvas(256,256).getContext("2d",{willReadFrequently:true});
        const dst = new OffscreenCanvas(128,128).getContext("2d",{willReadFrequently:true});
        const ratio = 104/Math.max(w,h);
        function surface() {
            ctx.clearRect(0,0,256,256);
            return ctx;
        }
        function normalize() {
            dst.clearRect(0,0,128,128);
            dst.drawImage(ctx.canvas,left,top,w,h,(128-w*ratio)/2,(128-h*ratio)/2,w*ratio,h*ratio);
            const pixels = new Uint8Array(16384);
            const rgba = dst.getImageData(0,0,128,128).data;
            for (let p=0;p<16384;p++) pixels[p]=rgba[4*p+3];
            return {pixels};
        }
        const localRender = (/* RASTER */);
        const targetPixels = graph.pixels;
        const desired=new Set(targetPixels);
        const dist=(p,t)=>((p&127)-(t&127))**2+((p>>7)-(t>>7))**2;
        const distance=(p,arr)=>{let d=16;for(const t of arr)d=Math.min(d,dist(p,t));return d};
        const toXY=(x,y)=>[(left+w/2+(x-63.5)/ratio)/2.56,(top+h/2+(y-63.5)/ratio)/2.56];
        let seed=variant;
        const roll=()=>((seed=(Math.imul(seed,1664525)+1013904223)>>>0)/4294967296);
        const original=graph.indices.map(i=>paths[i]);
        const rest=paths.filter((_,i)=>!graph.indices.includes(i));
        const valid=lines=>lines.every(line=>line.some(p=>Math.hypot(p[0]-line[0][0],p[1]-line[0][1])>=.26));
        function test(lines) {
            if(!valid(lines))return {cost:1e8};
            const path=localRender({char,strokes:lines.map(samples),pathOnly:true}).path;
            const points=features(path,null,true);
            let cost=0;
            const mask=new Set(points);
            for(const p of points) if(!desired.has(p))cost+=.5+distance(p,targetPixels);
            for(const p of targetPixels)if(!mask.has(p))cost+=.5+distance(p,points);
            return {cost,points,lines};
        }
        let champ=test(original);
        for(let k=0;k<rounds && champ.cost>0;k++) {
            let cur=test(original);
            if(!cur.lines)return null;
            if(k%3===0){
                const a=targetPixels[0],b=targetPixels.at(-1);
                const x=a&127,y=a>>7, dx=(b&127)-x,dy=(b>>7)-y;
                const seedLine=Array.from({length:6},(_,i)=>toXY(x+dx*i/5+roll()-.5,y+dy*i/5+roll()-.5));
                cur=test([seedLine]);
            }else if(k%3===1)cur=champ;
            else cur=test(original.map(line=>line.map(([x,y])=>[x+.1,y-.5])));
            if (!cur.lines) continue;
            for(let i=0;i<450 && champ.cost>0;i++) {
                const lines=cur.lines.slice();
                const index=Math.floor(roll()*lines.length), line=cur.lines[index].slice();
                const idx=Math.floor(roll()*line.length);
                const dx=(roll()-.5)*1.9, dy=(roll()-.5)*1.9;
                if(i%11===0&&lines.length<10){
                    const p=targetPixels[Math.floor(roll()*targetPixels.length)];
                    const x=(p&127)+3*dx,y=(p>>7)+3*dy;
                    lines.push([toXY(x,y),toXY(x+.9,y+.3)]);
                }else if(i%17===0&&lines.length>1)lines.splice(index,1);
                else{
                    for(let j=0;j<line.length;j++)if(j===idx||i%5===0)
                       line[j]=[line[j][0]+dx,line[j][1]+dy];
                    lines[index]=line;
                }
                const next=test(lines);
                if(next.cost<champ.cost)champ=next;
                if(next.cost<=cur.cost||roll()<Math.exp((cur.cost-next.cost)/(1.5*(1-i/450))))cur=next;
            }
        }
        return champ.lines ? rest.concat(champ.lines) : null;
    }
}
