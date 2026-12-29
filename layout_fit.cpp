#include <algorithm>
#include <array>
#include <cmath>
#include <cstring>
#include <random>
#include <vector>
// Rule 6 proposal generator. No candidate scores are published from here.
// Each process runs one fit at a time. The caller owns the buffers.
using namespace std;
using Byte = unsigned char;
using Img = array<Byte, 16384>;
using Tile = array<Byte, 65536>;
struct Point {
    double x, y;
    Point operator+(Point p) const { return {x + p.x, y + p.y}; }
    Point operator-(Point p) const { return {x - p.x, y - p.y}; }
    Point operator*(double s) const { return {x * s, y * s}; }
    double norm() const { return sqrt(x * x + y * y); }
};
using Line = vector<Point>;
const Byte *dots;
struct Box {
    int x = 256, y = 256, r = -1, b = -1;
    void add(int u, int v) {
        x = min(x, u);
        r = max(r, u);
        y = min(y, v);
        b = max(b, v);
    }
    void grow(int n, int edge = 127) {
        x = max(1, x - n);
        y = max(1, y - n);
        r = min(edge - 1, r + n);
        b = min(edge - 1, b + n);
    }
};
// Cache each stroke as overlapping fixed-width brush stamps. Coordinates
// are percentages on input, then converted to pixels on the 256px canvas.
struct Ink {
    Tile data{};
    Box box;
    int points, turns;
    double reversal;
    double length;
    void clear() {
        for (int y = box.y; y <= box.b; y++)
            memset(&data[y * 256 + box.x], 0, box.r - box.x + 1);
        box = Box();
    }
    void dab(Point p) {
        int a = lround(p.x * 32), b = lround(p.y * 32), x = (a >> 5) - 4, y = (b >> 5) - 4;
        if (x < 0 || x > 246 || y < 0 || y > 246)
            return;
        box.add(x, y);
        box.add(x + 9, y + 9);
        const Byte *d = dots + ((b & 31) * 32 + (a & 31)) * 100;
        for (int j = 0; j < 10; j++) {
            Byte *row = &data[(y + j) * 256 + x];
            for (int k = 0; k < 10; k++) {
                int v = *d++;
                row[k] = v + ((row[k] * (256 - v)) >> 8);
            }
        }
    }
    void render(const Line &path) {
        clear();
        Line a;
        a.reserve(path.size() * 2);
        a.push_back(path[0] * 2.56);
        length = 0;
        for (size_t i = 1; i < path.size(); i++) {
            Point d = path[i] - path[i - 1];
            int n = max(1, int(ceil(d.norm() * 344 / 700)));
            length += 3.44 * d.norm();
            for (int j = 1; j <= n; j++) {
                Point p = (path[i - 1] + d * (double(j) / n)) * 2.56;
                if ((p - a.back()).norm() >= .64)
                    a.push_back(p);
            }
        }
        points = a.size();
        Point first = a[0], lastDot = first, direction = {0, 0};
        turns = 0;
        reversal = 0;
        double turn = 0;
        for (int i = 1; i < points; i++) {
            bool last = i == points - 1;
            Point to = last ? a[i] : (a[i] + a[i + 1]) * .5, mid = last ? (first + to) * .5 : a[i];
            int n =
                max(1, int(ceil(((first - mid).norm() + (mid - to).norm()) / (.22 * .029 * 256))));
            for (int j = 0; j <= n; j++) {
                double t = double(j) / n, s = 1 - t;
                Point dot = first * (s * s) + mid * (2 * s * t) + to * (t * t);
                dab(dot);
                Point d = dot - lastDot;
                double len = d.norm();
                if (len >= 5) {
                    double next = (direction.x * d.y - direction.y * d.x) / len;
                    reversal += max(0., -next * turn - .04);
                    turns++;
                    direction = d * (1 / len);
                    lastDot = dot;
                    turn = next;
                }
            }
            first = to;
        }
    }
};
Byte rules[2][256];
// Store the baseline after every Zhang-Suen subpass. A changed pixel
// influences only its eight neighbors during the next subpass.
struct Skeleton {
    vector<Img> masks;
    void build(const Img &source) {
        masks.clear();
        masks.push_back(source);
        bool changed;
        do {
            changed = false;
            for (int j = 0; j < 2; j++) {
                const Img &a = masks.back();
                Img next = a;
                for (int p = 129; p < 16255; p++)
                    if (a[p] && erase(a, p, j)) {
                        next[p] = 0;
                        changed = true;
                    }
                masks.push_back(next);
            }
        } while (changed);
    }
    static inline bool erase(const Img &a, int p, int j) {
        return rules[j][a[p - 128] | a[p - 127] << 1 | a[p + 1] << 2 | a[p + 129] << 3 |
                        a[p + 128] << 4 | a[p + 127] << 5 | a[p - 1] << 6 | a[p - 129] << 7];
    }
    Box update(Img &m, Box box) {
        Img temp{};
        for (int j = 0; j < (int)masks.size() - 1; j++) {
            box.grow(1);
            Box halo = box;
            halo.grow(1);
            for (int y = halo.y; y <= halo.b; y++)
                memcpy(&temp[y * 128 + halo.x], &masks[j][y * 128 + halo.x], halo.r - halo.x + 1);
            for (int y = box.y; y <= box.b; y++)
                for (int x = box.x; x <= box.r; x++) {
                    int p = y * 128 + x;
                    temp[p] = m[p];
                }
            // Keep the unchanged border at this pass, including its neighbors.
            for (int y = box.y; y <= box.b; y++)
                for (int x = box.x; x <= box.r; x++) {
                    int p = y * 128 + x;
                    m[p] = temp[p] && !erase(temp, p, j & 1);
                }
            Box next;
            for (int y = box.y; y <= box.b; y++)
                for (int x = box.x; x <= box.r; x++) {
                    int p = y * 128 + x;
                    if (m[p] != masks[j + 1][p])
                        next.add(x, y);
                }
            if (next.r < 0)
                return next;
            box = next;
            if (j + 2 < (int)masks.size()) {
                Box rim = box;
                rim.grow(1);
                for (int y = rim.y; y <= rim.b; y++)
                    for (int x = rim.x; x <= rim.r; x++)
                        if (x < box.x || x > box.r || y < box.y || y > box.b)
                            m[128 * y + x] = masks[j + 1][128 * y + x];
            }
        }
        return box;
    }
};
double sx, sy;

