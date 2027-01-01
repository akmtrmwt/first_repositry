// Run with node test_reconnect.js. Stub the renderer to isolate gap repair.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const source = fs.readFileSync(__dirname + "/aspect_fit.js", "utf8");
const fit = eval(source.replace("/* SEARCH */", "mockSearch"));

function raster(join, size = 32) {
    const pixels = new Uint8Array(128 * 128);
    const start = 128 * 50 + 20;
    pixels.fill(115, start, start + 32);
    pixels.fill(115, start + 34, start + 34 + size);
    pixels[start + 32] = join ? 115 : 114;
    return {pixels, origin: [40, 40], bounds: [176, 176]};
}

function mockSearch(render, options) {
    return options.graph.fitAspect({
        ref: raster(!options.splitModel),
        sampled: line => line,
        validEdit: () => true,
        fits: lines => lines.length <= options.maxLines,
        crossings: () => [1],
        features: path => path.mismatch ? [10, 11] : [10],
    });
}

function repair(overrides = {}) {
    const options = {char: "木", paths: [[[10, 20], [20, 20]]], maxLines: 2,
        bounds: [176, 176], strokeLimit: 80, rounds: 10, repairCrossings: true, ...overrides};
    return fit(({strokes}) => {
        const path = raster(strokes.length > 1, options.size);
        path.mismatch = options.mismatch && strokes.length > 1;
        return {path, wobble: 0};
    }, options);
}

assert.equal(repair().lines.length, 2);
for (const opts of [{splitModel: true}, {mismatch: true}, {size: 31}, {maxLines: 1},
                    {strokeLimit: 1}, {rounds: 0}]) {
    assert.equal(repair(opts), null);
}
