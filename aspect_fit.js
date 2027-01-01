// Use the ordinary sampler and thinning rules on the entire glyph. Keep
// candidates on one integer crop size while fitting the skeleton.
(render, options) => {
    const search = (/* SEARCH */);
    const {char, paths, polish, variant, rounds, strokeLimit, bounds: [width, height]} = options;
    return search(render, {...options, graph: {fitAspect}});

    function fitAspect({ref, features, sampled, fits, validEdit, layers, crossings, rasterScorer}) {
        let gold = options.guidePixels ?? features(ref, null, true);
        const target = new Uint8Array(128 * 128);
        for (const p of gold) target[p] = 1;
        let seed = variant;
        const rand = () => (seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0) / 4294967296;
        const pick = items => items[Math.floor(rand() * items.length)];

        // Scaling can add samples to nearly straight segments. Try omitting
        // interior controls in order of deviation per saved input. Recompute
        // the actual sample count and wobble before accepting each removal.
        function shorten(lines) {
            const edits = [];
            for (let i = 0; i < lines.length; i++) {
                const line = lines[i];
                for (let j = 1; j + 1 < line.length; j++) {
                    const a = line[j-1], p = line[j], b = line[j+1];
                    const dx = b[0]-a[0], dy = b[1]-a[1];
                    const t = ((p[0]-a[0])*dx + (p[1]-a[1])*dy) / (dx*dx + dy*dy);
                    if (!(t > 0 && t < 1)) continue;
                    const error = Math.hypot(p[0]-a[0]-t*dx, p[1]-a[1]-t*dy);
                    if (error > .42) continue;
                    const short = line.slice();
                    short.splice(j, 1);
                    const saved = sampled(line).length - sampled(short).length;
                    if (saved > 0) edits.push({i, a, p, b, cost: error/saved});
                }
            }
            edits.sort((x, y) => x.cost - y.cost);
            for (const {i, a, p, b} of edits) {
                const line = lines[i], j = line.indexOf(p);
                // Skip adjacent edits whose error estimate is now stale.
                if (line[j-1] !== a || line[j+1] !== b) continue;
                const short = line.slice();
                short.splice(j, 1);
                if (!validEdit(short) || sampled(short).length >= sampled(line).length) continue;
                if (render({char, strokes: [sampled(short)], wobbleOnly: true}).wobble > 0) continue;
                lines[i] = short;
                if (fits(lines)) break;
            }
        }

        let adjustX = 0, adjustY = 0;
        function evaluate(lines) {
            if (!fits(lines)) return null;
            const {path, wobble} = render({char, strokes: lines.map(sampled), pathOnly: true, layers});
            if (wobble > 0) return null;
            if (path.bounds[0] !== width || path.bounds[1] !== height) {
                // Resampling can shorten the extremal stroke. Feed the measured
                // size error back into the next proposal, independently per axis.
                if (options.correctScale) {
                    const adjust = (v, gap) => Math.min(8, Math.max(-8, v + .7 * gap));
                    adjustX = adjust(adjustX, width - path.bounds[0]);
                    adjustY = adjust(adjustY, height - path.bounds[1]);
                }
                return null;
            }
            const active = features(path, null, true);
            const hits = new Uint8Array(128 * 128);
            const errors = [];
            for (const p of active) {
                hits[p] = 1;
                if (!target[p]) errors.push(p);
            }
            for (const p of gold) if (!hits[p]) errors.push(p);
            return {lines, errors, origin: path.origin, bounds: path.bounds, pixels: path.pixels};
        }

        // Rule 6 counts groups of at least 32 ink pixels joined within
        // two pixels. The normalized mask has a blank border.
        function components(pixels) {
            const labels = new Int32Array(pixels.length);
            const steps = [-256, -129, -128, -127, -2, -1, 1, 2, 127, 128, 129, 256];
            let count = 0;
            for (let p = 0; p < pixels.length; p++) {
                if (pixels[p] < 115 || labels[p]) continue;
                const queue = [p];
                labels[p] = -1;
                for (let i = 0; i < queue.length; i++) {
                    for (const step of steps) {
                        const q = queue[i] + step;
                        if (!labels[q] && pixels[q] >= 115) {
                            labels[q] = -1;
                            queue.push(q);
                        }
                    }
                }
                if (queue.length >= 32) {
                    count++;
                    for (const q of queue) labels[q] = count;
                }
            }
            return {count, labels};
        }

        // Probe short strokes beside gaps of up to five pixels.
        // Only accept a real redraw with the same skeleton and fewer groups.
        function reconnect(base) {
            let {count, labels} = components(base.pixels);
            if (count < 2 || count <= components(ref.pixels).count) return null;
            // A short touch uses two samples. If the budget is full,
            // release redundant strokes before trying the real touch.
            const placeholder = [[50, 50], [50.32, 50]];
            if (base.lines.length >= strokeLimit || !fits(base.lines.concat([placeholder]))) {
                const original = base;
                // Try up to three overlapping strokes. Keep some spare
                // capacity for subsequent crossing and coverage repairs.
                for (let pass = 0; pass < 3 && base.lines.length > 1; pass++) {
                    let reduced = null, least = Infinity;
                    for (let i = 0; i < base.lines.length; i++) {
                        const samples = sampled(base.lines[i]).length;
                        if (samples > 6) continue;
                        const lines = base.lines.filter((_, k) => k !== i);
                        if (lines.length >= strokeLimit || !fits(lines.concat([placeholder]))) continue;
                        const trial = evaluate(lines);
                        if (!trial || trial.errors.length || components(trial.pixels).count !== count) continue;
                        // Favor extra input headroom when ink differences are small.
                        let loss = -264 * samples;
                        for (let p = 0; p < trial.pixels.length; p++)
                            loss += Math.abs(trial.pixels[p] - ref.pixels[p]);
                        if (loss < least) {
                            reduced = trial;
                            least = loss;
                        }
                    }
                    if (!reduced) break;
                    base = reduced;
                    if (layers) layers.base = new Set(base.lines.map(sampled));
                }
                if (base === original) return null;
                labels = components(base.pixels).labels;
            }
            const scale = Math.max(width, height) / 104;
            // Enumerate one half of the annulus 2 < distance <= 5.
            // The component test itself still uses radius two.
            // Keep the original search first. A crowded narrow gap must
            // not consume the entire budget for another pair of components.
            for (const radius of [3, 4, 5]) {
                const steps = [];
                for (let dy = 0; dy <= radius; dy++) {
                    for (let dx = dy ? -radius : 1; dx <= radius; dx++) {
                        const d2 = dx * dx + dy * dy;
                        if (d2 > (radius - 1) ** 2 && d2 <= radius ** 2) steps.push(128 * dy + dx);
                    }
                }
                let attempts = 0;
                positions: for (let p = 0; p < labels.length; p++) {
                    if (labels[p] <= 0) continue;
                    for (const step of steps) {
                        const q = p + step;
                        if (!(labels[q] > 0) || labels[p] === labels[q]) continue;
                        const probes = radius >= 4 ? 200 : 100;
                        for (let j = 0; j < probes; j++) {
                            if (++attempts > rounds) break positions;
                            const anchor = j % 2 ? p : q;
                            const angle = j * 2.39996, radius = 3.6 * Math.sqrt(j / probes);
                            const u = (anchor & 127) - 63.5 + radius * Math.cos(angle);
                            const v = (anchor >> 7) - 63.5 + radius * Math.sin(angle);
                            const x = (base.origin[0] + width / 2 + u * scale) / 2.56;
                            const y = (base.origin[1] + height / 2 + v * scale) / 2.56;
                            const dx = .16 * Math.cos(3 * angle), dy = .16 * Math.sin(3 * angle);
                            const dot = [[x-dx, y-dy], [x+dx, y+dy]];
                            if (!validEdit(dot)) continue;
                            const trial = evaluate(base.lines.concat([dot]));
                            if (trial && !trial.errors.length && components(trial.pixels).count < count)
                                return trial;
                        }
                    }
                }
            }
            return null;
        }

        // Use the same crossing counts as the main search.
        // Preserve the exact skeleton while reducing horizontal and vertical
        // crossing differences beyond the rule-6 allowance.
        function repair(lines) {
            const wanted = crossings(ref.pixels);
            function ratio(pixels) {
                const counts = crossings(pixels);
                let total = 0, delta = 0;
                for (let i = 0; i < counts.length; i++) {
                    total += Math.max(counts[i], wanted[i]);
                    delta += Math.abs(counts[i] - wanted[i]);
                }
                return delta / Math.max(1, total);
            }
            let current = evaluate(lines);
            if (!current) return null;
            // Repair the ink without changing the starting centerline. The
            // full scorer always evaluates against the original reference.
            if (options.keepCenterline && current.errors.length) {
                for (const p of current.errors) target[p] ^= 1;
                gold = [];
                for (let p = 0; p < target.length; p++) if (target[p]) gold.push(p);
            } else if (current.errors.length) return null;
            const start = ratio(current.pixels);
            if (layers) layers.base = new Set(lines.map(sampled));
            const joined = reconnect(current);
            if (joined) current = joined;
            let value = ratio(current.pixels);
            if (layers) layers.base = new Set(current.lines.map(sampled));
            for (let t = 0; t < rounds && value > .119; t++) {
                const next = current.lines.slice();
                const i = Math.floor(rand() * next.length), line = next[i].slice();
                if (line.length === 2 && t % 4 === 0 && next.length > 1) {
                    next.splice(i, 1);
                } else {
                    const k = Math.floor(rand() * line.length);
                    const span = t % 3 === 0 ? 0 : 1 + Math.floor(rand()*3);
                    const d = .06 + rand()*rand()*1.4, angle = rand()*Math.PI*2;
                    for (let j = Math.max(0, k-span); j <= Math.min(k+span, line.length-1); j++) {
                        const f = 1 - Math.abs(k-j)/(span+1);
                        line[j] = [line[j][0]+f*d*Math.cos(angle), line[j][1]+f*d*Math.sin(angle)];
                    }
                    if (!validEdit(line)) continue;
                    next[i] = line;
                }
                const trial = evaluate(next);
                if (!trial || trial.errors.length) continue;
                const score = ratio(trial.pixels);
                if (score > value) continue;
                if (score === value && next.length === current.lines.length && rand() > .12) continue;
                current = trial;
                value = score;
                if (layers) layers.base = new Set(next.map(sampled));
            }
            return joined || value < start ? {lines: current.lines, start, ratio: value} : null;
        }
        // Rule 6 still discounts an exact skeleton if ink overlap is low.
        // Move nearby controls together, retaining the exact crop and thinning.
        function matchInk() {
            const metric = rasterScorer();
            const owners = paths.flatMap((line, i) => line.map((_, j) => [i, j]));
            let lines = paths;
            if (layers) layers.base = new Set(paths.map(sampled));
            const baseline = evaluate(paths);
            if (!baseline || baseline.errors.length || !owners.length) return null;
            let previous = baseline;
            const start = metric(previous);
            let quality = start;
            for (let t = 0; t < rounds && quality < .92005; t++) {
                const [i, j] = pick(owners);
                const line = lines[i], edit = line.slice();
                const span = t % 4 === 0 ? 0 : 1 + Math.floor(rand()*3);
                const angle = rand()*2*Math.PI, distance = .033 + .45*rand()*rand();
                const dx = distance*Math.cos(angle), dy = distance*Math.sin(angle);
                for (let k = Math.max(0, j-span); k <= Math.min(line.length-1, j+span); k++) {
                    const f = (1-Math.abs(k-j)/(span+1)) * (t % 5 === 0 && k !== j ? -.6 : 1);
                    edit[k] = [line[k][0]+dx*f, line[k][1]+dy*f];
                }
                if (!validEdit(edit)) continue;
                const next = lines.slice();
                next[i] = edit;
                const trial = evaluate(next);
                if (!trial || trial.errors.length ||
                    trial.origin.some((x, k) => x !== baseline.origin[k])) continue;
                const score = metric(trial, previous);
                if (score <= quality) continue;
                quality = score;
                previous = trial;
                lines = next;
                if (layers) layers.base = new Set(lines.map(sampled));
            }
            return quality > start ? {lines, start, quality} : null;
        }
        if (options.matchInk) return matchInk();
        if (options.repairCrossings) return repair(paths);

        const actual = render({char, strokes: paths.map(sampled), pathOnly: true}).path;
        const [w, h] = actual.bounds;
        const [cx, cy] = actual.origin.map((v, i) => v + actual.bounds[i] / 2);
        // Account for the brush diameter and half-pixel change in the crop
        // center when moving between odd and even dimensions.
        let best = polish ? evaluate(paths) : null;
        if (w <= 7 || h <= 7) return null;
        for (let t = 0; !polish && t < (options.scaleStrokes ? 30 : 180); t++) {
            const dx = (width-w) % 2 * .5 + (rand()-.5)*.36;
            const dy = (height-h) % 2 * .5 + (rand()-.5)*.36;
            const sx = (width-7 + adjustX + (rand()-.5)*1.3) / (w-7);
            const sy = (height-7 + adjustY + (rand()-.5)*1.3) / (h-7);
            // Move the stroke centroid with the glyph. Back off the local
            // scale if resampling introduces alternating turns.
            const lines = options.scaleStrokes ? paths.map(line => {
                const u = line.reduce((sum, p) => sum + p[0], 0) / line.length;
                const v = line.reduce((sum, p) => sum + p[1], 0) / line.length;
                const dxLine = (dx + (u*2.56-cx)*(sx-1)) / 2.56;
                const dyLine = (dy + (v*2.56-cy)*(sy-1)) / 2.56;
                let bestLine, least = Infinity;
                for (const strength of [1, .9, .75, .4, 0]) {
                    const candidate = line.map(([x, y]) => [
                        x + dxLine + strength*(x-u)*(sx-1),
                        y + dyLine + strength*(y-v)*(sy-1)
                    ]);
                    // A shrinking edit can collapse a short stroke into a
                    // single input. Try the next strength before giving up.
                    if (!validEdit(candidate)) continue;
                    const {wobble} = render({char, strokes: [sampled(candidate)], wobbleOnly: true});
                    if (wobble < least) {
                        bestLine = candidate;
                        least = wobble;
                    }
                    if (!least) break;
                }
                return bestLine ?? line;
            }) : paths.map(line => line.map(([x, y]) => [
                (cx + dx + (x*2.56-cx)*sx) / 2.56,
                (cy + dy + (y*2.56-cy)*sy) / 2.56
            ]));
            if (options.scaleStrokes && options.guidePixels && !fits(lines)) shorten(lines);
            if (!lines.every(validEdit)) continue;
            const trial = evaluate(lines);
            if (trial && (!best || trial.errors.length < best.errors.length)) best = trial;
        }
        if (!best) return null;
        const start = best.errors.length;
        // Hold the neighborhood fixed for this pass so all candidates
        // compare the same pixels. The skeleton remains the primary goal.
        const outline = options.localOutline;
        const region = new Set();
        if (outline) {
            for (const p of best.errors) {
                for (let y = -7; y <= 7; y++) for (let x = -7; x <= 7; x++) {
                    const i = p + x + y*128;
                    if (x*x+y*y <= 49 && i >= 0 && i < target.length &&
                        (p & 127)+x >= 0 && (p & 127)+x < 128) region.add(i);
                }
            }
        }
        function outlineCost(q) {
            q.edges = [];
            let cost = 0;
            for (const p of region) {
                const a = q.pixels[p], b = ref.pixels[p];
                if ((a >= 115) !== (b >= 115)) {
                    q.edges.push(p);
                    cost += .75;
                }
                cost += .002*Math.abs(a-b);
            }
            q.cost = cost;
        }
        if (outline) outlineCost(best);
        const cycle = outline ? 900 : 1800;
        let current = best;
        if (layers) layers.base = new Set(best.lines.map(sampled));
        const scale = Math.max(width, height) / 104;
        for (let t = 0; t < rounds && best.errors.length; t++) {
            const p = pick(outline && current.edges.length && t%4 ? current.edges : current.errors);
            const tx = (current.origin[0] + width/2 + ((p&127)-63.5)*scale) / 2.56;
            const ty = (current.origin[1] + height/2 + ((p>>7)-63.5)*scale) / 2.56;
            const lines = current.lines.slice();
            const near = [];
            for (let i = 0; i < lines.length; i++) {
                for (let k = 0; k < lines[i].length; k++) {
                    const [x, y] = lines[i][k];
                    if ((tx-x)**2 + (ty-y)**2 < 13) near.push([i, k]);
                }
            }
            if (!near.length) continue;
            const [i, k] = pick(near);
            const line = lines[i].slice();
            const theta = rand() * Math.PI * 2, radius = .02 + rand()*rand()*1.38;
            const dx = radius*Math.cos(theta), dy = radius*Math.sin(theta);
            if (polish && t % 7 === 0 && lines.length === strokeLimit) {
                // Move one existing touch when there is no room to add ink.
                const at = pick(lines.map((l, j) => l.length === 2 ? j : -1).filter(j => j >= 0));
                if (at === undefined) continue;
                const x = tx + dx*1.75, y = ty + dy*1.75;
                const touch = [[x, y], [x+.33, y+.1]];
                if (!validEdit(touch)) continue;
                lines[at] = touch;
            } else if (t % 17 === 0 && lines.length < strokeLimit) {
                const x = tx + dx*1.75, y = ty + dy*1.75;
                const touch = [[x, y], [x+.33, y+.1]];
                if (!validEdit(touch)) continue;
                lines.push(touch);
            } else if (t % 13 === 0 && line.length === 2 && lines.length > 1) {
                lines.splice(i, 1);
            } else {
                const span = Math.floor(4 * rand());
                for (let j = Math.max(0, k-span); j <= Math.min(k+span, line.length-1); j++) {
                    const f = 1 - Math.abs(k-j)/(span+1);
                    line[j] = [line[j][0] + f*dx, line[j][1] + f*dy];
                }
                if (!validEdit(line) || sampled(line).length < 2) continue;
                lines[i] = line;
            }
            const next = evaluate(lines);
            if (!next) continue;
            // Periodically return to the best skeleton. The final route must
            // still improve the complete score, including the variable ink.
            const temp = (outline ? .59 : polish ? .39 : .75) * (1 - (t%cycle)/cycle);
            let gain = current.errors.length - next.errors.length;
            if (outline) {
                outlineCost(next);
                gain += (t%cycle < 570 ? .25 : .03) * (current.cost - next.cost);
            }
            if (gain >= 0 || rand() < Math.exp(gain/temp)) {
                current = next;
                if (layers) layers.base = new Set(lines.map(sampled));
                if (next.errors.length < best.errors.length ||
                    (outline && next.errors.length === best.errors.length && next.cost < best.cost)) best = next;
            }
            if (t % 1800 === 1799) current = best;
        }
        return {start, remaining: best.errors.length, lines: best.lines};
    }
}
