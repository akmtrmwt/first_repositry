// Offline ranking proxy. Final acceptance always uses site_routes.measure.
(render, {char, paths, rounds, suggestions=null, centerFirst=false, worstCellFirst=false, projectAxis=false, mixMass=false, fine=false, restart=false, folds=null, goal=.973, timed=false, inspect=false, wide=false, variant=0, quick=false, inverse=false, guided=false, cells=false, budget=false, plateau=false, cause=null, joint=false, refine=false, redraw=false, rebuild=false, limit=7.3, speed=285, guides=null, coupled=false, balance=0, caps=false, diagonal=false, priority=null, pixelStep=0, residual=false, split=false, reuseCanvas=false, align=0, pointLimit=0, returnScore=false, diverse=false, graph=null, strokeLimit=0, fillGaps=false, repack=false, polish=false, joinGaps=false, compact=false, deepCompact=false, splitStrokes=false, scaleSeeds=false}) => {
    const model = render({char, mode: timed ? "timed" : "full", strokes:[[{x:.5,y:.5,width:.029}]]});
    const ref = model.ref;
    const rule6 = model.duel_rules===6;
    const fixedPaper = rule6 || model.duel_rules===5;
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
    function groups(mask, radius=2) {
        const left = mask.slice(), queue = new Int32Array(size);
        const near = [...offsets,2,-2,256,-256];
        if (radius===3) {
            for (let y=-3;y<=3;y++) for (let x=-3;x<=3;x++)
                if (x*x+y*y>4 && x*x+y*y<=9) near.push(128*y+x);
        }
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
    function crossings(pixels) {
        // local_score converts to float32 then back to float64 before the
        // strict > .4 comparison. Byte 102 becomes 0.40000000596.
        const threshold=102;
        const counts=new Int32Array(16);
        // The normalized raster has a blank margin on every edge.
        for (let i=128;i<size;i++) if (pixels[i]>=threshold) {
            if (pixels[i-128]<threshold) counts[(i%128)>>4]++;
            if (pixels[i-1]<threshold) counts[8+(i>>11)]++;
        }
        return counts;
    }
    function addBar(bars,x,y) {
        const h=y+.06*x;
        for (const b of bars) if (Math.abs(b.h-h)<6) {
            b.h+=(h-b.h)/(++b.n);
            b.left=Math.min(b.left,x);
            b.right=Math.max(b.right,x);
            return;
        }
        bars.push({h,n:1,left:x,right:x});
    }
    function barPenalty(a,b) {
        function nearest(line,others) {
            let d=10, best;
            for (const other of others) {
                const distance=Math.abs(line.h-other.h);
                if (distance<d) {d=distance; best=other;}
            }
            return best;
        }
        let penalty=0;
        for (let i=1;i<a.length;i++) {
            const x=a[i-1], y=a[i], p=nearest(x,b), q=nearest(y,b);
            if (!p || !q || nearest(p,a)!==x || nearest(q,a)!==y) continue;
            const d=x.width-y.width, e=p.width-q.width;
            if (d*e<0) penalty=Math.max(penalty,.025*(Math.min(Math.abs(d),Math.abs(e))-4));
        }
        return Math.min(.28,penalty);
    }
    // The same skeleton pixels recur across local edits. Cache their disk
    // moments only where no pixel in the radius-five neighborhood changed.
    const dirty=new Uint8Array(size);
    function features(image, anchor=null, thinOnly=false) {
        const mask = new Uint8Array(size), active = [], removed = [];
        for (let i=0;i<size;i++) if (image.pixels[i]>=115) {
            mask[i]=1;
            active.push(i);
        }
        const deferred = cells && image!==ref;
        const original = deferred ? mask.slice() : null;
        const parts = inverse || deferred ? [] : groups(mask);
        const persistent=!inverse && timed && image!==ref && parts.length>target.parts.length
            ? Math.max(0,groups(mask,3).length-target.parts.length) : 0;
        let before;
        do {
            before=active.length;
            for (const rule of rules) {
                let keep=0;
                for (const p of active) {
                    const code=mask[p-128] | mask[p-127]<<1 | mask[p+1]<<2 | mask[p+129]<<3 |
                        mask[p+128]<<4 | mask[p+127]<<5 | mask[p-1]<<6 | mask[p-129]<<7;
                    if (rule[code]) removed.push(p);
                    else active[keep++]=p;
                }
                for (const p of removed) mask[p]=0;
                removed.length=0;
                active.length=keep;
            }
        } while (active.length<before);
        if (inverse || thinOnly) return active;
        if (anchor && !(rule6 && target.length>320) && active.length===anchor.active.length &&
                image.bounds.every((v,k)=>v===anchor.path.bounds[k]) &&
                active.every((v,k)=>v===anchor.active[k])) return null;
        const stretch = [0,1].map(k=>Math.max(1/1.28,Math.min(1.28,
            ratio(ref.bounds,k)/ratio(image.bounds,k))));
        const grid = new Float64Array(48);
        const bars=[], points=[];
        const cached=anchor?.moments;
        if (cached) {
            dirty.fill(0);
            for (const p of anchor.active) if (!mask[p])
                for (const m of disk) dirty[p+m[0]]=1;
            for (const p of active) if (!anchor.thinMask[p])
                for (const m of disk) dirty[p+m[0]]=1;
        }
        const moments=diverse && joint && !anchor && image!==ref ? new Int32Array(size*3) : null;
        let length=0;
        for (const p of active) {
            let xx=0,yy=0,xy=0;
            if (cached && !dirty[p]) {
                xx=cached[3*p]; yy=cached[3*p+1]; xy=cached[3*p+2];
            } else for (const m of disk) if (mask[p+m[0]]) {
                xx+=m[1]; yy+=m[2]; xy+=m[3];
            }
            if (moments) {
                moments[3*p]=xx; moments[3*p+1]=yy; moments[3*p+2]=xy;
            }
            const sum=Math.max(1,xx+yy), u=(xx-yy)/sum, v=2*xy/sum;
            const weight=(1+.28*v*v)*Math.min(1,140/sum);
            length+=weight;
            if (timed && u>=.6) addBar(bars,((p%128)-64)*stretch[0],((p>>7)-64)*stretch[1]);
            const x=((p%128)-64)*stretch[0]/26+1.5, y=((p>>7)-64)*stretch[1]/26+1.5;
            if (variant>=7 || rule6) points.push(x*26,y*26,u,v,weight);
            for (let j=Math.max(0,Math.floor(y));j<4 && j<y+1;j++)
                for (let i=Math.max(0,Math.floor(x));i<4 && i<x+1;i++) {
                    const w=weight*(1-Math.abs(x-i))*(1-Math.abs(y-j)), k=3*(4*j+i);
                    grid[k]+=w*u; grid[k+1]+=w*v; grid[k+2]+=w;
                }
        }
        for (const b of bars) b.width=b.right-b.left;
        return {original,parts,length,points,active,moments,thinMask:mask,grid:grid.map(v=>v/length),persistent,
            counts:timed && crossings(image.pixels),
            bars:bars.filter(b=>b.width>=30 && b.n>.45*b.width).sort((a,b)=>a.h-b.h || a.width-b.width)};
    }
    // Approximate the agreement branch for routes with good grid scores
    // but misplaced strokes. One pairwise pass gives both nearest distances.
    function agreementLoss(a,b,result) {
        const da=new Float64Array(a.length/5).fill(400);
        const db=new Float64Array(b.length/5).fill(400);
        // Inspect nearby buckets first. A pair farther than both current
        // nearest distances cannot change either side of the comparison.
        const buckets=new Array(1024);
        const key=(x,y)=>Math.floor(x/5)+32*Math.floor(y/5)+264;
        for (let j=0;j<b.length;j+=5) {
            const k=key(b[j],b[j+1]);
            (buckets[k] ??= []).push(j);
        }
        for (let i=0;i<a.length;i+=5) {
            const k=key(a[i],a[i+1]);
            for (let y=-1;y<=1;y++) for (let x=-1;x<=1;x++) {
                const group=buckets[k+32*y+x];
                if (!group) continue;
                for (const j of group) {
                    const dx=a[i]-b[j],dy=a[i+1]-b[j+1];
                    const du=a[i+2]-b[j+2],dv=a[i+3]-b[j+3];
                    const d=dx*dx+dy*dy+25*(du*du+dv*dv);
                    if (d<da[i/5]) da[i/5]=d;
                    if (d<db[j/5]) db[j/5]=d;
                }
            }
        }
        // Every point within 5 pixels was covered. Only outliers need
        // the wider search, capped at the original 20-pixel distance.
        function finish(p,q,dist) {
            for (let i=0;i<p.length;i+=5) {
                if (dist[i/5]<=25) continue;
                for (let j=0;j<q.length;j+=5) {
                    const dx=p[i]-q[j],dy=p[i+1]-q[j+1];
                    const xy=dx*dx+dy*dy;
                    if (xy>=dist[i/5]) continue;
                    const du=p[i+2]-q[j+2],dv=p[i+3]-q[j+3];
                    const d=xy+25*(du*du+dv*dv);
                    if (d<dist[i/5]) dist[i/5]=d;
                }
            }
        }
        finish(a,b,da);
        finish(b,a,db);
        function stats(points,dist) {
            let total=0,quality=0,gap=0;
            for (let i=0;i<dist.length;i++) {
                const w=points[i*5+4];
                total+=w;
                quality+=w/(1+dist[i]/94);
                gap+=w*Math.max(0,Math.min(1,(dist[i]-72)/90));
            }
            return [quality/total,gap/total];
        }
        const [qa,ga]=stats(a,da), [qb,gb]=stats(b,db);
        result.similarity=.65*Math.min(qa,qb)+.35*Math.max(qa,qb);
        return .31*(1-result.similarity)+
               .85*(Math.abs(ga-gb)+.22*Math.min(ga,gb));
    }
    const target=features(ref);
    // Rule 6 uses blurred pixel overlap even when the skeleton is unchanged.
    // Cache the reference and use separable convolutions for the two scales.
    function rasterScorer() {
        const temp=new Float32Array(size);
        function blur(sigma) {
            const radius=Math.ceil(3*sigma);
            const weights=Array.from({length:radius+1},(_,i)=>Math.exp(-.5*(i/sigma)**2));
            const sum=2*weights.reduce((a,b)=>a+b)-1;
            const kernel=Float32Array.from(weights,w=>w/sum);
            return (src,previous,box)=>{
                // A changed pixel affects only its kernel support. Always read
                // the full input halo, including rows above and below the edit.
                const dst=previous ? previous.slice() : new Float32Array(size);
                const left=Math.max(0,box.left-radius), right=Math.min(127,box.right+radius);
                const top=Math.max(0,box.top-radius), bottom=Math.min(127,box.bottom+radius);
                for (let y=Math.max(0,top-radius);y<=Math.min(127,bottom+radius);y++) {
                    for (let x=left;x<=right;x++) {
                        const i=y*128+x;
                        let v=src[i]*kernel[0];
                        for (let d=1;d<=radius;d++)
                            v+=kernel[d]*((x>=d?src[i-d]:0)+(x+d<128?src[i+d]:0));
                        temp[i]=v;
                    }
                }
                for (let y=top;y<=bottom;y++) {
                    for (let x=left;x<=right;x++) {
                        const i=y*128+x;
                        let v=temp[i]*kernel[0];
                        for (let d=1;d<=radius;d++)
                            v+=kernel[d]*((y>=d?temp[i-128*d]:0)+(y+d<128?temp[i+128*d]:0));
                        dst[i]=v;
                    }
                }
                return dst;
            };
        }
        const broad=blur(3.2), fine=blur(1.5);
        function mask(image,previous) {
            const box={left:128,top:128,right:-1,bottom:-1};
            const pixels=new Float32Array(size);
            let mass=0, count=0;
            for (let i=0;i<size;i++) {
                const v=image.pixels[i];
                if (!previous || previous.raw[i]!==v) {
                    box.left=Math.min(box.left,i%128);
                    box.right=Math.max(box.right,i%128);
                    box.top=Math.min(box.top,i>>7);
                    box.bottom=Math.max(box.bottom,i>>7);
                }
                if (v>20) {
                    pixels[i]=v/255;
                    mass+=pixels[i];
                    if (pixels[i]>.2) count++;
                }
            }
            return {pixels,mass,raw:image.pixels,coverage:count/(104*104),
                a:broad(pixels,previous?.a,box),b:fine(pixels,previous?.b,box)};
        }
        const r=mask(ref);
        function level(blurred,min,factor) {
            let sum=0;
            for (let i=0;i<size;i++) sum+=r.pixels[i]*blurred[i];
            return Math.max(min,sum/r.mass)*factor;
        }
        const wide=level(r.a,.08,.86), tight=level(r.b,.12,.88);
        const limit=Math.max(.52,2.25*r.coverage);
        function harmonic(a,b) {return 2*a*b/Math.max(1e-12,a+b);}
        const cache=new WeakMap();
        return (path,anchor)=>{
            const p=mask(path,cache.get(anchor));
            cache.set(path,p);
            let a=0,b=0,c=0,d=0,intersection=0,union=0;
            for (let i=0;i<size;i++) {
                a+=r.pixels[i]*Math.min(1,p.a[i]/wide);
                b+=p.pixels[i]*Math.min(1,r.a[i]/wide);
                c+=r.pixels[i]*Math.min(1,p.b[i]/tight);
                d+=p.pixels[i]*Math.min(1,r.b[i]/tight);
                intersection+=Math.min(r.a[i],p.a[i]);
                union+=Math.max(r.a[i],p.a[i]);
            }
            const mix=.46*harmonic(a/r.mass,b/p.mass)+.34*intersection/union+.2*harmonic(c/r.mass,d/p.mass);
            const ink=p.mass/r.mass;
            const fill=Math.max(.15,1-.85*Math.max(0,p.coverage-limit)/Math.max(.05,1-limit));
            const excess=Math.max(.06,1/(1+(1.2*Math.max(0,ink-1.38))**1.6));
            const small=Math.max(.22,Math.min(1,(Math.max(...path.bounds)/256-.04)/.2));
            const aspect=ref.bounds[0]*path.bounds[1]/(ref.bounds[1]*path.bounds[0]);
            const distortion=Math.max(.55,1-.26*Math.max(0,Math.max(aspect,1/aspect)-1.4));
            return (mix*fill*excess*small*distortion*Math.max(.12,Math.min(1,(ink/.48)**.9)))**.94;
        };
    }
    // Only rank proposals with this temporary objective, never an inspection.
    const ranking = suggestions && !inspect && !returnScore;
    const preferCenter = centerFirst && ranking;
    const preferCell = worstCellFirst && ranking;
    const projecting = projectAxis && ranking;
    const theta = (variant % 8) * Math.PI / 8;
    const ax = Math.cos(theta), ay = Math.sin(theta);
    const side = Math.floor(variant / 3) % 3 - 1;
    let areaScore;
    function samples(line) {
        const points=[{x:line[0][0]/100,y:line[0][1]/100}];
        const brush=v=>.029*(1.22-.52*Math.min(1,v/.0028));
        let velocity=0, dt=0;
        if (timed) points[0].width=brush(.0005)*.94;
        for (let i=1;i<line.length;i++) {
            const [a,b]=line[i-1], dx=line[i][0]-a, dy=line[i][1]-b;
            const n=Math.max(1,Math.ceil(Math.hypot(dx,dy)*344/700));
            for (let j=1;j<=n;j++) {
                const x=(a+dx*j/n)/100,y=(b+dy*j/n)/100,last=points.at(-1);
                const distance=Math.hypot(x-last.x,y-last.y);
                if (timed) dt+=Math.hypot(dx,dy)*3440/(speed*n);
                if (distance<.0025) continue;
                const point={x,y};
                if (timed) {
                    velocity=.65*velocity+.35*distance/Math.max(1,dt);
                    point.width=.45*last.width+.55*brush(velocity);
                    dt=0;
                }
                points.push(point);
            }
        }
        if (timed && points.length>=3) points.at(-1).width*=.8;
        return points;
    }
    // End and resume a stroke close to a skeleton mismatch. A gap shorter
    // than the fixed brush diameter can still produce continuous ink.
    function splitAt(lines,x,y,random) {
        let best=Infinity, selected;
        lines.forEach((line,i)=>{
            for (let j=1;j<line.length;j++) {
                const [a,b]=line[j-1], dx=line[j][0]-a, dy=line[j][1]-b;
                const len=Math.hypot(dx,dy);
                if (len<1.5) continue;
                const u=Math.min(1,Math.max(0,((x-a)*dx+(y-b)*dy)/(len*len)));
                const cx=a+u*dx, cy=b+u*dy;
                const distance=(x-cx)**2+(y-cy)**2+random()*6;
                if (distance<best) {
                    best=distance;
                    selected={i,j,cx,cy,ux:dx/len,uy:dy/len};
                }
            }
        });
        if (!selected || best>25) return false;
        const {i,j,cx,cy,ux,uy}=selected;
        const along=random()*2-1, across=random()*1.6-.8, gap=.15+random()*1.22;
        const tip=t=>[cx+ux*t-uy*across,cy+uy*t+ux*across].map(z=>Math.round(z*100)/100);
        const left=lines[i].slice(0,j), right=lines[i].slice(j);
        left.push(tip(along-gap));
        right.unshift(tip(along+gap));
        if ([left,right].some(line=>line.some(p=>p.some(v=>v<=0 || v>=100)) ||
            !line.some(([a,b])=>Math.hypot(a-line[0][0],b-line[0][1])>=.25))) return false;
        lines.splice(i,1,left,right);
        return true;
    }
    // Keep the original lines immutable so unchanged raster layers remain cached.
    function patchAt(trial,x,y,random) {
        let i,j;
        const jitter=radius=>radius*(2*random()-1);
        const round=v=>Math.round(100*v)/100;
        if (random()<.63) {
            const segment=[0,1].map(()=>[round(x+jitter(2.1)),round(y+jitter(2.1))]);
            if (Math.hypot(segment[0][0]-segment[1][0],segment[0][1]-segment[1][1])<.35) return false;
            if (segment.some(p=>p.some(v=>v<=0 || v>=100))) return false;
            trial.push(segment);
        } else {
            let distance=Infinity;
            trial.forEach((line,k)=>{
                for (let n=1;n<line.length;n++) {
                    const [a,b]=line[n-1],[u,v]=line[n];
                    if (Math.hypot(u-a,v-b)<1.2) continue;
                    const d=(x-(a+u)/2)**2+(y-(b+v)/2)**2+random()*8;
                    if (d<distance) {distance=d;i=k;j=n;}
                }
            });
            if (distance===Infinity) return false;
            const line=trial[i]=trial[i].slice(), t=.15+.7*random();
            const point=line[j-1].map((v,k)=>round(v+(line[j][k]-v)*t+jitter(1.1)));
            if (point.some(v=>v<=0 || v>=100)) return false;
            line.splice(j,0,point);
        }
        return true;
    }
    if (inverse && typeof inverse==="object") {
        // Fit all folded strokes jointly: changing one extreme point can
        // change the normalization of every other stroke.
        const {box, tips=false, center, region, weight=0}=inverse;
        const desired=new Set(target);
        const cache={path:new WeakMap(), ink:new WeakMap()}, memo=new WeakMap();
        function loss(lines) {
            const strokes=lines.map(line=>{
                if (!memo.has(line)) memo.set(line,samples(line));
                return memo.get(line);
            });
            const {path,wobble}=render({char,strokes,pathOnly:true,layers:cache});
            const missing=new Set(desired), errors=[];
            for (const p of features(path)) if (!missing.delete(p)) errors.push(p);
            for (const p of missing) errors.push(p);
            const aspect=Math.abs(Math.log((path.bounds[0]/path.bounds[1])/(ref.bounds[0]/ref.bounds[1])));
            const penalty=box ? 50*(Math.abs(path.bounds[0]-box[0])+Math.abs(path.bounds[1]-box[1])) : 80*aspect;
            // Junctions can have the right centerline on each arm but join
            // at the wrong pixel. First fit the solid mask in that region.
            const value=errors.length+100*wobble+penalty;
            const count=errors.length;
            if (weight && region) {
                const [left,top,right,bottom]=region;
                for (let y=top;y<=bottom;y++) for (let x=left;x<=right;x++) {
                    const k=y*128+x;
                    if ((path.pixels[k]>=115)!==(ref.pixels[k]>=115)) errors.push(k);
                }
            }
            return {lines,errors,count,path:inverse.boundary?path:null,value:value+weight*(errors.length-count)};
        }
        if (box && !tips) {
            const raw=render({char,strokes:paths.map(samples),pathOnly:true}).path;
            const scale=Math.max(...box)/Math.max(...raw.bounds);
            const center=raw.origin.map((o,k)=>Math.round(o+(raw.bounds[k]-box[k])/2)+box[k]/2);
            paths=paths.map(line=>line.map(point=>point.map((v,k)=>Math.round(
                (center[k]+scale*(2.56*v-raw.origin[k]-raw.bounds[k]/2))*100/2.56)/100)));
            // Allow for the round cap and antialiasing on the 256px canvas.
            for (let k=0;k<2;k++) for (const sign of [-1,1]) {
                const all=paths.flat().sort((a,b)=>sign*(b[k]-a[k]));
                const limit=center[k]+sign*(box[k]/2-(inverse.margin??4.18));
                for (const pt of all) if (sign*(pt[k]*2.56-limit)>0 || pt===all[0])
                    pt[k]=Math.round(limit*100/2.56)/100;
            }
        }
        // Thin a private copy after toggling one or two edge pixels. Keep
        // only changes that reduce the full skeleton difference. These are
        // search hints: all scored masks still come from the browser.
        function edgeHints(path,errors) {
            const pixels=Uint8Array.from(path.pixels,v=>v>=115?255:0);
            const delta=()=> {
                let n=desired.size;
                for (const p of features({pixels})) n+=desired.has(p)?-1:1;
                return n;
            };
            const hints=[];
            for (const q of errors.slice(0,12)) {
                const edge=[];
                for (let dy=-4;dy<=4;dy++) for (let dx=-4;dx<=4;dx++) {
                    if (dx*dx+dy*dy>18) continue;
                    const p=q+128*dy+dx;
                    if ([1,-1,128,-128].some(d=>pixels[p]!==pixels[p+d])) edge.push(p);
                }
                const count=hints.length;
                for (const p of edge) {
                    pixels[p]^=255;
                    if (delta()<errors.length) hints.push([p]);
                    pixels[p]^=255;
                }
                if (count!==hints.length) continue;
                for (const p of edge) for (const r of edge) {
                    if (r<=p || r-p>386 || Math.abs(r%128-p%128)>3) continue;
                    pixels[p]^=255;
                    pixels[r]^=255;
                    if (delta()<errors.length) hints.push([p,r]);
                    pixels[p]^=255;
                    pixels[r]^=255;
                }
            }
            return hints;
        }
        let seed=variant;
        const random=()=>((seed=(Math.imul(1664525,seed)+1013904223)>>>0)/4294967296);
        let best=loss(paths), current=best, attempts=0;
        const hints=inverse.boundary ? edgeHints(best.path,best.errors) : [];
        while (attempts<rounds && best.value>.1) {
            if (attempts%(tips?80:160)===0) current=best;
            const trial=current.lines.slice();
            let i=Math.floor(random()*trial.length), j=Math.floor(random()*trial[i].length);
            if (current.errors.length && random()<(tips?1:.8)) {
                const hint=hints.length && random()<.74 ? hints[Math.floor(random()*hints.length)] : null;
                const pixel=hint ? hint[Math.floor(random()*hint.length)] :
                    current.errors[Math.floor(random()*current.errors.length)];
                const unit=center ? Math.max(...box)/(104*2.56) : .675;
                const x=(center?.[0]??50)+(pixel%128-63.5)*unit;
                const y=(center?.[1]??50)+((pixel>>7)-63.5)*unit;
                // At a residual pixel, try a small additional stroke or split
                // the nearest segment so the rest of the arm stays fixed.
                if (inverse.patch && random()<.7) {
                    attempts++;
                    const remove=hint && current.path.pixels[pixel]>=115;
                    const move=split && random()<(remove ? .86 : .48) ? splitAt : patchAt;
                    if (!move(trial,x,y,random)) continue;
                    const next=loss(trial);
                    if (next.value<best.value) best=current=next;
                    else if (next.value<=current.value && random()<.055) current=next;
                    continue;
                }
                let min=Infinity;
                trial.forEach((line,k)=>line.forEach(([u,v],m)=>{
                    const d=(x-u)**2+(y-v)**2+random()*(region?13:tips?22:42);
                    if (d<min){min=d;i=k;j=m;}
                }));
            }
            const line=trial[i]=trial[i].slice();
            const amp=(tips?[.25,.5,.9,1.45]:[.12,.3,.5,.8])[attempts++%4];
            line[j]=line[j].map(v=>Math.round((v+(random()*2-1)*amp)*100)/100);
            if (tips && attempts%(region?5:2)===0) {
                const [x,y]=line[j];
                line.forEach(([a,b],k)=>{
                    if (k!==j && (x-a)**2+(y-b)**2<24 && random()<.66)
                        line[k]=[a,b].map(v=>Math.round((v+(random()*2-1)*amp*1.5)*100)/100);
                });
            }
            const next=loss(trial);
            if (next.value<current.value || (next.value===current.value && random()<.28)) current=next;
            if (next.value<best.value) best=next;
        }
        return {paths:best.lines,attempts,errors:best.errors.slice(0,best.count),hints};
    }
    if (inverse) {
        if (!timed || char!=="一" || paths.length!==1)
            throw Error("inverse search expects a timed single-stroke 一");
        const desired=new Set(target);
        function loss(line) {
            const {path,wobble}=render({char,strokes:[samples(line)],pathOnly:true});
            const pixels=features(path);
            let diff=desired.size+pixels.length;
            for (const k of pixels) if (desired.has(k)) diff-=2;
            // Keep the aspect ratio inside the scorer's flat region for 一.
            return diff+100*wobble+Math.max(0,path.bounds[1]-.14*path.bounds[0]);
        }
        let seed=variant;
        const random=()=>((seed=(Math.imul(1664525,seed)+1013904223)>>>0)/4294967296);
        let best=paths[0], value=loss(best), current=best, cost=value, attempts=0;
        while (attempts<rounds && value>0) {
            // Permit neutral steps on plateaus, periodically reset to the best.
            if (attempts%200===0) {current=best; cost=value;}
            const line=current.slice(), j=Math.floor(random()*line.length);
            const amplitude=[.1,.2,.45,.75][attempts++%4];
            line[j]=line[j].map((v,k)=>Math.round((v+(random()*2-1)*amplitude*(k?1:1.3))*100)/100);
            const next=loss(line);
            if (next<cost || (next===cost && random()<.27)) {current=line; cost=next;}
            if (next<value) {best=line; value=next;}
        }
        return {paths:[best],attempts};
    }
    const layers=variant && !(inspect && rule6) ? {path:new WeakMap(), ink:new WeakMap()} : null;
    const retained=new WeakMap();
    function sampled(line) {
        if (!layers) return samples(line);
        if (!retained.has(line)) retained.set(line,samples(line));
        return retained.get(line);
    }
    // Match site_routes.estimate at the chosen speed before ranking.
    // Otherwise a single overlong edit can invalidate a whole batch.
    const lengths=new WeakMap();
    function fits(lines) {
        if (strokeLimit && lines.length>Math.max(strokeLimit,paths.length)) return false;
        let remaining=(limit-.05*lines.length)*speed;
        let points=0;
        for (const line of lines) {
            if (!lengths.has(line)) {
                let length=0;
                for (let j=1;j<line.length;j++)
                    length+=3.44*Math.hypot(line[j][0]-line[j-1][0],line[j][1]-line[j-1][1]);
                lengths.set(line,length);
            }
            remaining-=lengths.get(line);
            if (pointLimit && (points+=sampled(line).length)>pointLimit) return false;
        }
        return remaining>=0;
    }
    // In the final stage, equal proxy scores can lead to different later edits.
    const reject = (value, floor) => plateau ? value < floor : value <= floor;
    // On 非 the two main verticals must remain separate.
    function centralGapFactor(pixels) {
        const mass = new Float64Array(128);
        const alpha = i => pixels[i] > 20 ? Math.fround(pixels[i]/255) : 0;
        for (let y=26; y<83; y++)
            for (let x=30; x<100; x++) mass[x]+=alpha(128*y+x);
        function axis(start,end) {
            let peak=start, total=0, sum=0;
            for (let x=start+1; x<end; x++) if (mass[x]>mass[peak]) peak=x;
            for (let x=peak-5; x<=peak+5; x++) {
                const w=Math.max(0,mass[x]-18);
                total+=w;
                sum+=x*w;
            }
            return total ? Math.round(sum/total) : -1;
        }
        const left=axis(35,63), right=axis(65,95);
        if (left<0 || right-left<13) return 1;
        let excess=0;
        for (let y=25; y<88; y++)
            for (let x=left+5; x<right-4; x++) excess+=alpha(128*y+x);
        return 1-.45*Math.max(0,Math.min(1,(excess-48)/70));
    }

    function evaluate(lines, floor=0, anchor=null) {
        if (budget && lines!==paths && !fits(lines)) return {value:0};
        const strokes=lines.map(sampled);
        if (reuseCanvas && layers && lines===paths) layers.base=new Set(strokes);
        const deferInk=cells && timed && !quick && !fixedPaper && floor>0;
        const rendered=render({char,strokes,layers,pathOnly:true,withBounds:timed && !quick && !deferInk && !fixedPaper});
        const {path,wobble}=rendered;
        const result=features(path,anchor);
        if (!result) return {value:0};
        let {parts,length,grid,bars,counts,persistent,points,active,original}=result;
        let disagreement=0;
        let loss=.8*Math.max(0,Math.abs(Math.log(length/target.length))-.11);
        let worst=0;
        for (let i=0;i<48;i+=3) {
            const cell=.28*Math.abs(grid[i+2]-target.grid[i+2])+
                .31*Math.hypot(grid[i]-target.grid[i],grid[i+1]-target.grid[i+1]);
            loss+=cell;
            if (projecting) {
                const orientation=ax*(grid[i]-target.grid[i])+ay*(grid[i+1]-target.grid[i+1]);
                worst+=mixMass ? Math.abs(.28*(grid[i+2]-target.grid[i+2])+.31*side*orientation)
                               : .31*Math.abs(orientation);
            } else if (preferCell) worst=Math.max(worst,cell);
        }
        if (projecting) loss=mixMass ? .28*loss+.82*worst : .23*loss+1.06*worst;
        else loss+=4*worst;
        let extra=Math.max(0,parts.length-target.parts.length);
        if (timed) {
            let change=0, total=0;
            for (let i=0;i<16;i++) {
                change+=Math.abs(target.counts[i]-counts[i]);
                total+=Math.max(target.counts[i],counts[i]);
            }
            const stretch=[0,1].map(k=>ratio(ref.bounds,k)/ratio(path.bounds,k));
            const aspect=Math.abs(Math.log(stretch[0]/stretch[1]));
            loss+=Math.max(0,change/Math.max(1,total)-.12)+barPenalty(target.bars,bars)
                +.36*Math.max(0,aspect-.12);
            if (variant>=7 || rule6) {
                // Agreement and placement can only decrease the layout score.
                if (reject(1-loss*(preferCenter ? .052 : 1-balance/2), floor)) return {value:0,grid};
                disagreement=agreementLoss(target.points,points,result);
                result.layoutLoss=loss;
                // When the two losses tie, a strict maximum can block both
                // edits. Briefly favor their mean before restoring the maximum.
                loss=projecting ? loss+(mixMass ? .22 : .17)*disagreement : preferCenter ? .052*loss+.948*disagreement : Math.max(loss,disagreement)+(preferCell ? .32 : plateau ? 0 : quick ? .004 : .035)*Math.min(loss,disagreement)
                    -balance*Math.abs(loss-disagreement)/2;
            }
            if (original && !anchor) {
                if (reject(1-loss, floor)) return {value:0,grid};
                parts=groups(original);
                extra=Math.max(0,parts.length-target.parts.length);
                if (extra) persistent=Math.max(0,groups(original,3).length-target.parts.length);
            }
            if (rule6 && char==="丸") {
                let hook=0, diagonal=0;
                for (let i=0;i<points.length;i+=5) {
                    const x=points[i]-39, y=points[i+1]-39;
                    if (x>6 && x<34 && y>-15 && y<28 && points[i+2]<-.3) {
                        hook++;
                        if (Math.abs(points[i+3])<.45) diagonal++;
                    }
                }
                loss+=.09*Math.min(1,hook/16)*Math.max(0,1-diagonal/15);
            }
            if (rule6 && char==="糸" && result.similarity<.9) {
                let left=0,right=0;
                for (let i=0;i<points.length;i+=5) if (points[i+1]>60) {
                    left=Math.min(left,points[i]-39);
                    right=Math.max(right,points[i]-39);
                }
                loss+=Math.min(1,(.9-result.similarity)/.08)*Math.min(.06,.005*Math.max(0,Math.abs(left+right)-4));
            }
            if (rule6 && loss<.1 && target.length>320) {
                if (reject(1-loss,floor)) return {value:0,grid};
                areaScore ??= rasterScorer();
                const weight=Math.min(1,(target.length-320)/170);
                loss+=weight*(.1-loss)*Math.min(.65,5*Math.max(0,(preferCenter ? .9197 : .92)-areaScore(path,anchor?.path)));
            }
            const split=extra && Math.min(.14,.035*(extra+persistent),.6*Math.max(0,.45-loss));
            // During a local search approximate ink extents by the fixed-width path.
            // A full uncached replay still checks both masks before adoption.
            // Placement penalties cannot rescue an already rejected grid fit.
            if (deferInk && reject((1-loss-split)*(1-wobble), floor)) return {value:0};
            const {origin,bounds}=deferInk ? render({char,strokes,layers,inkOnly:true}) : rendered;
            const box=quick || fixedPaper ? path.bounds : bounds;
            const offset=(quick || fixedPaper ? path.origin : origin).map((v,k)=>(v+box[k]/2-128)/256);
            const distance=Math.hypot(...offset.map(v=>Math.round(v*512)))/512;
            const scale=Math.hypot(...box)*Math.max(...ref.bounds)/(179.2*Math.hypot(...ref.bounds));
            let quantized=(scale<1?Math.floor:Math.ceil)(scale*1000);
            const gap=Math.abs(quantized-1000);
            if (fixedPaper && gap>100 && gap<440) {
                const relief=Math.floor(Math.min((gap-100)*(rule6 && quantized>1000 ? .55 : .35),(440-gap)/2));
                const span=Math.max(...box)*1000/179.2;
                quantized=quantized<1000 ? Math.min(quantized+relief,Math.ceil(span*Math.SQRT2))
                                         : Math.max(quantized-relief,Math.floor(span/Math.SQRT2));
            }
            const positionLoss=Math.max(0,distance-.02)/.1;
            const sizeLoss=Math.max(0,Math.abs(quantized-1000)/1000-.05)/.26;
            const penalty=v=>v*v*(fixedPaper ? Math.min(1,.25+v*v/3) : 1);
            const factor=fixedPaper && char==="非" ? centralGapFactor(path.pixels) : 1;
            const weight=rule6 ? .4+.6*Math.min(1,positionLoss/.8)**2 : 1;
            const value=factor*(1-loss-split)*(1-wobble)/(1+weight*penalty(positionLoss))/(1+penalty(sizeLoss));
            return {lines,parts,path,extra,value,offset,scale,active,grid,points,disagreement,
                moments:result.moments,thinMask:result.thinMask,layoutLoss:result.layoutLoss};
        }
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
                if (d>=best || d>(wide?324:100)) continue;
                const mid=a+Math.round(dx/2)+128*Math.round(dy/2);
                const cost=d+(255-ref.pixels[mid])*.12;
                if (cost<best) {best=cost; pair=[a,b];}
            }
        if (!pair) return null;
        const scale=Math.max(...path.bounds)/104;
        return pair.map(p=>[p%128,p>>7].map((v,k)=>round(
            (path.origin[k]+path.bounds[k]/2+(v-63.5)*scale)*100/256)));
    }
    // Work in scoring pixels. Sample a residual and project it back to the
    // nearest drawing segments, including interiors of long straight edges.
    if (align) {
        const original = evaluate(paths);
        const {bounds,origin} = original.path;
        const scale = Math.max(...bounds)/104;
        const paper = p => [p%128,p>>7].map((v,k)=>
            (origin[k]+bounds[k]/2+(v-63.5)*scale)/2.56);
        let seedLocal=variant;
        const rng=()=>((seedLocal=(Math.imul(seedLocal,1664525)+1013904223)>>>0)/4294967296);
        const seen=new Uint8Array(size);
        function mismatch(lines) {
            const {path,wobble}=render({char,strokes:lines.map(sampled),layers,pathOnly:true});
            if (path.bounds.some((v,i)=>v!==bounds[i]||path.origin[i]!==origin[i])) return null;
            const mask=new Uint8Array(size);
            for(let p=0;p<size;p++) mask[p]=path.pixels[p]>=115;
            const active=features(path,null,true);
            const errors=[];
            seen.fill(0);
            for (const p of active) {
                seen[p]=1;
                if (!target.thinMask[p]) errors.push(p);
            }
            for (const p of target.active) if (!seen[p]) errors.push(p);
            let ink=0;
            for (let p=0;p<size;p++) ink+=Math.abs(path.pixels[p]-ref.pixels[p]);
            const cost=errors.length+ink*.01/255+1800*wobble;
            return {errors,lines,cost,mask};
        }
        function nearby(lines, pixel) {
            const [x,y]=paper(pixel), choices=[];
            for (let i=0;i<lines.length;i++) {
                const line=lines[i];
                for (let j=1;j<line.length;j++) {
                    const [a,b]=line[j-1],dx=line[j][0]-a,dy=line[j][1]-b;
                    const t=Math.min(1,Math.max(0,((x-a)*dx+(y-b)*dy)/(dx*dx+dy*dy||1)));
                    const d=(x-a-t*dx)**2+(y-b-t*dy)**2;
                    if(d<=16) choices.push({i,j,t,d});
                }
            }
            return choices.sort((a,b)=>a.d-b.d).slice(0,6);
        }
        let win=mismatch(paths), current=win, choices=[];
        for(let step=0;step<align && win.errors.length;step++){
            const phase=step%120;
            if (!phase) {
                current=win;
                const error=win.errors[Math.floor(rng()*win.errors.length)];
                choices=nearby(win.lines,error);
            }
            if(!choices.length) continue;
            const {i,j,t}=choices[Math.floor(rng()**2*choices.length)];
            const trial=current.lines.slice(), line=trial[i]=trial[i].slice();
            if (j>=line.length) continue;
            let k=rng()<t?j:j-1;
            const amp=[.04,.09,.18,.32,.55,.9][step%6];
            const shift=[amp*(2*rng()-1),amp*(2*rng()-1)];
            const radius=step%5===0?100:step%3===0?2:0;
            if (step%7===0 && t>.1 && t<.9 && line.length===paths[i].length) {
                line.splice(j,0,line[j-1].map((v,a)=>round(v*(1-t)+t*line[j][a]+shift[a])));
            } else for(let n=0;n<line.length;n++) {
                if(Math.abs(n-k)>radius)continue;
                line[n]=line[n].map((v,a)=>round(v+shift[a]*(1-Math.abs(n-k)/(radius+1))));
            }
            if(!validEdit(line)||!fits(trial))continue;
            const next=mismatch(trial);
            if(!next)continue;
            const heat=(1-phase/120)**2*1.05+.004;
            if(next.cost<current.cost||rng()<Math.exp((current.cost-next.cost)/heat))current=next;
            if(next.cost<win.cost && groups(next.mask).length<=target.parts.length)win=next;
        }
        return win.lines;
    }
    // Let the isolated-stroke search use exactly the same sampler and thinning rules.
    if (typeof graph?.fitComponent === "function") return graph.fitComponent(samples, features);
    if (typeof graph?.fitAspect === "function")
        return graph.fitAspect({ref, features, sampled, fits, validEdit, layers, crossings, rasterScorer});
    let best=evaluate(paths);
    if (splitStrokes) {
        // Standard splits share one endpoint. In overlap mode we can move the
        // two ends independently along the interval between mouse samples.
        const nodes=splitStrokes==="nodes";
        const expanded=nodes || splitStrokes==="expanded";
        const overlap=expanded || splitStrokes==="overlap";
        const offsets=overlap ? [0,-2,2,-1,1,-4,4] : [0,-1,1,-2,2,-3,3];
        const ends=overlap ? [[0,1],[.25,.75],[.5,.5],[.75,.25],[1,0],[.7,1],[0,.3]] : [[0,0]];
        const minValue=best.value-(nodes ? .00175 : expanded ? .00125 : overlap ? .00085 : .0006);
        const maxLines=Math.min(strokeLimit,paths.length+(expanded ? 35 : overlap ? 18 : 22));
        let attempts=0;
        for (let pass=0;pass<(expanded ? 5 : overlap ? 4 : 3) && best.lines.length<maxLines;pass++) {
            const lines=best.lines.slice().sort((a,b)=>sampled(b).length-sampled(a).length);
            let cuts=0;
            for (const line of lines) {
                if (best.lines.length>=maxLines || (overlap && attempts>=(nodes ? 1500 : expanded ? 780 : 680))) break;
                // Nodes keep the original sample intervals on either side of the cut.
                const points=nodes ? line : sampled(line).map(q=>[q.x*100,q.y*100]);
                if (points.length<(expanded ? 6 : overlap ? 9 : 10)) {
                    if (nodes) continue;
                    break;
                }
                const index=best.lines.indexOf(line), mid=points.length>>1;
                const floor=Math.max(minValue,best.value-(nodes ? .00095 : expanded ? .00045 : overlap ? .00027 : .00021));
                let chosen;
                const margin=expanded ? 2 : 3;
                for (let i=0;i<(nodes ? points.length : offsets.length);i++) {
                    const d=nodes ? (i%2 ? -(i+1)/2 : i/2) : offsets[i];
                    const k=mid+d;
                    if (k<margin || k>=points.length-margin) continue;
                    const interpolate=t=>points[k].map((x,i)=>x+t*(points[k+1][i]-x));
                    for (const [end,start] of ends) {
                        const left=points.slice(0,k+1), right=points.slice(k+1);
                        if (end>0) left.push(interpolate(end));
                        if (start<1) right.unshift(start===0 ? points[k] : interpolate(start));
                        const out=best.lines.slice();
                        out.splice(index,1,left,right);
                        attempts++;
                        const trial=evaluate(out,floor,best);
                        if (trial.lines && trial.value>=floor && (!chosen || trial.value>chosen.value))
                            chosen=trial;
                        if (chosen && chosen.value>=best.value) break;
                    }
                    if (chosen && chosen.value>=best.value) break;
                }
                if (chosen) {
                    best=chosen;
                    cuts++;
                }
            }
            if (!cuts) break;
        }
        return best.lines;
    }
    if (scaleSeeds==="affine") {
        // Halton coordinates cover scale, aspect, translation and shear together.
        function radicalInverse(n, base) {
            let value=0, weight=1;
            while (n>0) {
                weight/=base;
                value+=(n%base)*weight;
                n=Math.floor(n/base);
            }
            return value;
        }
        const span=Math.max(...best.path.bounds);
        const candidates=[];
        for (let i=0;i<340;i++) {
            const n=i+1+variant%32749;
            const delta=(radicalInverse(n,2)*2-1)*(i%2 ? 1.2 : 4.2);
            const sx=1+delta/span, sy=sx+(radicalInverse(n,3)-.5)*.010;
            const dx=(radicalInverse(n,5)-.5)*.48, dy=(radicalInverse(n,7)-.5)*.48;
            const shx=(radicalInverse(n,11)-.5)*.005, shy=(radicalInverse(n,13)-.5)*.005;
            const lines=paths.map(line=>line.map(([x,y])=>[
                50+sx*(x-50)+dx+shx*(y-50), 50+sy*(y-50)+dy+shy*(x-50)
            ]));
            if (!lines.every(validEdit)) continue;
            const t=evaluate(lines);
            if (!t.lines || !Number.isFinite(t.layoutLoss+t.disagreement) ||
                t.value<.970 || t.disagreement>.0068) continue;
            candidates.push({delta,lines,cost:t.disagreement+.22*t.layoutLoss+.11*(1-t.value)});
        }
        candidates.sort((a,b)=>a.cost-b.cost);
        if (!candidates.length) return [];
        const first=candidates[0], second=candidates.find(p=>Math.abs(p.delta-first.delta)>1.1);
        return second ? [first.lines,second.lines] : [first.lines];
    }
    if (scaleSeeds) {
        // Try small changes relative to the current raster size. Keep only
        // one translation per scale pair, then select distinct widths.
        const span=Math.max(...best.path.bounds);
        const candidates=[];
        const broad=scaleSeeds==="wide";
        const range=broad ? 2 : 1;
        for (let i=broad ? -7 : -2;i<=(broad ? 6 : 2);i+=broad ? 1 : .5) for (let j=-range;j<=range;j+=.5) {
            if (broad ? Math.abs(i)<3 : !i && !j) continue;
            const sx=1+i/span, sy=sx+j/180;
            let local;
            for (let d=0;d<7;d++) {
                const dx=(d%3-1)*.14, dy=((d*2)%7-3)*.06;
                const lines=paths.map(line=>line.map(([x,y])=>
                    [50+(x-50)*sx+dx,50+(y-50)*sy+dy]));
                if (!lines.every(validEdit)) continue;
                const t=evaluate(lines);
                if (!t.lines || !Number.isFinite(t.disagreement+t.layoutLoss)) continue;
                const cost=t.disagreement+(broad ? .14 : .24)*t.layoutLoss+(broad ? .08 : .16)*(1-t.value);
                if (!local || cost<local.cost)
                    local={i,cost,lines,value:t.value,err:t.disagreement};
            }
            if (local && local.value>=.966 && local.err<=.0068) candidates.push(local);
        }
        const result=[], widths=new Set();
        for (const c of candidates.sort((a,b)=>a.cost-b.cost)) {
            if (widths.has(c.i)) continue;
            result.push(c.lines);
            widths.add(c.i);
            if (result.length===(broad ? 3 : 2)) break;
        }
        return result;
    }
    if (compact) {
        // Limit the cumulative loss against the original, even after many removals.
        const entry=best.value;
        const strokeFloor=entry-(deepCompact ? .00055 : .00025);
        const pointFloor=entry-(deepCompact ? .00068 : .00036);
        for (let i=best.lines.length-1;i>=0 && best.lines.length>1;i--) {
            if (best.lines[i].length>4) continue;
            const lines=best.lines.slice();
            lines.splice(i,1);
            const trial=evaluate(lines,strokeFloor,best);
            if (trial.value>=strokeFloor && trial.lines) best=trial;
        }
        for (let i=best.lines.length-1;i>=0;i--) {
            let line=best.lines[i];
            for (let k=line.length-1;k>=0 && line.length>2;k--) {
                const shorter=line.slice();
                shorter.splice(k,1);
                if (!validEdit(shorter) || sampled(shorter).length>=sampled(line).length) continue;
                const lines=best.lines.slice();
                lines[i]=shorter;
                const trial=evaluate(lines,pointFloor,best);
                if (trial.value>=pointFloor && trial.lines) {
                    best=trial;
                    line=shorter;
                }
            }
        }
        return {paths:best.lines, cell:best.layoutLoss>best.disagreement+.00065};
    }
    // Native proposals use a discretized brush. Recheck the complete change
    // and then each changed stroke, keeping the best combination.
    if (suggestions) {
        let whole=best;
        for (const lines of suggestions) {
            const trial=evaluate(lines,best.value);
            if (trial.value>whole.value) whole=trial;
            if (whole.value>=goal) return whole.lines;
        }
        for (const lines of suggestions) {
            for (let i=0;i<lines.length;i++) {
                if (lines[i].every((p,k)=>p[0]===best.lines[i][k][0] &&
                                           p[1]===best.lines[i][k][1])) continue;
                const trial=best.lines.slice();
                trial[i]=lines[i];
                const next=evaluate(trial,best.value,best);
                if (next.value>best.value) {
                    best=next;
                    if (layers?.base) layers.base.add(sampled(trial[i]));
                }
                if (best.value>=goal) return best.lines;
            }
        }
        return whole.value>best.value ? whole.lines : best.lines;
    }
    if (strokeLimit && best.lines.length>strokeLimit) {
        // Rank the marginal cost of dropping short touches and joining
        // adjacent strokes. Re-evaluate each edit against the current route.
        const choices=[];
        const edit=(lines,a,b,line)=>{
            const trial=lines.slice();
            if (b) trial[lines.indexOf(b)]=line;
            trial.splice(lines.indexOf(a),1);
            return trial;
        };
        function consider(a,b,line) {
            const next=evaluate(edit(paths,a,b,line),0,best);
            if (next.value) choices.push({a,b,line,value:next.value});
        }
        for (const a of paths) {
            if (a.length<=4) consider(a);
        }
        for (let i=0;i<paths.length;i++) {
            const a=paths[i];
            if (a.length>4) continue;
            let dist=2.2, pair;
            for (let j=0;j<paths.length;j++) {
                if (j===i || (j<i && paths[j].length<=4)) continue;
                const b=paths[j];
                for(const x of [a[0],a.at(-1)]) for(const y of [b[0],b.at(-1)]) {
                    const d=Math.hypot(x[0]-y[0],x[1]-y[1]);
                    if (d<dist) {dist=d;pair={x,y,b};}
                }
            }
            if (pair) {
                const {x,y,b}=pair;
                const first=x===a[0] ? a.slice().reverse() : a;
                const second=y===b[0] ? b : b.slice().reverse();
                const merged=first.concat(second);
                if (validEdit(merged)) consider(a,b,merged);
            }
        }
        choices.sort((a,b)=>b.value-a.value);
        for(const {a,b,line} of choices) {
            if (best.lines.length<=strokeLimit) break;
            if (!best.lines.includes(a) || (b && !best.lines.includes(b))) continue;
            const next=evaluate(edit(best.lines,a,b,line),0,best);
            if (next.value>0) best=next;
        }
        return best.lines;
    }
    if (fillGaps) {
        // Extend the edge of a stroke only where the reference has missing ink.
        // Search in normalized mask space, then undo the crop for the mouse path.
        const {bounds,origin}=best.path;
        const scale=Math.max(...bounds)/104;
        const project=(x,y)=>[x,y].map((v,i)=>round((origin[i]+bounds[i]/2+
            (v-63.5)*scale)/2.56));
        let seed=variant;
        const rng=()=>((seed=(Math.imul(seed,1664525)+1013904223)>>>0)/4294967296);
        // Reclaim input samples from nearly straight parts of the original
        // strokes. Keep the endpoints that control the normalization box.
        if (refine || repack) {
            const reduce=(line,tol)=>{
                const kept=[line[0]];
                for(let i=1;i<line.length-1;i++) {
                    const [x,y]=line[i], [a,b]=kept.at(-1), [u,v]=line[i+1];
                    const dx=u-a,dy=v-b;
                    const t=Math.max(0,Math.min(1,((x-a)*dx+(y-b)*dy)/(dx*dx+dy*dy||1)));
                    if (Math.hypot(x-a-dx*t,y-b-dy*t)>tol) kept.push(line[i]);
                }
                kept.push(line.at(-1));
                return kept.length<line.length && validEdit(kept) ? kept : line;
            };
            if (repack) {
                // Budget simplification per stroke. A single fragile endpoint
                // should not prevent reducing the rest of the character.
                const start=best;
                function simplify(i, simple) {
                    const saved=sampled(best.lines[i]).length-sampled(simple).length;
                    if (saved<1 || !validEdit(simple)) return;
                    const trial=best.lines.slice();
                    trial[i]=simple;
                    const floor=Math.max(start.value-.008,best.value-.000055*saved);
                    const next=evaluate(trial,floor,best);
                    if (next.value>=floor && next.path.bounds.every((v,k)=>
                        v===bounds[k] && next.path.origin[k]===origin[k])) {
                        best=next;
                        layers?.base?.add(sampled(simple));
                    }
                }
                for (const tol of [.5,.14]) {
                    for(let i=0;i<best.lines.length;i++) {
                        const line=best.lines[i];
                        if (line.length>2) simplify(i,reduce(line,tol));
                    }
                }
                // Long curves often include both a delicate hook and straight
                // runs. Simplify one window at a time, preserving its endpoints.
                for(let i=0;i<best.lines.length;i++) {
                    for(let end=best.lines[i].length-2;end>=7;end-=7) {
                        const line=best.lines[i];
                        const begin=Math.max(0,end-8);
                        const part=reduce(line.slice(begin,end+1),.32);
                        simplify(i,[...line.slice(0,begin),...part,...line.slice(end+1)]);
                    }
                }
                // Drop redundant pen lifts as well as redundant control points.
                for (let i=best.lines.length-1;i>=0 && best.lines.length>1;i--) {
                    if (best.lines[i].length>4) continue;
                    const trial=best.lines.slice();
                    trial.splice(i,1);
                    const next=evaluate(trial,best.value-.00008,best);
                    if (next.value>=best.value-.00008 && next.path.bounds.every((v,k)=>
                        v===bounds[k] && next.path.origin[k]===origin[k])) best=next;
                }
            } else for (const tol of [.45,.24,.1]) {
                const lines=paths.map(line=>reduce(line,tol));
                const next=evaluate(lines);
                if (next.value>best.value-.018 &&
                    next.path.bounds.every((v,i)=>v===bounds[i] && next.path.origin[i]===origin[i])) {
                    best=next;
                    if (layers) layers.base=new Set(lines.map(sampled));
                    break;
                }
            }
        }
        let missing=[],previous;
        for(let step=0; step<rounds && best.value<goal; step++) {
            const ink=best.path.pixels;
            if (previous!==ink) {
                previous=ink;
                missing=[];
                for(let i=0;i<size;i++) if (ref.pixels[i]-ink[i]>110) missing.push(i);
            }
            if (!missing.length) break;
            const p=missing[Math.floor(rng()*missing.length)], x=p%128,y=p>>7;
            let near=100,dx=0,dy=0;
            for(let a=-5;a<=5;a++) for(let b=-5;b<=5;b++) {
                const d=a*a+b*b;
                if (d<near && ink[p+a+128*b]>165) {near=d;dx=a;dy=b;}
            }
            if (!near || near>25) continue;
            const s=Math.sqrt(near);
            dx/=s;dy/=s;
            const depth=1.15+rng()*1.4;
            const cx=x+depth*dx,cy=y+depth*dy;
            const point=(d,t)=>project(cx+dx*d-dy*t,cy+dy*d+dx*t);
            const span=1+Math.floor(rng()*18);
            function extend(sign) {
                let t=0;
                while(t<span) {
                    const i=Math.round(x-sign*dy*(t+1))+128*Math.round(y+sign*dx*(t+1));
                    if (ref.pixels[i]<90 || ink[i]>200) break;
                    t++;
                }
                return sign*Math.max(.35,t);
            }
            const a=extend(-1),b=extend(1);
            const lines=[...best.lines,[point(0,a),point(0,b)]];
            if (rng()<.35) {
                const d=2.1+rng()*1.7;
                lines.push([point(d,a),point(d,b)]);
            }
            const trial=evaluate(lines,best.value,best);
            if (trial.value>best.value && trial.path.bounds.every((v,k)=>v===bounds[k] && trial.path.origin[k]===origin[k])) {
                if (layers?.base) for (const line of lines.slice(best.lines.length)) layers.base.add(sampled(line));
                best=trial;
            }
        }
        return best.lines;
    }

    if (priority==="auto") {
        const losses=Array.from({length:16},(_,cell)=>{
            const i=3*cell;
            return .28*Math.abs(best.grid[i+2]-target.grid[i+2])+
                .31*Math.hypot(best.grid[i]-target.grid[i],best.grid[i+1]-target.grid[i+1]);
        });
        priority=Array.from(losses.keys()).sort((a,b)=>losses[b]-losses[a]).slice(0,4);
    }
    if (pixelStep) return solvePixels(best);
    // Discrete response matrix: each column records exactly which thinned
    // pixels flip for one coordinate displacement. Solve for a sparse set
    // of columns, then render the combination to check nonlinear effects.
    function solvePixels(base) {
        const truth=new Set(target.active), current=new Set(base.active);
        const errors=s=>s.active.reduce((n,p)=>n+(truth.has(p)?-1:1),truth.size);
        const initial=errors(base), pool=[];
        let winner=base, remaining=initial, seed=variant;
        const rng=()=>((seed=(Math.imul(seed,1664525)+1013904223)>>>0)/4294967296);
        function consider(s) {
            if (!s.lines) return;
            const n=errors(s);
            if (n<initial && (s.value>winner.value || (s.value===winner.value && n<remaining))) {
                winner=s;
                remaining=n;
            }
        }
        paths.forEach((line,i)=>line.forEach(([x,y],j)=>{
            for (const [u,v] of [[1,0],[-1,0],[0,1],[0,-1]]) {
                const point=[round(x+pixelStep*u),round(y+pixelStep*v)];
                const trial=paths.slice();
                trial[i]=line.slice();
                trial[i][j]=point;
                if (!validEdit(trial[i])) continue;
                const s=evaluate(trial,base.value-.012);
                if (!s.lines || s.value<base.value-.012 ||
                    s.path.bounds.some((b,k)=>b!==base.path.bounds[k])) continue;
                const actual=new Set(s.active);
                const flips=base.active.filter(p=>!actual.has(p)).concat(s.active.filter(p=>!current.has(p)));
                if (!flips.length) continue;
                consider(s);
                pool.push({i,j,point,flips,d:errors(s)-initial,
                    grid:s.grid.map((x,k)=>x-base.grid[k]),loss:s.disagreement-base.disagreement});
            }
        }));
        if (!pool.length) return paths;
        for (let run=0;run<64;run++) {
            const weight=[.00001,.00004,.0001,.00025][run%4];
            const chosen=new Set(), used=new Set(), taken=new Set();
            const grid=base.grid.map((v,k)=>v-target.grid[k]);
            let loss=base.disagreement, delta=0, low=0, solution=[];
            function cost() {
                let g=0;
                for(let k=0;k<48;k+=3) g+=.31*Math.hypot(grid[k],grid[k+1])+.28*Math.abs(grid[k+2]);
                return Math.max(g,loss)+.02*Math.min(g,loss)+weight*delta;
            }
            let value=cost();
            low=value;
            const steps=pool.length*14;
            for(let t=0;t<steps;t++) {
                const e=pool[Math.floor(rng()*pool.length)], sign=chosen.has(e)?-1:1;
                const id=paths[e.i][e.j];
                if (sign===1 && (taken.has(id)||e.flips.some(p=>used.has(p)))) continue;
                function shift(a) {
                    for(let k=0;k<48;k++) grid[k]+=a*e.grid[k];
                    loss+=a*e.loss;
                    delta+=a*e.d;
                }
                shift(sign);
                const next=cost();
                if(next>value && rng()>Math.exp((value-next)/(.00018*(1-t/steps)**2))) {
                    shift(-sign);
                    continue;
                }
                value=next;
                const op=sign===1?"add":"delete";
                chosen[op](e);
                taken[op](id);
                for(const p of e.flips) used[op](p);
                if (value<low && delta<0) {
                    low=value;
                    solution=[...chosen];
                }
            }
            if (!solution.length) continue;
            const trial=paths.map(l=>l.slice());
            for (const {i,j,point} of solution) trial[i][j]=point;
            if (trial.every(validEdit)) consider(evaluate(trial));
        }
        return winner.lines;
    }
    // Thin reference strokes can be separate even though the original ink
    // is connected. Try small caps near the gap before moving entire edges.
    if (joinGaps) {
        for (let pass=0;pass<5 && best.extra;pass++) {
            const {parts,path}=best, candidates=[];
            for (let i=1;i<parts.length;i++) for (let j=0;j<i;j++) {
                let pair=null, min=605;
                for (const a of parts[i]) for (const b of parts[j]) {
                    const dx=b%128-a%128,dy=(b>>7)-(a>>7),d=dx*dx+dy*dy;
                    if (d>576) continue;
                    const mid=a+Math.round(dx/2)+128*Math.round(dy/2);
                    const cost=d+(255-ref.pixels[mid])*.12;
                    if (cost<min) {min=cost;pair={a,dx,dy,d,cost};}
                }
                if (pair) candidates.push(pair);
            }
            let winner=best;
            const scale=Math.max(...path.bounds)/104;
            for (const {a,dx,dy,d} of candidates.sort((a,b)=>a.cost-b.cost).slice(0,5)) {
                const len=Math.sqrt(d);
                const point=(u,v)=>[0,1].map(k=>round((path.origin[k]+path.bounds[k]/2+
                    ((k ? a>>7 : a%128)-63.5+((k?dy:dx)*u+(k?dx:-dy)*v)/len)*scale)/2.56));
                for (const gap of [.55,1.25,Math.max(.55,len-5),len]) {
                    for (const off of [-1,0,1]) for (const across of [0,-1,1,-2,2]) {
                        const mid=len/2+off;
                        const line=[point(mid-gap/2,across),point(mid+gap/2,across)];
                        if (!validEdit(line)) continue;
                        const trial=evaluate([...best.lines,line],winner.value);
                        if (trial.value>winner.value && trial.extra<best.extra) winner=trial;
                    }
                }
            }
            if (winner===best) break;
            best=winner;
        }
        return best.lines;
    }
    if (inspect) return rule6 ? Math.min(99.95,best.value*100) : best.value*100;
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
    for (let i=0;i<5 && !caps && !diagonal && !residual && !folds && best.extra;i++) {
        const line=bridge(best);
        if (!line) break;
        const next=evaluate([...best.lines,line]);
        if (next.extra>=best.extra) break;
        best=next;
    }
    let seed=char.codePointAt(0)+(fine?1000003:0)+(restart?7919:0)+(wide?35023:0)+variant*137813;
    const random=()=>((seed=(Math.imul(seed,1664525)+1013904223)>>>0)/4294967296);
    // Move the nearest control point toward a missing pixel or away from
    // excess ink. Draw distance and brush radius use normalized paper units.
    function inkMove(state, step) {
        const {path,lines}=state;
        if (!state.edgeErrors) {
            state.edgeErrors=[];
            for (let i=0;i<size;i++) {
                const diff=ref.pixels[i]-path.pixels[i];
                if (Math.abs(diff)>96) state.edgeErrors.push(i);
            }
        }
        const errors=state.edgeErrors;
        if (!errors.length) return null;
        const p=errors[Math.floor(random()*errors.length)];
        const scale=Math.max(...path.bounds)/104;
        const x=(path.origin[0]+path.bounds[0]/2+(p%128-63.5)*scale)/2.56;
        const y=(path.origin[1]+path.bounds[1]/2+((p>>7)-63.5)*scale)/2.56;
        let dist=Infinity,i,j;
        for (let a=0;a<lines.length;a++) {
            const line=lines[a];
            for (let b=0;b<line.length;b++) {
                const d=(line[b][0]-x)**2+(line[b][1]-y)**2+random()*.9;
                if (d<dist) {dist=d;i=a;j=b;}
            }
        }
        const trial=lines.slice();
        const line=trial[i]=lines[i].slice();
        const dx=x-line[j][0], dy=y-line[j][1];
        const missing=ref.pixels[p]>path.pixels[p];
        const gain=(missing?1:-1)*(.09+random()**2*1.22)/Math.max(.25,Math.hypot(dx,dy));
        if (!missing && step%7===0 && lines.length>1) {
            if (line.length===2) {
                trial.splice(i,1);
                return trial;
            }
            line.splice(j,1);
        } else {
            const radius=step%3===0 ? 2 : 0;
            for (let k=Math.max(0,j-radius);k<=Math.min(line.length-1,j+radius);k++) {
                const weight=gain/(1+Math.abs(k-j));
                line[k]=[round(line[k][0]+dx*weight),round(line[k][1]+dy*weight)];
            }
        }
        return validEdit(line) ? trial : null;
    }
    if (polish) {
        for (let step=0;step<rounds && best.value<goal;step++) {
            let trial;
            if (repack && step%5<2) trial=inkMove(best,step);
            else if (step%4===0) trial=cellMove(best,step);
            else if (step%4===1) trial=mismatchMove(best,step);
            else {
                const i=Math.floor(random()*best.lines.length);
                trial=best.lines.slice();
                const line=trial[i]=trial[i].slice();
                const j=Math.floor(random()*line.length);
                if (step%7===2 && line.length>2) line.splice(j,1);
                else {
                    const amount=[.16,.42,.85,1.35][(step>>2)%4];
                    const dx=(random()*2-1)*amount,dy=(random()*2-1)*amount;
                    for(let k=0;k<line.length;k++) if (k===j || step%4===3)
                        line[k]=[round(line[k][0]+dx),round(line[k][1]+dy)];
                }
                if (!validEdit(line)) continue;
            }
            if (!trial) continue;
            const next=evaluate(trial,best.value,best);
            if (next.value>best.value) {
                if (layers?.base) for (const line of trial) layers.base.add(sampled(line));
                best=next;
            }
        }
        return best.lines;
    }
    const base=best.lines;
    if (timed && !quick) {
        const {offset,scale}=best;
        for (const factor of [1,1/scale,...[.96,.98,1.02,1.04].map(v=>v/scale)]) {
            const moved=base.map(line=>line.map(p=>p.map((v,k)=>round(50+(v-50-100*offset[k])*factor))));
            const next=evaluate(moved);
            if (next.value>best.value) best=next;
        }
    }
    // Map a missing reference skeleton pixel and its nearest drawn neighbor
    // back to paper coordinates, then pull a nearby control point toward it.
    function guidedMove(state, step) {
        const {path,active,lines}=state;
        if (!state.missing) {
            const drawn=new Set(active);
            state.missing=target.active.filter(p=>!drawn.has(p));
        }
        if (!state.missing.length) return null;
        const p=state.missing[Math.floor(random()*state.missing.length)];
        let nearest, dist=Infinity;
        for (const q of active) {
            const d=(q%128-p%128)**2+((q>>7)-(p>>7))**2;
            if (d<dist) {dist=d;nearest=q;}
        }
        if (!nearest) return null;
        const unit=Math.max(...path.bounds)/104;
        const xy=[nearest%128,nearest>>7];
        const at=xy.map((v,k)=>(path.origin[k]+path.bounds[k]/2+(v-63.5)*unit)*100/256);
        let i=0,j=0,minimum=Infinity;
        lines.forEach((line,k)=>line.forEach(([x,y],m)=>{
            const d=(x-at[0])**2+(y-at[1])**2+random()*32;
            if (d<minimum) {minimum=d;i=k;j=m;}
        }));
        const factor=[.12,.3,.6,1,.04,.2][step%6]*unit*100/256/Math.sqrt(dist);
        const move=[p%128,p>>7].map((v,k)=>(v-xy[k])*factor);
        const trial=lines.slice(), line=trial[i]=lines[i].slice();
        line[j]=line[j].map((v,k)=>round(v+move[k]));
        return trial;
    }
    // A short transverse segment can keep the skeleton from shrinking at a round tip.
    function capMove(lines) {
        const i=Math.floor(random()*lines.length), reverse=random()<.5;
        const line=lines[i].slice();
        if (reverse) line.reverse();
        const [x,y]=line[0];
        const next=line.find(([u,v])=>Math.hypot(u-x,v-y)>=1);
        if (!next) return null;
        const length=Math.hypot(next[0]-x,next[1]-y);
        const dx=(next[0]-x)/length, dy=(next[1]-y)/length;
        const along=random()*.9-.6, across=(random()<.5?-1:1)*(.25+random()*1.65);
        const point=(u,v)=>[round(x+u*dx-v*dy),round(y+u*dy+v*dx)];
        const split=random();
        const entry=[point(along,across*split),point(along+random()*.3,across*(split-1))];
        if (entry.some(p=>p.some(v=>v<=0 || v>=100))) return null;
        line.splice(0,1,...entry);
        const trial=lines.slice();
        trial[i]=reverse?line.reverse():line;
        return trial;
    }
    // Split a slanted segment near a missing skeleton pixel. Keep both ends
    // in place and move the new point across the stroke, not along it.
    function diagonalMove(state,step) {
        const {lines,active,path}=state;
        if (!state.segments) {
            const drawn=new Set(active);
            const scale=Math.max(...path.bounds)/104;
            const missing=target.active.filter(p=>!drawn.has(p)).map(p=>
                [p%128,p>>7].map((v,k)=>(path.origin[k]+path.bounds[k]/2+(v-63.5)*scale)/2.56));
            const segments=[];
            lines.forEach((line,i)=>{
                for (let j=1;j<line.length;j++) {
                    const [x,y]=line[j-1], dx=line[j][0]-x, dy=line[j][1]-y;
                    const len=Math.hypot(dx,dy);
                    if (len<2 || Math.min(Math.abs(dx),Math.abs(dy))<.38*len) continue;
                    for (const [u,v] of missing) {
                        const t=((u-x)*dx+(v-y)*dy)/(len*len);
                        const d=((u-x)*dy-(v-y)*dx)/len;
                        if (t>=0 && t<=1 && Math.abs(d)<1.65)
                            segments.push({i,j,x,y,dx,dy,t,d,len});
                    }
                }
            });
            state.segments=segments;
        }
        if (!state.segments.length) return null;
        const {i,j,x,y,dx,dy,t,d,len}=state.segments[Math.floor(random()*state.segments.length)];
        // A short overdraw can change one edge of the thinned diagonal.
        if (step%3!==2) {
            const patch=[0,1].map(()=>[x+t*dx,y+t*dy].map(v=>round(v+random()*4-2)));
            if (patch.flat().some(v=>v<=0 || v>=100) ||
                Math.hypot(patch[0][0]-patch[1][0],patch[0][1]-patch[1][1])<.3) return null;
            return [...lines,patch];
        }
        const u=Math.max(.18,Math.min(.82,t+.4*(random()-.5)));
        const offset=(step%2 ? random()*2-1 : d)*[.24,.45,.7,1][(step>>1)%4]/len;
        const point=[round(x+u*dx+offset*dy),round(y+u*dy-offset*dx)];
        if (point.some(v=>v<=0 || v>=100)) return null;
        const trial=lines.slice();
        trial[i]=lines[i].slice();
        trial[i].splice(j,0,point);
        return trial;
    }
    // Sample a cell by squared loss, then edit a nearby segment. Recompute
    // weights after each accepted move because a single edit affects neighbors.
    function cellMove(state, step) {
        const {path,lines,grid}=state;
        if (!state.weights) {
            let total=0;
            state.weights=Array.from({length:16},(_,cell)=>{
                const i=3*cell;
                const mass=.28*Math.abs(grid[i+2]-target.grid[i+2]);
                const angle=.31*Math.hypot(grid[i]-target.grid[i],grid[i+1]-target.grid[i+1]);
                // Priority cells retain a sampling floor as their residual shrinks.
                if (priority) return total+=(priority.includes(cell) ? 6 : 1)*(.00025+mass+angle)**2;
                return total+=(mass+angle)**2;
            });
        }
        const pick=random()*state.weights[15];
        const cell=state.weights.findIndex(w=>w>=pick);
        const unit=Math.max(...path.bounds)/104/2.56;
        const at=[cell%4,cell>>2].map((v,k)=>{
            const stretch=ratio(ref.bounds,k)/ratio(path.bounds,k);
            const delta=(v-1.5+random()-random())*26/Math.min(1.28,Math.max(1/1.28,stretch));
            return (path.origin[k]+path.bounds[k]/2)/2.56+(delta+.5)*unit;
        });
        let i,j,dist=Infinity;
        lines.forEach((line,l)=>line.forEach(([x,y],m)=>{
            const d=(x-at[0])**2+(y-at[1])**2+random()*18;
            if (d<dist) {dist=d;i=l;j=m;}
        }));
        const trial=lines.slice(), point=lines[i][j];
        if (budget && step%7===6) {
            // Free time for later edits by pruning redundant control points.
            if (lines[i].length===2) {
                if (trial.length===1) return null;
                trial.splice(i,1);
            } else {
                const line=trial[i]=lines[i].slice();
                line.splice(j,1);
                if (!line.some(p=>Math.hypot(p[0]-line[0][0],p[1]-line[0][1])>=.25)) return null;
            }
            return trial;
        }
        if (step%5===4) {
            const move=random()<.25 ? splitAt : patchAt;
            return move(trial,...point,random) ? trial : null;
        }
        const line=trial[i]=lines[i].slice();
        const other=line[j===0 ? 1 : j-1];
        const angle=Math.atan2(point[1]-other[1],point[0]-other[0])+
            (step%3===0 ? 0 : Math.PI/2);
        const amount=(random()*2-1)*[.06,.25,.7,1.4][step%4];
        const offset=[amount*Math.cos(angle),amount*Math.sin(angle)];
        const radius=step%3===1 ? 1 : 0;
        for (let k=Math.max(0,j-radius);k<=Math.min(j+radius,line.length-1);k++)
            line[k]=line[k].map((v,axis)=>round(v+offset[axis]*(k===j?1:.5)));
        if (line.some(p=>p.some(v=>v<=0 || v>=100)) ||
            !line.some(p=>Math.hypot(p[0]-line[0][0],p[1]-line[0][1])>=.25)) return null;
        return trial;
    }
    // Sample a reference point by its local mismatch in position and direction.
    function mismatchMove(state,step) {
        if (!state.targets) {
            const a=target.points,b=state.points;
            let total=0;
            state.targets=[];
            for (let i=0;i<a.length;i+=5) {
                let dist=Infinity,nearest=0;
                for (let j=0;j<b.length;j+=5) {
                    const d=(a[i]-b[j])**2+(a[i+1]-b[j+1])**2+
                        25*((a[i+2]-b[j+2])**2+(a[i+3]-b[j+3])**2);
                    if (d<dist) {dist=d;nearest=j;}
                }
                if (!dist) continue;
                total+=a[i+4]*Math.min(100,dist);
                state.targets.push({i,j:nearest,total});
            }
        }
        const last=state.targets.at(-1);
        if (!last) return null;
        const pick=random()*last.total;
        const {i,j}=state.targets.find(t=>t.total>=pick);
        const {path,lines,points}=state;
        const unit=Math.max(...path.bounds)/104/2.56;
        const at=[0,1].map(k=>(path.origin[k]+path.bounds[k]/2)/2.56+
            ((points[j+k]-39)/Math.min(1.28,Math.max(1/1.28,ratio(ref.bounds,k)/ratio(path.bounds,k)))+.5)*unit);
        let l,m,dist=Infinity;
        lines.forEach((line,u)=>line.forEach(([x,y],v)=>{
            const d=(x-at[0])**2+(y-at[1])**2+random()*28;
            if (d<dist) {dist=d;l=u;m=v;}
        }));
        const trial=lines.slice();
        if (step%6===0) return patchAt(trial,...at,random) ? trial : null;
        const line=trial[l]=lines[l].slice();
        const factor=unit*(.05+random()*.8);
        const angle=.5*Math.atan2(target.points[i+3],target.points[i+2]);
        const turn=(random()-.5)*1.4;
        const delta=[0,1].map(k=>factor*(target.points[i+k]-points[j+k])+
            turn*(k ? Math.cos(angle) : -Math.sin(angle)));
        line[m]=line[m].map((v,k)=>round(v+delta[k]));
        if (line[m].some(v=>v<=0 || v>=100) ||
            !line.some(p=>Math.hypot(p[0]-line[0][0],p[1]-line[0][1])>=.25)) return null;
        return trial;
    }
    // Predict how edits on different strokes compensate in the 4x4 grid.
    function pairMove(state,trial,next) {
        if (!next.grid || trial.length!==state.lines.length) return null;
        const i=trial.findIndex((line,k)=>line!==state.lines[k]);
        if (i<0) return null;
        const delta=next.grid.map((v,k)=>v-state.grid[k]);
        if (!delta.some(v=>Math.abs(v)>1e-7)) return null;
        state.pool ??= [];
        let winner,low=Infinity;
        for (const edit of state.pool) {
            if (i===edit.i) continue;
            let cost=0;
            for (let k=0;k<48;k+=3) {
                const x=next.grid[k]+edit.delta[k]-target.grid[k];
                const y=next.grid[k+1]+edit.delta[k+1]-target.grid[k+1];
                cost+=.31*Math.sqrt(x*x+y*y)+.28*Math.abs(next.grid[k+2]+edit.delta[k+2]-target.grid[k+2]);
            }
            if (cost<low) {low=cost;winner=edit;}
        }
        state.pool.push({i,line:trial[i],delta});
        if (state.pool.length>64) state.pool.shift();
        if (!winner || 1-low<state.value-.00025) return null;
        const pair=trial.slice();
        pair[winner.i]=winner.line;
        return pair;
    }
    // Nudge a single point, including the interior of a long segment.
    function microMove(state, step) {
        const trial=state.lines.slice();
        const i=Math.floor(random()*trial.length);
        const line=trial[i]=trial[i].slice();
        const j=Math.floor(random()*line.length);
        let p=line[j];
        if (j && random()<.45 && Math.hypot(p[0]-line[j-1][0],p[1]-line[j-1][1])>2) {
            const t=.15+.7*random();
            p=p.map((v,k)=>line[j-1][k]*t+(1-t)*v);
            line.splice(j,0,p);
        }
        const scale=[.07,.18,.42,.85,1.2][(step>>2)%5];
        line[j]=p.map(v=>round(v+scale*(2*random()-1)));
        return trial;
    }
    function validEdit(line) {
        return line.every(p=>p.every(v=>v>0 && v<100)) &&
            line.some(p=>Math.hypot(p[0]-line[0][0],p[1]-line[0][1])>=.25);
    }
    // Convert the normalized reference skeleton to the current paper coordinates.
    function paperSkeleton(state) {
        const {path}=state;
        if (!state.skeleton) {
            const scale=Math.max(...path.bounds)/104/2.56;
            state.skeleton=target.active.map((_,i)=>{
                const [x,y]=[0,1].map(k=>(path.origin[k]+path.bounds[k]/2)/2.56+
                    ((target.points[5*i+k]-39)/Math.min(1.28,Math.max(1/1.28,ratio(ref.bounds,k)/ratio(path.bounds,k)))+.5)*scale);
                return {x,y,u:target.points[5*i+2],v:target.points[5*i+3]};
            });
        }
        return state.skeleton;
    }
    // Rebuild part of a segment along a missing local reference tangent.
    function bendMove(state) {
        const {lines}=state;
        if (!state.hints) {
            const drawn=new Set(state.active);
            const skeleton=paperSkeleton(state);
            state.hints=[];
            for (let i=0;i<target.active.length;i++) {
                if (drawn.has(target.active[i])) continue;
                const angle=.5*Math.atan2(target.points[5*i+3],target.points[5*i+2]);
                const {x,y}=skeleton[i];
                const u=Math.cos(angle),v=Math.sin(angle);
                const opts=[];
                lines.forEach((line,l)=>{
                    for (let j=1;j<line.length;j++) {
                        const [a,b]=line[j-1], dx=line[j][0]-a,dy=line[j][1]-b;
                        const len=Math.hypot(dx,dy);
                        if (len<1.6 || Math.abs(dx*u+dy*v)<.72*len) continue;
                        const t=Math.min(1,Math.max(0,((x-a)*dx+(y-b)*dy)/(len*len)));
                        if ((x-a-t*dx)**2+(y-b-t*dy)**2<3.6)
                            opts.push({l,j,a,b,dx,dy,len,t,sign:Math.sign(dx*u+dy*v)});
                    }
                });
                if (opts.length) state.hints.push({x,y,u,v,opts});
            }
        }
        if (!state.hints.length) return null;
        const {x,y,u,v,opts}=state.hints[Math.floor(random()*state.hints.length)];
        const {l,j,a,b,dx,dy,len,t,sign}=opts[Math.floor(random()*opts.length)];
        const trial=lines.slice(),line=trial[l]=lines[l].slice();
        const r=Math.min(.5+random()*1.8,len*.35);
        const offset=(random()-.5)*1.3, strength=.25+.8*random();
        const start=t*len<r ? j-1 : j;
        const end=(1-t)*len<r ? j+1 : j;
        const points=[];
        for (const along of [-r,r]) {
            const s=Math.min(1,Math.max(0,t+along/len));
            const px=a+s*dx,py=b+s*dy;
            points.push([round(px+strength*(x+sign*along*u-offset*v-px)),
                         round(py+strength*(y+sign*along*v+offset*u-py))]);
        }
        line.splice(start,end-start,...points);
        return trial;
    }
    // Refit a full pen-down path. Preserve the order of passes through folds
    // by sampling arc length, then fit the normal component to the skeleton.
    function rebuildStroke(state) {
        const {lines}=state;
        const skeleton=paperSkeleton(state);
        const index=Math.floor(random()*lines.length), old=lines[index];
        const dist=[0];
        for (let i=1;i<old.length;i++)
            dist.push(dist[i-1]+Math.hypot(old[i][0]-old[i-1][0],old[i][1]-old[i-1][1]));
        const length=dist.at(-1);
        if (length<.25) return null;
        const count=Math.ceil(length/(1.4+random()*4));
        const strength=.1+.95*random(), offset=(random()-.5)*1.25;
        const start=(random()-.5)*1.6, end=(random()-.5)*1.6;
        const line=[];
        let j=1;
        for (let i=0;i<=count;i++) {
            const d=length*i/count;
            while (j<old.length-1 && (dist[j]<d || dist[j]===dist[j-1])) j++;
            const len=dist[j]-dist[j-1];
            if (!len) return null;
            const dx=(old[j][0]-old[j-1][0])/len, dy=(old[j][1]-old[j-1][1])/len;
            const s=d-dist[j-1]+(i===0 ? start : i===count ? end : 0);
            const x=old[j-1][0]+s*dx,y=old[j-1][1]+s*dy;
            let sum=0,weight=0;
            for (const p of skeleton) {
                const a=p.x-x,b=p.y-y,r=a*a+b*b;
                if (r>10) continue;
                const align=p.u*(dx*dx-dy*dy)+p.v*2*dx*dy;
                if (align<0) continue;
                const w=(10-r)*(align+.1);
                sum+=w*(b*dx-a*dy);
                weight+=w;
            }
            const shift=offset+(weight ? strength*sum/weight : 0);
            line.push([round(x-shift*dy),round(y+shift*dx)]);
        }
        const trial=lines.slice();
        trial[index]=line;
        return trial;
    }
    // Project an existing stroke onto the nearest extracted guide segments.
    // Keep both passes of a folded stroke in their original order.
    function guideMove(state) {
        const trial=state.lines.slice(), i=Math.floor(random()*trial.length);
        const strength=.1+.85*random(), offset=(random()-.5)*1.4;
        const line=trial[i].map(([x,y])=>{
            let best=16, result=[x,y];
            for (const guide of guides) {
                for (let j=1;j<guide.length;j++) {
                    const [a,b]=guide[j-1], u=guide[j][0]-a, v=guide[j][1]-b;
                    const n=u*u+v*v;
                    if (!n) continue;
                    const t=Math.max(0,Math.min(1,((x-a)*u+(y-b)*v)/n));
                    const dx=a+t*u-x, dy=b+t*v-y;
                    const d=dx*dx+dy*dy;
                    if (d>=best) continue;
                    best=d;
                    result=[round(x+strength*dx-offset*v/Math.sqrt(n)),
                            round(y+strength*dy+offset*u/Math.sqrt(n))];
                }
            }
            return result;
        });
        trial[i]=line;
        return trial;
    }
    // Translate and rotate short spans together. Opposing movements on
    // adjacent samples change the local direction with little mass change.
    function spanMove(state) {
        const trial=state.lines.slice(), index=Math.floor(random()*trial.length);
        const line=trial[index]=trial[index].slice();
        const mid=Math.floor(random()*line.length), r=1+Math.floor(random()*4);
        const angle=random()*Math.PI*2, scale=.08+random()*.8;
        const mode=random()<.5 ? 1 : 0;
        for (let k=Math.max(0,mid-r); k<=Math.min(line.length-1,mid+r); k++) {
            const w=mode ? (k-mid)/r : 1-Math.abs(k-mid)/(r+1);
            line[k]=[round(line[k][0]+w*scale*Math.cos(angle)),
                     round(line[k][1]+w*scale*Math.sin(angle))];
        }
        return trial;
    }
    // Approximate the joint effect of many edits on independent spans. Grid
    // deltas are additive only locally, so render every finalist again.
    function combine(state, propose=null) {
        const pool=[], seen=new Set(), n=state.lines.length;
        const base=state.grid.map((v,k)=>v-target.grid[k]);
        let winner=state;
        function improves(candidate) {
            return candidate.value>winner.value && (!priority ||
                (candidate.layoutLoss<state.layoutLoss && candidate.disagreement<state.disagreement));
        }
        for (let step=0;step<rounds;step++) {
            const trial=propose ? propose(step) : priority && step%7<4 ? cellMove(state,step) :
                coupled && step%4===0 ? spanMove(state) :
                guides && step%4===0 ? guideMove(state) :
                rebuild && step%2===0 ? rebuildStroke(state) :
                redraw && step%5<2 ? bendMove(state) : refine && step%4===3 ? microMove(state,step) :
                step%3===0 ? mismatchMove(state,step>>1) :
                step%3===1 ? cellMove(state,step) : guidedMove(state,step);
            if (!trial || trial.length<n || trial.length>n+1) continue;
            const index=trial.findIndex((line,k)=>line!==state.lines[k]);
            if (index<0 || (index<n && trial.length!==n)) continue;
            if (refine && !validEdit(trial[index])) continue;
            const next=evaluate(trial,state.value-.008,state);
            if (!next.lines || next.value<state.value-.008) continue;
            if (next.value>winner.value) {
                const checked=evaluate(trial,winner.value);
                if (improves(checked)) winner=checked;
            }
            if (winner.value>=goal) return winner;
            const delta=next.grid.map((v,k)=>v-state.grid[k]);
            if (!delta.some(v=>Math.abs(v)>1e-8)) continue;
            // Edits in other cells can leave all three legacy samples unchanged.
            // Keep distinct residuals for joint fitting, even on short strokes.
            const key=diverse ? next.grid.join(",")+":"+next.disagreement :
                next.grid[0]+next.grid[22]+next.grid[47];
            if (seen.has(key)) continue;
            seen.add(key);
            const px=trial[index].find((p,j)=>p!==state.lines[index]?.[j]) ?? trial[index][0];
            const line=trial[index], original=state.lines[index]||[];
            let left=0,right=0;
            while (left<original.length && original[left]===line[left]) left++;
            while (right<original.length-left && original.at(-1-right)===line.at(-1-right)) right++;
            pool.push({index,line,delta,loss:next.disagreement-state.disagreement,px,
                left,end:original.length-right,insert:line.slice(left,line.length-right)});
        }
        if (pool.length<2) return winner;
        function cost(grid,loss) {
            let total=0;
            for (let k=0;k<48;k+=3)
                total+=.31*Math.sqrt(grid[k]**2+grid[k+1]**2)+.28*Math.abs(grid[k+2]);
            if (priority) {
                const excess=Math.max(0,total-state.layoutLoss,loss-state.disagreement);
                return Math.max(total,loss)+.12*Math.min(total,loss)+excess;
            }
            return Math.max(total,loss)+.04*Math.min(total,loss);
        }
        const scratch=new Float64Array(48);
        for (let run=0;run<(graph?.kind==="mixed" ? 48 : 16);run++) {
            const grid=base.slice(), chosen=new Map();
            let loss=state.disagreement, current=cost(grid,loss), low=current, edits=[];
            const steps=pool.length*16;
            for (let t=0;t<steps;t++) {
                const edit=pool[Math.floor(random()*pool.length)];
                // A folded line can have several independent edits. Reserve short
                // spans and forbid overlaps in the original index space.
                const slot=edit.index===n ? edit : redraw ? edit.index*10000+Math.floor(edit.left/3) : edit.index;
                if (redraw && edit.index<n) {
                    let clash=false;
                    for (const [k,e] of chosen) {
                        if (k!==slot && e.index===edit.index && edit.left<=e.end+1 && e.left<=edit.end+1) {
                            clash=true; break;
                        }
                    }
                    if (clash) continue;
                }
                if (run%2 && !chosen.has(slot)) {
                    let conflict=false;
                    for (const other of chosen.values()) {
                        if ((edit.px[0]-other.px[0])**2+(edit.px[1]-other.px[1])**2<36) {conflict=true;break;}
                    }
                    if (conflict) continue;
                }
                const prev=chosen.get(slot), add=prev===edit ? null : edit;
                const nextLoss=loss+(add?.loss??0)-(prev?.loss??0);
                for (let k=0;k<48;k++) scratch[k]=grid[k]+(add?add.delta[k]:0)-(prev?prev.delta[k]:0);
                const value=cost(scratch,nextLoss);
                const heat=(run%3===0?.00015:.00045)*(1-t/steps)**3;
                if (value>current && random()>Math.exp((current-value)/heat)) continue;
                if (add) chosen.set(slot,edit);
                else chosen.delete(slot);
                grid.set(scratch);
                loss=nextLoss;
                current=value;
                if (value<low) {
                    low=value;
                    edits=Array.from(chosen.values());
                }
            }
            const trial=state.lines.slice();
            if (redraw) edits.sort((a,b)=>b.left-a.left);
            for (const e of edits) {
                if (e.index===n) trial.push(e.line);
                else if (!redraw) trial[e.index]=e.line;
                else {
                    if (trial[e.index]===state.lines[e.index]) trial[e.index]=trial[e.index].slice();
                    trial[e.index].splice(e.left,e.end-e.left,...e.insert);
                }
            }
            if (redraw && !trial.every(validEdit)) continue;
            const next=evaluate(trial,winner.value);
            if (improves(next)) winner=next;
            if (winner.value>=goal) break;
        }
        if (refine && winner.value<goal) {
            // Rebase unused edits on the best rendered combination. Several
            // distinct combinations can have nearly identical estimated loss.
            for (let pass=0;pass<3;pass++) {
                const origin=winner;
                const residual=winner.grid.map((v,k)=>v-target.grid[k]);
                const choices=[];
                for (const edit of pool) {
                    if (edit.index<n && winner.lines[edit.index]!==state.lines[edit.index]) continue;
                    if (edit.index===n && winner.lines.includes(edit.line)) continue;
                    for (let k=0;k<48;k++) scratch[k]=residual[k]+edit.delta[k];
                    choices.push({edit,score:cost(scratch,winner.disagreement+edit.loss)});
                }
                choices.sort((a,b)=>a.score-b.score);
                for (const {edit} of choices.slice(0,10)) {
                    const trial=origin.lines.slice();
                    if (edit.index===n) trial.push(edit.line);
                    else trial[edit.index]=edit.line;
                    const next=evaluate(trial,winner.value);
                    if (improves(next)) winner=next;
                    if (winner.value>=goal) return winner;
                }
                if (winner===origin) break;
            }
        }
        return winner;
    }
    // Match reference edges to rendered centerline pixels in the same
    // aspect-corrected space as agreementLoss. Keep knot ownership fixed
    // for one sweep, then re-estimate it on the next full replay.
    if (graph?.kind==="smooth") {
        // Shorten small zigzags while preserving endpoints and sharp corners.
        for (const gain of [.7,.32,.12,.04]) {
            for (let l=0;l<paths.length;l++) for (let m=1;m<paths[l].length-1;m++) {
                const line=best.lines[l], a=line[m-1], b=line[m], c=line[m+1];
                const u=Math.hypot(b[0]-a[0],b[1]-a[1]),v=Math.hypot(c[0]-b[0],c[1]-b[1]);
                if (!u || !v || (b[0]-a[0])*(c[0]-b[0])+(b[1]-a[1])*(c[1]-b[1])<0) continue;
                const p=b.map((x,k)=>round(x+gain*((v*a[k]+u*c[k])/(u+v)-x)));
                const trial=best.lines.slice();
                trial[l]=line.slice();
                trial[l][m]=p;
                if (!validEdit(trial[l])) continue;
                const next=evaluate(trial,best.value);
                if (next.value>=best.value) best=next;
            }
        }
        return best.lines;
    }
    if (graph) {
        const owners=new Map();
        graph.groups.forEach((g,k)=>g.forEach((p,i)=>owners.set(p,{k,i})));
        const groups=graph.groups.map(()=>[]);
        const pts=best.points, refPts=target.points;
        const unit=Math.max(...best.path.bounds)/104/2.56;
        const stretch=[0,1].map(k=>Math.min(1.28,Math.max(1/1.28,
            ratio(ref.bounds,k)/ratio(best.path.bounds,k))));
        const matches=best.active.map((p,i)=>{
            let nearest=-1, cost=100;
            for (let j=0;j<refPts.length;j+=5) {
                const dx=refPts[j]-pts[5*i],dy=refPts[j+1]-pts[5*i+1];
                const d=dx*dx+dy*dy+25*((refPts[j+2]-pts[5*i+2])**2+
                    (refPts[j+3]-pts[5*i+3])**2);
                if (d<cost) {cost=d; nearest=j;}
            }
            const owner=owners.get(target.active[nearest/5]);
            const pos=[0,1].map(k=>(best.path.origin[k]+best.path.bounds[k]/2)/2.56+
                ((pts[5*i+k]-39)/stretch[k]+.5)*unit);
            const delta=[0,1].map(k=>(refPts[nearest+k]-pts[5*i+k])*unit/stretch[k]);
            return {owner,pos,delta};
        });
        paths.forEach((line,l)=>line.forEach(([x,y],m)=>{
            let distance=25, match;
            for (const r of matches) {
                const d=(x-r.pos[0])**2+(y-r.pos[1])**2;
                if (d<distance) { distance=d; match=r; }
            }
            if (match?.owner) groups[match.owner.k].push({l,m,...match.owner,delta:match.delta});
        }));
        const active=groups.filter(g=>g.length);
        if (!active.length) return paths;
        // Each deformation uses its own scalar in the local tangent frame.
        // A window on a curved edge follows the bend instead of rotating its chord.
        function shape(step) {
            const g=active[step%active.length], epoch=Math.floor(step/active.length);
            const pivot=g[Math.floor(random()*g.length)], edge=graph.groups[pivot.k];
            const center=epoch<5 ? (edge.length-1)/2 : pivot.i;
            const radius=epoch<5 ? edge.length/2 : 3+random()*edge.length*.6;
            const mode=epoch%5, amount=(random()<.5?-1:1)*(.03+random()**2*.75);
            const trial=best.lines.slice();
            for (const {l,m,i} of g) {
                if (joint && l!==pivot.l) continue;
                const t=(i-center)/radius;
                if (Math.abs(t)>1) continue;
                const a=edge[Math.max(0,i-4)], b=edge[Math.min(edge.length-1,i+4)];
                const dx=(b%128)-(a%128), dy=(b>>7)-(a>>7), len=Math.hypot(dx,dy);
                if (!len) continue;
                const normal=[1,0,t,1-t*t,0][mode], tangent=[0,1,0,0,t][mode];
                const s=amount*(epoch<5?1:Math.min(1,3*(1-Math.abs(t))))/len;
                const [x,y]=best.lines[l][m];
                if (trial[l]===best.lines[l]) trial[l]=trial[l].slice();
                trial[l][m]=[round(x+s*(dx*tangent-dy*normal)),round(y+s*(dy*tangent+dx*normal))];
            }
            return trial;
        }
        if (graph.kind==="shape" && joint) return combine(best,shape).lines;
        function propose(step) {
            const g=active[step%active.length], epoch=Math.floor(step/active.length);
            const edge=graph.kind==="edge";
            const pivot=g[Math.floor(random()*g.length)], center=pivot.i;
            const radius=joint ? 1+random()**2*15 : edge && epoch%3 ? 4+random()*18 : Infinity;
            const gain=epoch===0 ? 1 : random()*.85;
            const angle=random()*Math.PI*2, size=epoch===0 ? 0 : .03+random()**2*.52;
            const offset=[Math.cos(angle)*size,Math.sin(angle)*size];
            const trial=best.lines.slice();
            const mean=[0,1].map(k=>g.reduce((v,r)=>v+r.delta[k],0)/g.length);
            for (const {l,m,i,delta} of g) {
                if (joint && l!==pivot.l) continue;
                const w=Math.max(0,1-Math.abs(i-center)/radius);
                if (!w) continue;
                if (trial[l]===best.lines[l]) trial[l]=trial[l].slice();
                trial[l][m]=trial[l][m].map((v,k)=>round(v+w*(offset[k]+gain*(edge?delta:mean)[k])));
            }
            return trial;
        }
        if (graph.kind==="mixed") {
            // Let shape and residual edits compensate each other across edges.
            return combine(best,step=>step%3===0 ? shape(Math.floor(step/3)) :
                step%3===1 ? propose(step) : step%2 ? microMove(best,step) : cellMove(best,step)).lines;
        }
        if (joint) return combine(best,propose).lines;
        for (let step=0;step<rounds && best.value<goal;step++) {
            const trial=graph.kind==="shape" ? shape(step) : propose(step);
            if (!trial.every(validEdit)) continue;
            const next=evaluate(trial,best.value);
            if (next.value>best.value) best=next;
        }
        return best.lines;
    }
    if (joint) {
        const winner=combine(best);
        return returnScore ? {paths:winner.lines,score:winner.value*100} : winner.lines;
    }
    for (let step=0;step<rounds;step++) {
        let trial=null;
        if (balance && step===Math.floor(rounds*.4)) {
            balance=0;
            best=evaluate(best.lines);
        }
        if (cells) {
            trial=cause==="agreement" && step%4!==3 ? mismatchMove(best,step) : cellMove(best,step);
            if (!trial) continue;
        }
        else if (residual) {
            if (!best.errors) {
                const actual=new Set(best.active), desired=new Set(target.active);
                best.errors=target.active.filter(p=>!actual.has(p)).concat(best.active.filter(p=>!desired.has(p)));
            }
            if (!best.errors.length) break;
            const pixel=best.errors[Math.floor(random()*best.errors.length)];
            const {origin,bounds}=best.path;
            const at=[pixel%128,pixel>>7].map((v,k)=>
                (origin[k]+bounds[k]/2+(v-63.5)*Math.max(...bounds)/104)/2.56);
            trial=best.lines.slice();
            const move=split ? splitAt : patchAt;
            if (!move(trial,at[0],at[1],random)) continue;
        }
        else if (diagonal) trial=diagonalMove(best,step);
        else if (caps) trial=capMove(best.lines);
        else if (guided && step%4!==3) trial=guidedMove(best,step);
        if ((caps || diagonal) && !trial) continue;
        if (!trial && !fine && step<4) {
            const scale=[1.025,1.05,.975,1.015][step];
            trial=base.map(line=>line.map(p=>p.map(v=>round(50+(v-50)*scale))));
        } else if (!trial) {
            trial=best.lines.slice();
            const i=focus.length && step%3
                ? focus[Math.floor(random()*focus.length)]
                : Math.floor(random()*(wide?trial.length:paths.length));
            const line=trial[i]=trial[i].slice(), j=Math.floor(random()*line.length);
            const amplitude=variant>=10 ? [.04,.17,.35,.6,.02,.25,.09,1][step%8] : variant ? [.15,.45,1.4,.7,.25,2][step%6] : fine ? [.35,.65,1,.5][step%4] : 1;
            const move=[random()*2-1,random()*2-1].map(d=>d*amplitude);
            const radius=variant && step%3===0 ? 0 : 1;
            for (let k=Math.max(0,j-radius);k<=Math.min(j+radius,line.length-1);k++)
                line[k]=line[k].map((v,axis)=>round(v+move[axis]*(k===j?1:.3)));
        }
        let next=evaluate(trial,best.value);
        if (cause && next.value<best.value) {
            const pair=pairMove(best,trial,next);
            if (pair) next=evaluate(pair,best.value);
        }
        if (next.value>best.value || (plateau && step%(cause ? 23 : 3)===0 && next.value===best.value)) {
            best=next;
            if (fine && !balance && best.value>=goal) break;
        }
    }
    return best.lines;
}