// Cache nearby reference directions per normalized pixel. The reverse
// distance is calibrated from the full initial skeleton in Python.
struct Neighbor {
    double spatial, u, v;
};
struct Agreement {
    double *points;
    int count;
    double previous;
    vector<vector<Neighbor>> near;
    Agreement(double *source)
        : points(source + 2), count(int(source[0])), previous(source[1]), near(16384) {}
    double distance(int p, double x, double y, double u, double v) {
        auto &local = near[p];
        if (local.empty()) {
            for (int i = 0; i < count; i++) {
                auto *q = points + 5 * i;
                double dx = x - q[0], dy = y - q[1];
                double d = dx * dx + dy * dy;
                if (d < 100)
                    local.push_back({d, q[2], q[3]});
            }
            if (local.empty())
                local.push_back({100, 0, 0});
        }
        double best = 100;
        for (const auto &q : local) {
            double du = q.u - u, dv = q.v - v;
            best = min(best, q.spatial + 25 * (du * du + dv * dv));
        }
        return .31 * best / (94 + best);
    }
};

// Bilinear mass and orientation histograms, matching skeleton.grid.
struct Grid {
    double v[48] = {};
    double mass = 0, mismatch = 0;
    Agreement *agreement = nullptr;
    void add(const Img &a, int p, double sign) {
        int xx = 0, yy = 0, xy = 0;
        for (int y = -5; y <= 5; y++)
            for (int x = -5; x <= 5; x++)
                if (x * x + y * y <= 25 && a[p + y * 128 + x]) {
                    xx += x * x;
                    yy += y * y;
                    xy += x * y;
                }
        double sum = max(1, xx + yy), u = (xx - yy) / sum, vv = 2 * xy / sum,
               w = sign * (1 + .28 * vv * vv) * min(1., 140 / sum);
        mass += w;
        if (agreement)
            mismatch +=
                w * agreement->distance(p, ((p & 127) - 64) * sx, ((p >> 7) - 64) * sy, u, vv);
        double x = ((p & 127) - 64) * sx / 26 + 1.5, y = ((p >> 7) - 64) * sy / 26 + 1.5;
        for (int j = max(0, int(floor(y))); j < 4 && j < y + 1; j++)
            for (int i = max(0, int(floor(x))); i < 4 && i < x + 1; i++) {
                double t = w * (1 - fabs(x - i)) * (1 - fabs(y - j));
                int k = 3 * (i + 4 * j);
                v[k] += t * u;
                v[k + 1] += t * vv;
                v[k + 2] += t;
            }
    }
    double loss(const double *target) const {
        double s = 0;
        for (int i = 0; i < 48; i += 3) {
            double u = v[i] / mass - target[i], w = v[i + 1] / mass - target[i + 1];
            s += .28 * fabs(v[i + 2] / mass - target[i + 2]) + .31 * sqrt(u * u + w * w);
        }
        return s;
    }
};
extern "C" double fit_joint(int n, int *lengths, Point *paths, Byte *pixels, Byte *ref,
                            Byte *stamps, double *args, double *target, int seed, int steps,
                            double goal, double *out) {
    for (int i = 0; i < 256; i++) {
        int degree = __builtin_popcount(i), trans = __builtin_popcount(i & ~((i >> 1) | (i << 7)));
        bool ok = degree >= 2 && degree <= 6 && trans == 1;
        rules[0][i] = ok && !((i & 16) && (i & 4) && (i & 65));
        rules[1][i] = ok && !((i & 1) && (i & 64) && (i & 20));
    }
    sx = args[0];
    sy = args[1];
    dots = stamps;
    mt19937 rng(seed);
    auto randf = [&]() { return rng() / 4294967296.; };
    vector<Ink> lines(n);
    vector<Line> routes(n);
    int total = 0, pos = 0;
    double len = 0, reversal = 0;
    int turns = 0;
    for (int i = 0; i < n; i++) {
        routes[i].assign(paths + pos, paths + pos + lengths[i]);
        pos += lengths[i];
        lines[i].render(routes[i]);
        turns += lines[i].turns;
        reversal += lines[i].reversal;
        total += lines[i].points;
        len += lines[i].length;
    }
    Tile base{}, paper{};
    auto compose = [&]() {
        paper.fill(0);
        for (auto &z : lines)
            for (int y = z.box.y; y <= z.box.b; y++)
                for (int x = z.box.x; x <= z.box.r; x++) {
                    int p = y * 256 + x, v = z.data[p];
                    paper[p] = v + ((paper[p] * (256 - v)) >> 8);
                }
    };
    compose();
    base = paper;
    Img mask{};
    for (int i = 0; i < 16384; i++)
        mask[i] = pixels[i] >= 115;
    Skeleton sk;
    sk.build(mask);
    Agreement agreement(args + 8 + 16384);
    auto layout = [&]() {
        Grid g;
        if (agreement.previous > .0041)
            g.agreement = &agreement;
        for (int p = 0; p < 16384; p++)
            if (sk.masks.back()[p])
                g.add(sk.masks.back(), p, 1);
        return g;
    };
    auto grid = layout();
    out[0] = grid.loss(target);
    double baseline = grid.mismatch / grid.mass;
    double scale = max(args[4], args[5]) / 104;
    int idx[16384];
    double fx[128], fy[128];
    for (int i = 0; i < 16384; i++) {
        int x = i & 127, y = i >> 7;
        double u = (x - 63.5) * scale + args[2] + args[4] / 2 - .5,
               v = (y - 63.5) * scale + args[3] + args[5] / 2 - .5;
        idx[i] = int(floor(u)) + 256 * int(floor(v));
        fx[x] = u - floor(u);
        fy[y] = v - floor(v);
    }
    // Apply only the change in opacity to the original browser raster.
    // This limits the effect of rounding the stamp position to 1/32px.
    auto delta = [&](int p) {
        int k = idx[p];
        double x = fx[p & 127], y = fy[p >> 7];
        auto diff = [&](int i) { return int(paper[i]) - int(base[i]); };
        return (1 - y) * ((1 - x) * diff(k) + x * diff(k + 1)) +
               y * ((1 - x) * diff(k + 256) + x * diff(k + 257));
    };
    Ink alt;
    int count = 0;
    vector<int> owners;
    for (int i = 0; i < n; i++)
        for (int j = 0; j < lengths[i]; j++)
            owners.push_back(i);
    // Linearize the two blurred overlaps around the current browser image.
    // The final replay recomputes them from scratch.
    double overlap = args[6], weight = args[7];
    auto cost = [&](const Grid &g, double match) {
        double loss = g.loss(target);
        if (g.agreement) {
            const double agreementLoss =
                agreement.previous + .72 * (g.mismatch / g.mass - baseline);
            loss = max(loss, agreementLoss) + .05 * min(loss, agreementLoss);
        }
        return loss + weight * max(0., .1 - loss) * min(.65, 5 * max(0., .9203 - match));
    };
    auto wobble = [](double rev, int count) { return 2 * max(0., rev / max(12, count) - .007); };
    vector<int> bends;
    for (int step = 0; step < steps && cost(grid, overlap) + wobble(reversal, turns) > goal;
         step++) {
        int i = owners[rng() % pos];
        if (wobble(reversal, turns) > 0 && step % 2 == 0) {
            if (bends.empty())
                for (int k = 0; k < n; k++)
                    if (lines[k].reversal > 0)
                        bends.push_back(k);
            if (!bends.empty())
                i = bends[rng() % bends.size()];
        }
        int j = rng() % lengths[i];
        Line trial = routes[i];
        double a = 6.2831853 * randf(), r = .08 + randf() * randf() * .88;
        Point offset{cos(a) * r, sin(a) * r};
        trial[j] = trial[j] + offset;
        if (trial[j].x < 2 || trial[j].y < 2 || trial[j].x > 98 || trial[j].y > 98)
            continue;
        if (lengths[i] == 2 && (trial[1] - trial[0]).norm() < .26)
            continue;
        auto &old = lines[i];
        alt.render(trial);
        int newTurns = turns + alt.turns - old.turns;
        double newReversal = reversal + alt.reversal - old.reversal;
        if (newReversal / max(12, newTurns) > max(.007, reversal / max(12, turns)) + 1e-10)
            continue;
        double smoother = wobble(reversal, turns) - wobble(newReversal, newTurns);
        if (alt.points < 2 || total + alt.points - old.points > 500 ||
            len + alt.length - old.length > 570 * (9 - .05 * n))
            continue;
        Box box;
        for (int y = min(alt.box.y, old.box.y); y <= max(alt.box.b, old.box.b); y++)
            for (int x = min(alt.box.x, old.box.x); x <= max(alt.box.r, old.box.r); x++) {
                int p = y * 256 + x;
                if (alt.data[p] != old.data[p])
                    box.add(x, y);
            }
        if (box.r < 0)
            continue;
        Box region;
        for (int k = 0; k < 2; k++)
            region.add(int(((k ? box.r : box.x) - args[2] - args[4] * .5) / scale + 64),
                       int(((k ? box.b : box.y) - args[3] - args[5] * .5) / scale + 64));
        region.grow(2);
        auto backup = paper;
        for (int y = box.y; y <= box.b; y++)
            memset(&paper[y * 256 + box.x], 0, box.r - box.x + 1);
        for (int k = 0; k < n; k++) {
            auto &z = k == i ? alt : lines[k];
            int l = max(box.x, z.box.x), right = min(box.r, z.box.r);
            if (l > right)
                continue;
            for (int y = max(box.y, z.box.y); y <= min(box.b, z.box.b); y++)
                for (int p = y * 256 + l; p <= y * 256 + right; p++) {
                    int v = z.data[p];
                    paper[p] = v + ((paper[p] * (256 - v)) >> 8);
                }
        }
        bool valid = true;
        for (int y = box.y; y <= box.b; y++)
            for (int x = box.x; x <= box.r; x++) {
                if (x > args[2] && y > args[3] && x < args[2] + args[4] - 1 &&
                    y < args[3] + args[5] - 1)
                    continue;
                int p = y * 256 + x;
                if ((backup[p] > 20) != (paper[p] > 20))
                    valid = false;
            }
        Img m = mask;
        Box change;
        double area = 0, gain = 0;
        if (valid)
            for (int y = max(10, region.y); y <= min(117, region.b); y++)
                for (int x = max(10, region.x); x <= min(117, region.r); x++) {
                    int p = 128 * y + x, k = idx[p];
                    if (k < 0 || k >= 65536 - 257)
                        continue;
                    double difference = delta(p);
                    double v = clamp(pixels[p] + difference, 0., 255.);
                    m[p] = v >= 114.5;
                    if (m[p] != mask[p])
                        change.add(x, y);
                    auto dif = [&](int t) { return int(backup[t]) - int(base[t]); };
                    double u = pixels[p] +
                               (1 - fy[y]) * ((1 - fx[x]) * dif(k) + fx[x] * dif(k + 1)) +
                               fy[y] * ((1 - fx[x]) * dif(k + 256) + fx[x] * dif(k + 257));
                    u = clamp(u, 0., 255.);
                    gain += args[8 + p] * ((v > 20 ? v : 0) - (u > 20 ? u : 0));
                    // A first-order gradient overestimates large moves away from the baseline.
                    gain -= 7e-10 * (v - u) * (v + u - 2 * pixels[p]);
                    area += fabs(v - ref[p]) - fabs(clamp(u, 0., 255.) - ref[p]);
                }
        if (!valid || area > 650 ||
            (change.r < 0 && smoother <= 0 && (gain <= 0 || overlap >= .9203))) {
            paper = backup;
            continue;
        }
        Img candidate = m;
        Box affected = change.r < 0 ? change : sk.update(candidate, change);
        if (affected.r < 0 && smoother <= 0 && (gain <= 0 || overlap >= .9203)) {
            paper = backup;
            continue;
        }
        auto &prev = sk.masks.back();
        Img next = prev;
        for (int y = affected.y; y <= affected.b; y++)
            for (int x = affected.x; x <= affected.r; x++)
                next[128 * y + x] = candidate[128 * y + x];
        affected.grow(5);
        Grid g = grid;
        for (int y = affected.y; y <= affected.b; y++)
            for (int x = affected.x; x <= affected.r; x++) {
                int p = 128 * y + x;
                if (prev[p])
                    g.add(prev, p, -1);
                if (next[p])
                    g.add(next, p, 1);
            }
        if (cost(g, overlap + gain) - smoother + area * .000000018 + 1e-6 < cost(grid, overlap)) {
            bends.clear();
            turns = newTurns;
            reversal = newReversal;
            overlap += gain;
            total += alt.points - old.points;
            len += alt.length - old.length;
            swap(old, alt);
            routes[i] = trial;
            mask = m;
            if (change.r >= 0) {
                sk.build(mask);
                grid = layout();
            }
            count++;
        } else
            paper = backup;
    }
    pos = 0;
    for (auto &line : routes)
        for (auto &p : line)
            paths[pos++] = p;
    out[1] = count;
    return grid.loss(target);
}
