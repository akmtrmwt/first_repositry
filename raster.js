// Render recorded normalized points in an isolated Chromium page.
({strokes, char, pathOnly=false, withBounds=false, inkOnly=false, wobbleOnly=false, layers=null}) => {
    const middle = (a,b) => a.map((v,i) => (v+b[i])/2);
    const distance = (a,b) => Math.hypot(a[0]-b[0],a[1]-b[1]);
    let turns = 0, reversal = 0;
    function drawStrokes(ctx, fixed, lines) {
        function dot(x,y,radius) {
            ctx.beginPath();
            ctx.arc(x,y,radius,0,2*Math.PI);
            ctx.fill();
        }
        for (const stroke of lines) {
            const points = stroke.map(p => [256*p.x,256*p.y,256*(fixed || p.width)]);
            if (!points.length) continue;
            let from = points[0], last, direction = [0,0], turn = 0;
            if (points.length === 1) {
                if (ctx) dot(from[0],from[1],Math.max(1.2,from[2]/2));
                continue;
            }
            for (let i=1; i<points.length; i++) {
                const end = i+1 === points.length;
                const to = end ? points[i] : middle(points[i], points[i+1]);
                const control = end ? middle(from,to) : points[i];
                const length = distance(from,control)+distance(control,to);
                const w0 = Math.max(1.5, from[2]), w1 = Math.max(1.5, to[2]);
                const count = Math.max(1,Math.ceil(length/Math.max(.9,.22*Math.min(w0,w1))));
                for (let j=0; j<=count; j++) {
                    const t = j/count, s = 1-t;
                    const coord = k => s*s*from[k]+2*s*t*control[k]+t*t*to[k];
                    const x = coord(0), y = coord(1);
                    if (ctx) dot(x,y,Math.max(.8,(w0+(w1-w0)*t)/2));
                    if (!fixed) continue;
                    if (!last) last = [x,y];
                    const dx = x-last[0], dy = y-last[1], len = Math.hypot(dx,dy);
                    if (len < 5) continue;
                    const next = (direction[0]*dy-direction[1]*dx)/len;
                    reversal += Math.max(0,-next*turn-.04);
                    turns++;
                    direction = [dx/len,dy/len];
                    last = [x,y];
                    turn = next;
                }
                from = to;
            }
        }
    }
    function raster(fixed) {
        // Offline inverse search reuses two work surfaces. Base strokes stay
        // cached separately, and edited strokes are composited immediately.
        const work = layers?.base && typeof OffscreenCanvas !== "undefined"
            ? n => new OffscreenCanvas(n,n).getContext("2d",{willReadFrequently:true})
            : surface;
        const ctx = layers ? (layers.buffer ??= work(256)) : surface(256);
        if (layers) ctx.clearRect(0,0,256,256);
        if (layers) {
            // Candidate ranking only. Compositing layers can round edge alpha
            // differently, so finalists always go through uncached rendering.
            const cache = fixed ? layers.path : layers.ink;
            for (const stroke of strokes) {
                let layer = cache.get(stroke);
                if (!layer) {
                    // The quadratic curve stays inside its control polygon.
                    // Pad by the maximum brush radius plus antialiasing.
                    let left=256, top=256, right=0, bottom=0;
                    for (const p of stroke) {
                        const r=Math.max(2,128*(fixed || p.width))+2;
                        left=Math.min(left,Math.floor(256*p.x-r));
                        top=Math.min(top,Math.floor(256*p.y-r));
                        right=Math.max(right,Math.ceil(256*p.x+r));
                        bottom=Math.max(bottom,Math.ceil(256*p.y+r));
                    }
                    const size = Math.max(1,right-left,bottom-top);
                    const temp = layers.base && !layers.base.has(stroke) && size<=256;
                    const part = temp ? (layers.temp ??= work(256)) : work(size);
                    if (temp) {
                        part.resetTransform();
                        part.clearRect(0,0,size,size);
                    }
                    part.translate(-left,-top);
                    const t = turns, r = reversal;
                    drawStrokes(part, fixed, [stroke]);
                    layer = {canvas:part.canvas, left,top, turns:turns-t, reversal:reversal-r};
                    if (temp) {
                        ctx.drawImage(part.canvas,0,0,size,size,left,top,size,size);
                        continue;
                    }
                    cache.set(stroke, layer);
                } else {
                    turns += layer.turns;
                    reversal += layer.reversal;
                }
                ctx.drawImage(layer.canvas,layer.left,layer.top);
            }
        } else {
            drawStrokes(ctx, fixed, strokes);
        }
        return normalize(ctx,104,128,layers?.base ? (layers.out ??= work(128)) : null);
    }
    const loss = () => Math.min(.32,2*Math.max(0,reversal/Math.max(12,turns)-.007));
    // Scaling checks individual strokes before rendering the complete candidate.
    if (wobbleOnly) {
        drawStrokes(null, .029, strokes);
        return {wobble: loss()};
    }
    if (inkOnly) return raster(null);
    if (withBounds) {
        const {origin,bounds}=raster(null);
        return {path:raster(.029), wobble:loss(), origin, bounds};
    }
    if (pathOnly) return {path:raster(.029), wobble:loss()};
    const ref = render(char,'"Bimoji Klee"',104);
    const ink = raster(null), path = raster(.029);
    const pack = item => ({...item, pixels:Array.from(item.pixels)});
    return {ref:pack(ref), ink:pack(ink), path:pack(path),
            wobble:loss()};
}
