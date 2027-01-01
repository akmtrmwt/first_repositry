// Compare the scaling preflight to the full fixed-width path branch.
const assert = require('node:assert/strict');
const source = require('node:fs').readFileSync(__dirname + '/raster.js', 'utf8');
let calls = 0;
const surface = () => {
    calls++;
    return {beginPath() {}, arc() {}, fill() {}};
};
const paint = new Function('surface', 'normalize', 'return (' + source + ')')(surface, () => ({}));
let seed = 7919;
const rand = () => (seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0) / 4294967296;
let positive = 0;
for (let i = 0; i < 256; i++) {
    const strokes = Array.from({length: 1 + i % 4}, (_, k) =>
        Array.from({length: (i + k) % 12}, () => ({x: rand() * .09, y: rand() * .09})));
    const expected = paint({strokes, pathOnly: true}).wobble;
    assert.equal(calls, i + 1);
    assert.deepEqual(paint({strokes, wobbleOnly: true}), {wobble: expected});
    assert.equal(calls, i + 1);
    if (expected > 0) positive++;
}
assert.ok(positive > 0 && positive < 256);
