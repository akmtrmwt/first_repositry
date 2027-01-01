// Run with node test_reconnect.js. Stub the renderer to isolate gap repair.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const source = fs.readFileSync(__dirname + "/aspect_fit.js", "utf8");
const fit = eval(source.replace("/* SEARCH */", "mockSearch"));

function raster(join, size = 32, gap = 3) {
    const pixels = new Uint8Array(128 * 128);
    const start = 128 * 50 + 20;
    pixels.fill(115, start, start + 32);
    const right = start + 31 + gap;
    pixels.fill(115, right, right + size);
    if (join) pixels.fill(115, start + 32, right);
    pixels[start + 32] = join ? 115 : 114;
    return {pixels, origin: [40, 40], bounds: [176, 176]};
}

function mockSearch(render, options) {
    return options.graph.fitAspect({
        ref: raster(!options.splitModel),
        layers: {},
        sampled: line => line,
        validEdit: options.validEdit ?? (() => true),
        fits: lines => lines.length <= options.maxLines &&
            lines.flat().length <= (options.pointLimit ?? Infinity),
        crossings: () => [1],
        features: path => path.mismatch ? [10, 11] : [10],
    });
}

function repair(overrides = {}) {
    const options = {char: "木", paths: [[[10, 20], [20, 20]]], maxLines: 2,
        bounds: [176, 176], strokeLimit: 80, rounds: 10, repairCrossings: true, ...overrides};
    return fit(({strokes}) => {
        const added = strokes.some(line => !options.paths.includes(line));
        const path = raster(added, options.size, options.gap);
        if (options.essential && strokes.length < options.paths.length) path.mismatch = true;
        if (options.initialMismatch && (!added || !options.changeCenterline)) path.mismatch = true;
        if (options.mismatch && added) path.mismatch = true;
        return {path, wobble: 0};
    }, options);
}

assert.equal(repair().lines.length, 2);
for (const opts of [{splitModel: true}, {mismatch: true}, {size: 31}, {maxLines: 1},
                    {strokeLimit: 1}, {rounds: 0}]) {
    assert.equal(repair(opts), null);
}

assert.equal(repair({initialMismatch: true}), null);
assert.equal(repair({initialMismatch: true, keepCenterline: true}).lines.length, 2);
assert.equal(repair({initialMismatch: true, keepCenterline: true, changeCenterline: true}), null);
assert.equal(repair({keepCenterline: true, mismatch: true}), null);

const full = {paths: [[[10, 20], [20, 20]], [[30, 40], [30.3, 40]]], strokeLimit: 2};
const replaced = repair(full);
assert.equal(replaced.lines.length, 2);
assert.equal(replaced.lines.filter(line => full.paths.includes(line)).length, 1);
assert.equal(repair({...full, essential: true}), null);
assert.equal(repair({...full, strokeLimit: 80, maxLines: 2}).lines.length, 2);
assert.equal(repair({...full, maxLines: 1}), null);
const crowded = Array.from({length: 5}, (_, i) => [[i + 20, 40], [i + 20.3, 40]]);
const freed = repair({paths: crowded, strokeLimit: 5, maxLines: 5});
assert.equal(freed.lines.length, 3);
assert.equal(freed.lines.filter(line => crowded.includes(line)).length, 2);
assert.equal(repair({paths: crowded, strokeLimit: 5, maxLines: 5, mismatch: true}), null);

assert.equal(repair({gap: 4}).lines.length, 2);
assert.equal(repair({gap: 4, mismatch: true}), null);
assert.equal(repair({gap: 5}).lines.length, 2);
assert.equal(repair({gap: 5, mismatch: true}), null);
assert.equal(repair({gap: 6}), null);

// A .26-unit stroke would shrink below the minimum .25-unit input gap.
const scaled = fit(({wobbleOnly, layers}) => {
    if (wobbleOnly) return {wobble: 0};
    const path = raster(true);
    path.bounds = layers === undefined ? [190, 190] : [176, 176];
    return {path, wobble: 0};
}, {char: "幼", paths: [[[10, 20], [10.26, 20]]], maxLines: 1,
    bounds: [176, 176], variant: 1, rounds: 0, scaleStrokes: true,
    validEdit: line => line[1][0] - line[0][0] >= .25});
assert.ok(scaled);
assert.ok(scaled.lines[0][1][0] - scaled.lines[0][0][0] >= .25);

// A fixed 4px undershoot cannot be corrected by subpixel jitter alone.
function undershoot(correctScale) {
    return fit(({wobbleOnly, layers, strokes}) => {
        if (wobbleOnly) return {wobble: 0};
        const path = raster(true);
        if (layers && strokes[0][1][0] - strokes[0][0][0] < 10.1) path.bounds[0] -= 4;
        return {path, wobble: 0};
    }, {char: "東", paths: [[[20, 40], [30, 40]]], maxLines: 1,
        bounds: [176, 176], variant: 1, rounds: 0, scaleStrokes: true, correctScale});
}
assert.equal(undershoot(false), null);
assert.equal(undershoot(true).remaining, 0);

// Transfer a centerline when the enlarged route would exceed the input budget.
function compact(points, pointLimit, wobble = 0) {
    return fit(({strokes, wobbleOnly}) => {
        if (wobbleOnly) return {wobble: strokes[0].length === 2 ? wobble : 0};
        return {path: raster(true), wobble: 0};
    }, {char: "一", paths: [points], bounds: [176, 176], maxLines: 1,
        pointLimit, guidePixels: [10], variant: 2, rounds: 0, scaleStrokes: true});
}
const straight = [[10, 50], [12, 50], [14, 50]];
assert.equal(compact(straight, 2).lines[0].length, 2);
assert.equal(compact(straight, 3).lines[0].length, 3);
assert.equal(compact(straight, 1), null);
assert.equal(compact(straight, 2, 1), null);
assert.equal(compact([[10, 50], [12, 55], [14, 50]], 2), null);
assert.equal(compact([[10, 50], [15, 50], [14, 50]], 2), null);
assert.equal(straight.length, 3);
