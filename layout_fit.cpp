#include <algorithm>
#include <array>
#include <cmath>
#include <cstring>
#include <random>
#include <queue>
#include <tuple>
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
static int stampBits;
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
// The accepted raster already has this crop. A sliding edge may lose
// individual pixels only if another pixel still anchors that extremum.
static bool keepsCrop(const Tile &accepted, const Tile &paper, Box box, Box crop, bool slide) {
    const auto [left, top, right, bottom] = crop;
    unsigned edges = 0;
    if (box.x <= left || box.r >= right || box.y <= top || box.b >= bottom) {
        for (int y = box.y; y <= box.b; y++)
            for (int x = box.x; x <= box.r; x++) {
                if (x > left && y > top && x < right && y < bottom)
                    continue;
                int p = y * 256 + x;
                if ((accepted[p] > 20) == (paper[p] > 20))
                    continue;
                if (!slide || x < left || x > right || y < top || y > bottom) {
                    if (!slide || paper[p] > 20)
                        return false;
                } else if (paper[p] <= 20) {
                    edges |= (x == left) + 2 * (x == right) + 4 * (y == top) + 8 * (y == bottom);
                }
            }
    }
    if (edges) {
        for (int y = top; y <= bottom; y++) {
            if (paper[256 * y + left] > 20) edges &= ~1u;
            if (paper[256 * y + right] > 20) edges &= ~2u;
        }
        for (int x = left; x <= right; x++) {
            if (paper[256 * top + x] > 20) edges &= ~4u;
            if (paper[256 * bottom + x] > 20) edges &= ~8u;
        }
        if (edges)
            return false;
    }
    return true;
}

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
        const int n = 1 << stampBits;
        int a = lround(p.x * n), b = lround(p.y * n);
        int x = (a >> stampBits) - 4, y = (b >> stampBits) - 4;
        if (x < 0 || x > 246 || y < 0 || y > 246)
            return;
        box.add(x, y);
        box.add(x + 9, y + 9);
        const Byte *d = dots + ((b & (n - 1)) * n + (a & (n - 1))) * 100;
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
static void initThinningRules() {
    for (int i = 0; i < 256; i++) {
        int degree = __builtin_popcount(i), trans = __builtin_popcount(i & ~((i >> 1) | (i << 7)));
        bool ok = degree >= 2 && degree <= 6 && trans == 1;
        rules[0][i] = ok && !((i & 16) && (i & 4) && (i & 65));
        rules[1][i] = ok && !((i & 1) && (i & 64) && (i & 20));
    }
}

static Box differenceBounds(const Ink &alt, const Ink &old) {
    Box box;
    // Only the first and last changes in each scanline can extend the box.
    const int x0 = min(alt.box.x, old.box.x), x1 = max(alt.box.r, old.box.r);
    for (int y = min(alt.box.y, old.box.y); y <= max(alt.box.b, old.box.b); ++y) {
        const Byte *a = alt.data.data() + y * 256, *b = old.data.data() + y * 256;
        if (!memcmp(a + x0, b + x0, x1 - x0 + 1)) continue;
        int first = x0, last = x1;
        while (a[first] == b[first]) ++first;
        while (a[last] == b[last]) --last;
        box.add(first, y);
        box.add(last, y);
    }
    return box;
}

// Store the baseline after every Zhang-Suen subpass. A changed pixel
// influences only its eight neighbors during the next subpass.
struct Skeleton {
    vector<Img> masks;
    vector<int> sizes;
    void countInk() {
        sizes.clear();
        for (const Img &a : masks)
            sizes.push_back(count(a.begin(), a.end(), Byte(1)));
    }
    // Commit accepted edits only. Each thinning subpass can spread a
    // difference by one pixel. Track foreground counts to detect the same
    // convergence pass as a full rebuild, including earlier convergence.
    void commit(const Img &source, Box box) {
        for (int y = box.y; y <= box.b; y++)
            for (int x = box.x; x <= box.r; x++) {
                int p = 128 * y + x;
                sizes[0] += int(source[p]) - masks[0][p];
                masks[0][p] = source[p];
            }
        for (size_t j = 1; j < masks.size(); j++) {
            const Img &prev = masks[j - 1];
            Img &cur = masks[j];
            if (box.r >= 0) {
                box.grow(1);
                Box next;
                for (int y = box.y; y <= box.b; y++)
                    for (int x = box.x; x <= box.r; x++) {
                        int p = 128 * y + x;
                        Byte value = prev[p] && !erase(prev, p, (j - 1) & 1);
                        if (value == cur[p]) continue;
                        sizes[j] += int(value) - cur[p];
                        cur[p] = value;
                        next.add(x, y);
                    }
                box = next;
            }
            if (j % 2 == 0 && sizes[j] == sizes[j - 2]) {
                masks.resize(j + 1);
                sizes.resize(j + 1);
                return;
            }
        }
        // This edit requires extra subpasses.
        build(source);
        countInk();
    }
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
    Box update(Img &m, Box box, const Img *tips = nullptr, double *progress = nullptr) {
        Img temp;
        for (int j = 0; j < (int)masks.size() - 1; j++) {
            // Only the previous difference box is live in m. Fill the two
            // surrounding rings directly from the matching baseline pass.
            Box active = box;
            active.grow(1);
            Box halo{active.x - 1, active.y - 1, active.r + 1, active.b + 1};
            for (int y = halo.y; y <= halo.b; y++) {
                int row = 128 * y;
                const Byte *base = masks[j].data() + row;
                Byte *dst = temp.data() + row;
                if (y < box.y || y > box.b) {
                    memcpy(dst + halo.x, base + halo.x, halo.r - halo.x + 1);
                } else {
                    memcpy(dst + halo.x, base + halo.x, box.x - halo.x);
                    memcpy(dst + box.x, m.data() + row + box.x, box.r - box.x + 1);
                    memcpy(dst + box.r + 1, base + box.r + 1, halo.r - box.r);
                }
            }
            Box next;
            for (int y = active.y; y <= active.b; y++)
                for (int x = active.x; x <= active.r; x++) {
                    int p = y * 128 + x;
                    m[p] = temp[p] && !erase(temp, p, j & 1);
                    if (m[p] != masks[j + 1][p]) {
                        next.add(x, y);
                        // Reward a missing tip for surviving early thinning passes.
                        if (tips && j < 5 && (*tips)[p] > 1)
                            *progress += (int(m[p]) - int(masks[j + 1][p])) * (1.0 + .2 * j);
                    }
                }
            if (next.r < 0)
                return next;
            box = next;
        }
        return box;
    }
};
double sx, sy;

// Cache nearby reference directions. Score both nearest-neighbor directions
// using the same spatial and orientation weights as the full scorer.
struct Neighbor {
    double spatial, u, v;
    int index;
};
struct Agreement {
    double *points;
    int count;
    double previous;
    vector<vector<Neighbor>> near;
    Agreement(double *source)
        : points(source + 2), count(int(source[0])), previous(source[1]), near(16384) {}
    struct Sample {
        int pixel;
        double distance;
    };
    vector<vector<Sample>> candidates;
    vector<double> baseline, reverse;
    vector<int> closest;
    double baseSimilarity = 0, baseGaps = 0;
    bool recording = false;
    double similarity = 0, gaps = 0;
    void begin() {
        candidates.resize(count);
        for (auto &list : candidates)
            list.clear();
        closest.assign(count, -1);
        recording = true;
        reverse.assign(count, 100);
        similarity = gaps = 0;
    }
    void save() {
        recording = false;
        baseline = reverse;
        baseSimilarity = similarity;
        baseGaps = gaps;
    }
    // When a stroke moves, only reference points whose nearest sample
    // disappeared need a new search outside the edited rectangle.
    void restore(const Box &box) {
        reverse = baseline;
        similarity = baseSimilarity;
        gaps = baseGaps;
        auto inside = [&](int p) {
            int x = p & 127, y = p >> 7;
            return x >= box.x && x <= box.r && y >= box.y && y <= box.b;
        };
        for (int i = 0; i < count; i++) {
            if (closest[i] < 0 || !inside(closest[i]))
                continue;
            reverse[i] = 100;
            for (const auto &s : candidates[i])
                if (s.distance < reverse[i] && !inside(s.pixel))
                    reverse[i] = s.distance;
        }
    }
    double loss(double mass) const {
        double total = 0, other = 0, gap = 0;
        for (int i = 0; i < count; i++) {
            const double w = points[i * 5 + 4];
            total += w;
            other += w / (1 + reverse[i] / 94);
            gap += w * max(0., (reverse[i] - 72) / 90);
        }
        double qa = other / total, qb = similarity / mass, ga = gap / total, gb = gaps / mass;
        return .31 * (1 - .65 * min(qa, qb) - .35 * max(qa, qb)) +
               .85 * (fabs(ga - gb) + .22 * min(ga, gb));
    }
    void pair(int p, double x, double y, double u, double v, double w) {
        auto &local = near[p];
        if (local.empty()) {
            for (int i = 0; i < count; i++) {
                auto *q = points + 5 * i;
                double dx = x - q[0], dy = y - q[1];
                double d = dx * dx + dy * dy;
                if (d < 100)
                    local.push_back({d, q[2], q[3], i});
            }
        }
        double best = 100;
        for (const auto &q : local) {
            double du = q.u - u, dv = q.v - v;
            const double d = q.spatial + 25 * (du * du + dv * dv);
            best = min(best, d);
            if (w > 0) {
                if (recording && d < 100) {
                    candidates[q.index].push_back({p, d});
                    if (d < reverse[q.index])
                        closest[q.index] = p;
                }
                reverse[q.index] = min(reverse[q.index], d);
            }
        }
        similarity += w / (1 + best / 94);
        gaps += w * max(0., (best - 72) / 90);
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
            agreement->pair(p, ((p & 127) - 64) * sx, ((p >> 7) - 64) * sy, u, vv, w);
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
    double loss(const double *target, bool focusCell = false) const {
        double s = 0, worst = 0;
        for (int i = 0; i < 48; i += 3) {
            double u = v[i] / mass - target[i], w = v[i + 1] / mass - target[i + 1];
            double cell = .28 * fabs(v[i + 2] / mass - target[i + 2]) + .31 * sqrt(u * u + w * w);
            s += cell;
            if (focusCell)
                worst = max(worst, cell);
        }
        return s + 4 * worst;
    }
};
// An optional proposal heuristic, independent of the final rule 6 score.
// Only missing tips in the starting mask receive extra weight. Freeze
// these weights so all moves are measured against the same objective.
#ifdef BIMOJI_PRIORITY_TIPS
constexpr bool prioritizeTips = true;
#else
constexpr bool prioritizeTips = false;
#endif
#ifdef BIMOJI_TIP_SURVIVAL
static_assert(prioritizeTips, "BIMOJI_TIP_SURVIVAL requires BIMOJI_PRIORITY_TIPS");
constexpr bool trackTips = true;
#else
constexpr bool trackTips = false;
#endif
static constexpr int tipWeight = 13;
static int skeletonWeight(const Img &target, int p) {
    const int x = p % 128, y = p / 128;
    if (!target[p] || !x || !y || x == 127 || y == 127) return 1;
    int neighbors = 0;
    for (int offset : {-129, -128, -127, -1, 1, 127, 128, 129})
        neighbors += target[p + offset];
    return neighbors == 1 ? tipWeight : 1;
}

static double fit_impl(int n, int *lengths, Point *paths, Byte *pixels, Byte *ref,
                                 Byte *stamps, double *args, double *target, int seed, int steps,
                                 double goal, double *out, int variants, bool centerFirst, bool focusCell = false,
                                 bool project = false, bool mixMass = false, int bits = 5, bool normalMoves = false,
                                 bool matchSkeleton = false) {
    const bool paired = variants > 1;
#ifdef BIMOJI_VARY_STROKES
    constexpr bool varied = true;
#else
    constexpr bool varied = false;
#endif
    const double overlapGoal = centerFirst ? .9197 : (varied ? .92003 : .9203);
    // Keep the three-edit search but rank it by the two whole-glyph losses.
#ifdef BIMOJI_GLOBAL_TRIPLES
    const bool globalTriples = paired && project && focusCell;
#else
    constexpr bool globalTriples = false;
#endif
    const double pairLimit = globalTriples ? (varied ? .0024 : .0018) : (varied ? .00125 : .00092);
    const int pairWidth = globalTriples ? 440 : 200;
    const size_t pairCount = globalTriples ? 220 : 96;
    initThinningRules();
    sx = args[0];
    sy = args[1];
    dots = stamps;
    stampBits = bits;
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
    Tile accepted = paper;
    Img mask{};
    for (int i = 0; i < 16384; i++)
        mask[i] = pixels[i] >= 115;
    Skeleton sk;
    sk.build(mask);
    Agreement agreement(args + 8 + 16384);
    const bool trackAgreement = agreement.previous > min(.0039, goal * .85);
    auto layout = [&](const Img &image) {
        Grid g;
        if (trackAgreement) {
            agreement.begin();
            g.agreement = &agreement;
        }
        for (int p = 0; p < 16384; p++)
            if (image[p])
                g.add(image, p, 1);
        if (g.agreement) {
            g.mismatch = agreement.loss(g.mass);
            agreement.save();
        }
        g.agreement = nullptr;
        return g;
    };
    auto grid = layout(sk.masks.back());
    out[0] = grid.loss(target);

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
    // The double-angle orientation vectors are periodic over a half-turn.
    const double theta = (seed % 8) * 3.141592653589793 / 8;
    const double ax = cos(theta), ay = sin(theta);
    // Cycle between mass alone and mass plus either sign of the projection.
    const double side = (seed / 3) % 3 - 1;
    auto cost = [&](const Grid &g, double match) {
        double loss = g.loss(target, focusCell && !globalTriples);
        // A temporary search objective. The final replay uses the ordinary score.
        if (project && focusCell && !globalTriples) {
            double projected = 0;
            for (int t = 0; t < 48; t += 3) {
                double u = g.v[t] / g.mass - target[t];
                double v = g.v[t + 1] / g.mass - target[t + 1];
                const double orientation = ax * u + ay * v;
                if (mixMass) {
                    const double mass = g.v[t + 2] / g.mass - target[t + 2];
                    projected += fabs(.28 * mass + .31 * side * orientation);
                } else {
                    projected += .31 * fabs(orientation);
                }
            }
            loss = mixMass ? .28 * g.loss(target) + .82 * projected + .22 * g.mismatch
                           : .23 * g.loss(target) + 1.06 * projected + .17 * g.mismatch;
        } else if (centerFirst && trackAgreement)
            loss = .052 * loss + .948 * g.mismatch;
        else
            loss = max(loss, g.mismatch) + (globalTriples ? .004 : focusCell ? .32 : .04) * min(loss, g.mismatch);
        return loss + weight * max(0., .1 - loss) * min(.65, 5 * max(0., overlapGoal - match));
    };
    auto wobble = [](double rev, int count) { return 2 * max(0., rev / max(12, count) - .007); };
    struct Response {
        int stroke, n;
        Line line;
        Grid g;
        double gain, smooth, quality;
        Box region;
        int first, last;
    };
#ifdef BIMOJI_FOCUS_ERRORS
    // Project the initial centerline errors back to drawing coordinates.
    // Keep one nearby control per stroke so dense lines do not dominate.
    struct Pull {
        int line, point;
        Point shift;
    };
    vector<Pull> pulls;
    vector<double> weights;
    if (trackAgreement) {
        Point origin{args[2] + args[4] * .5, args[3] + args[5] * .5};
        for (int h = 0; h < agreement.count; ++h) {
            const double error = agreement.baseline[h];
            const int p = agreement.closest[h];
            if (error < .4 || p < 0)
                continue;
            const double *refPoint = agreement.points + 5 * h;
            Point dest{64 + refPoint[0] / sx, 64 + refPoint[1] / sy};
            Point current{double(p & 127), double(p >> 7)};
            Point shift = (dest - current) * (scale / 2.56);
            Point xy = (origin + (current - Point{63.5, 63.5}) * scale) * (1. / 2.56);
            for (int line = 0; line < n; ++line) {
                int k = -1;
                double best = 5;
                for (int j = 0; j < lengths[line]; ++j) {
                    double d = (routes[line][j] - xy).norm();
                    if (d < best) {
                        best = d;
                        k = j;
                    }
                }
                if (k < 0)
                    continue;
                pulls.push_back({line, k, shift});
                weights.push_back(refPoint[4] * min(40., error) / (1 + best * best));
            }
        }
    }
    discrete_distribution<int> choose(weights.begin(), weights.end());
#endif
    vector<Response> pool;
    vector<int> bends;
    auto winner = routes;
    double minimum = cost(grid, overlap) + wobble(reversal, turns);
    // Fixed-crop restarts minimize the symmetric difference after thinning.
    // Only use an incremental delta to choose a move, then re-thin after
    // accepting a mask change so subsequent moves see the actual skeleton.
    Skeleton gold;
    vector<int> errors;
    auto collectErrors = [&]() {
        errors.clear();
        const auto &have = sk.masks.back();
        const auto &want = gold.masks.back();
        // Skip identical runs without changing the order used by the RNG.
        for (int start = 0; start < 16384; start += 32) {
            if (!memcmp(have.data() + start, want.data() + start, 32)) continue;
            for (int p = start; p < start + 32; ++p)
                if (have[p] != want[p]) errors.push_back(p);
        }
    };
    if (matchSkeleton) {
        Img model{};
        for (int p = 0; p < 16384; p++)
            model[p] = ref[p] >= 115;
        gold.build(model);
        sk.countInk();
        collectErrors();
    }
    Img weights;
    if (prioritizeTips && matchSkeleton) {
        weights.fill(1);
        for (int p : errors) weights[p] = skeletonWeight(gold.masks.back(), p);
    }
#ifdef BIMOJI_TIP_INK
    static_assert(prioritizeTips, "BIMOJI_TIP_INK requires BIMOJI_PRIORITY_TIPS");
    // Bias early moves toward the unthinned reference around missing endpoints.
    // Overlapping disks take the larger weight rather than double counting.
    Img localMask{};
    if (matchSkeleton) {
        for (int p : errors) {
            if (weights[p] <= 1) continue;
            for (int dy = -4; dy <= 4; dy++)
                for (int dx = -4; dx <= 4; dx++) {
                    int x = (p & 127) + dx, y = (p >> 7) + dy;
                    int r2 = dx * dx + dy * dy;
                    if (x < 0 || x >= 128 || y < 0 || y >= 128 || r2 > 16) continue;
                    int at = y * 128 + x;
                    localMask[at] = max<int>(localMask[at], r2 <= 5 ? 4 : r2 <= 10 ? 2 : 1);
                }
        }
    }
#endif
    auto mismatchCost = [&]() {
        if (!prioritizeTips) return int(errors.size());
        int cost = 0;
        for (int p : errors) cost += weights[p];
        return cost;
    };
    int fewest = mismatchCost();
    for (int step = 0; step < steps; step++) {
        if (matchSkeleton ? errors.empty() : cost(grid, overlap) + wobble(reversal, turns) <= goal)
            break;
        double t = max(0., 1. - 1.35 * step / steps);
        double allowance = paired ? pairLimit : -(varied ? .000035 : .000063) * t * t * log(1 - randf());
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
        if (matchSkeleton) {
            const int p = errors[rng() % errors.size()];
            Point loc{(args[2] + args[4] * .5 + ((p & 127) - 63.5) * scale) / 2.56,
                      (args[3] + args[5] * .5 + ((p >> 7) - 63.5) * scale) / 2.56};
            // Reservoir sample one control in the neighborhood.
            int found = 0;
            const double reach = prioritizeTips ? (step % 6 == 0 ? 5.2 : 2.8)
                                                : (step % 6 == 0 ? 6.5 : 3.8);
            for (int u = 0; u < n; u++)
                for (int v = 0; v < lengths[u]; v++) {
                    Point d = routes[u][v] - loc;
                    if (d.x * d.x + d.y * d.y < reach * reach && rng() % (++found) == 0) {
                        i = u;
                        j = v;
                    }
                }
            if (!found) continue;
        }
#ifdef BIMOJI_FOCUS_ERRORS
        // Reserve every fourth attempt for the ordinary search.
        const Pull *pull = nullptr;
        if (!matchSkeleton && !pulls.empty() && step % 4 != 0) {
            pull = &pulls[choose(rng)];
            i = pull->line;
            j = pull->point;
        }
#endif
        Line trial = routes[i];
        double a = 6.2831853 * randf();
        double r = varied ? .015 + randf() * randf() * (step % 3 == 0 ? 3.2 : .75)
                          : .08 + randf() * randf() * .88;
        Point offset{cos(a) * r, sin(a) * r};
#ifdef BIMOJI_FOCUS_ERRORS
        if (pull && step % 3 != 0 && pull->shift.norm() > .05)
            offset = offset * .48 + pull->shift * (.08 + randf() * .9);
#endif
        trial[j] = trial[j] + offset;
        if (varied && step % 5 == 2 && lengths[i] >= 3) {
            // Resample the middle point close to the chord of a bend.
            int k = clamp(j, 1, lengths[i] - 2);
            Point chord = routes[i][k + 1] - routes[i][k - 1];
            trial[k] = routes[i][k - 1] + chord * randf() + offset * .32;
        } else if (varied && step % 5 == 1) {
            // Adjust curvature while limiting the drift of the stroke.
            for (int k = max(0, j - 1); k <= min(j + 1, lengths[i] - 1); k++)
                if (k != j)
                    trial[k] = trial[k] - offset * (.12 + .8 * randf());
        } else if ((paired || varied) && step % 4 == 3) {
            // Probe a small rotation or parallel shift across a span.
            const int radius = 1 + rng() % 4;
            for (int k = max(0, j - radius); k <= min(j + radius, lengths[i] - 1); k++) {
                double w =
                    (step % 8 == 3) ? 1. - fabs(k - j) / (1 + radius) : double(k - j) / radius;
                trial[k] = routes[i][k] + offset * w;
            }
        } else if (step % 5 == 0) {
            for (int k = max(0, j - 1); k <= min(j + 1, lengths[i] - 1); k++)
                if (k != j)
                    trial[k] = trial[k] + offset * .6;
        }
        if (varied && step % 5 == 0) {
            if (step % 10 == 0) {
                // Translate the entire stroke, preserving sample intervals.
                for (int k = 0; k < lengths[i]; k++)
                    trial[k] = routes[i][k] + offset;
            } else if (lengths[i] >= 3) {
                int k = clamp(j, 1, lengths[i] - 2);
                Point chord = routes[i][k + 1] - routes[i][k - 1];
                trial[k] = routes[i][k - 1] + chord * (.5 + randf() * .4);
                trial[k - 1] = routes[i][k - 1] + offset * .33;
                trial[k + 1] = routes[i][k + 1] - offset * .33;
            }
        }
        if (normalMoves && step % 6 != 0) {
            // Leave one ordinary edit in six. Otherwise move a short span
            // across its tangent, or extend/retract a tip along the stroke.
            trial = routes[i];
            const int last = lengths[i] - 1;
            const int radius = 1 + rng() % 4;
            const int kind = (step + seed) % 5;
            if (kind == 0) j = (rng() & 1) ? last : 0;
            auto tangent = [&](int k) {
                return routes[i][min(last, k + 1)] - routes[i][max(0, k - 1)];
            };
            Point center = tangent(j);
            if (center.norm() < .05) continue;
            center = center * (1. / center.norm());
            const double strength = (.025 + randf() * randf() * (kind == 0 ? 2.4 : 1.12)) *
                                    ((rng() & 1) ? -1 : 1);
            const double drift = (randf() - .5) * .26;
            for (int k = max(0, j - radius); k <= min(last, j + radius); k++) {
                Point along = tangent(k);
                along = along.norm() < .05 ? center : along * (1. / along.norm());
                if (along.x * center.x + along.y * center.y < 0) along = along * (-1);
                const Point normal{-along.y, along.x};
                const double angle = 3.141592653589793 * (double(k - j) / (radius + 1.));
                double w = .5 + .5 * cos(angle);
                if (kind == 1) w = sin(angle);
                if (kind == 2) w = k == j ? 1. : -.35 * w;
                if (kind == 3) w = 1.;
                Point move = kind == 0 ? along * strength + normal * drift
                                       : normal * strength + along * drift;
                trial[k] = routes[i][k] + move * w;
            }
        }
        if (any_of(trial.begin(), trial.end(),
                   [](Point q) { return q.x < 2 || q.y < 2 || q.x > 98 || q.y > 98; }))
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
        Box box = differenceBounds(alt, old);
        if (box.r < 0)
            continue;
        Box region;
        for (int k = 0; k < 2; k++)
            region.add(int(((k ? box.r : box.x) - args[2] - args[4] * .5) / scale + 64),
                       int(((k ? box.b : box.y) - args[3] - args[5] * .5) / scale + 64));
        region.grow(2);
        // Only this rectangle is recomposited. Keep the working raster and
        // last accepted raster in sync without copying the full canvas twice.
        auto copyBox = [&](Tile &dst, const Tile &src) {
            for (int y = box.y; y <= box.b; y++) {
                const int begin = y * 256 + box.x;
                memcpy(&dst[begin], &src[begin], box.r - box.x + 1);
            }
        };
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
        const Box crop{int(args[2]), int(args[3]), int(args[2])+int(args[4])-1,
                       int(args[3])+int(args[5])-1};
        bool slide = project;
#ifdef BIMOJI_SLIDE_EDGES
        slide = slide || matchSkeleton;
#endif
        bool valid = keepsCrop(accepted, paper, box, crop, slide);
        Img m = mask;
        Box change;
        double area = 0, gain = 0;
#ifdef BIMOJI_TIP_INK
        double localLoss = 0;
#endif
        if (valid)
            for (int y = max(10, region.y); y <= min(117, region.b); y++)
                for (int x = max(10, region.x); x <= min(117, region.r); x++) {
                    int p = 128 * y + x, k = idx[p];
                    if (k < 0 || k >= 65536 - 257)
                        continue;
                    // Only skip if both inputs are identical to the original
                    // four pixels. On a previous edit the interpolation order
                    // can still affect tie-breaking even at equal opacities.
                    if (matchSkeleton && !memcmp(paper.data()+k, base.data()+k, 2) &&
                        !memcmp(paper.data()+k+256, base.data()+k+256, 2) &&
                        !memcmp(accepted.data()+k, base.data()+k, 2) &&
                        !memcmp(accepted.data()+k+256, base.data()+k+256, 2))
                        continue;
                    double difference = delta(p);
                    if (paired && difference == 0)
                        continue;
                    double v = clamp(pixels[p] + difference, 0., 255.);
                    m[p] = v >= 114.5;
                    if (m[p] != mask[p])
                        change.add(x, y);
                    auto dif = [&](int t) { return int(accepted[t]) - int(base[t]); };
                    double u = pixels[p] +
                               (1 - fy[y]) * ((1 - fx[x]) * dif(k) + fx[x] * dif(k + 1)) +
                               fy[y] * ((1 - fx[x]) * dif(k + 256) + fx[x] * dif(k + 257));
                    u = clamp(u, 0., 255.);
                    if (matchSkeleton) {
                        area += fabs(v - ref[p]) - fabs(u - ref[p]);
#ifdef BIMOJI_TIP_INK
                        if (localMask[p]) {
                            int want = ref[p] >= 115;
                            localLoss += localMask[p] * ((m[p] != want) - (mask[p] != want)
                                + .21 * (fabs(v - ref[p]) - fabs(u - ref[p])) / 255.);
                        }
#endif
                        continue;
                    }
                    gain += args[8 + p] * ((v > 20 ? v : 0) - (u > 20 ? u : 0));
                    // A first-order gradient overestimates large moves away from the baseline.
                    gain -= (centerFirst ? 3e-10 : 7e-10) * (v - u) * (v + u - 2 * pixels[p]);
                    area += fabs(v - ref[p]) - fabs(clamp(u, 0., 255.) - ref[p]);
                }
        if (matchSkeleton) {
            if (!valid || area > 4000 || wobble(newReversal, newTurns) > 0) {
                copyBox(paper, accepted);
                continue;
            }
            Img candidate = m;
            double progress = 0;
            Box affected = change.r < 0 ? change : sk.update(candidate, change, trackTips ? &weights : nullptr, &progress);
            const auto &want = gold.masks.back();
            int deltaCount = 0;
            for (int y = affected.y; y <= affected.b; y++)
                for (int x = affected.x; x <= affected.r; x++) {
                    int p = y * 128 + x;
                    int changeCost = (candidate[p] != want[p]) - (sk.masks.back()[p] != want[p]);
                    deltaCount += prioritizeTips ? weights[p] * changeCost : changeCost;
                }
            // Ink is a tie breaker. Periodic reheating lets the search
            // leave a local minimum, while winner retains the best mask.
            double temp = prioritizeTips
                ? (fewest >= tipWeight ? 1.65 : .71) * (1 - double(step % 3300) / 3520)
                : .65 - .61 * double(step % 2600) / 2600;
            double score = deltaCount + clamp(area / 2400., -.48, .48);
            if (trackTips) {
                score -= (step % 3300 < 2000 ? .83 : .36) * progress;
                if (fewest >= tipWeight) temp *= .72;
            }
#ifdef BIMOJI_TIP_INK
            if (fewest >= tipWeight) {
                double alpha = 1. - double(step % 3300) / 3300;
                score += localLoss * alpha * .87;
                temp += .46 * alpha;
            }
#endif
            if (score > 0 && randf() > exp(-score / temp)) {
                copyBox(paper, accepted);
                continue;
            }
            copyBox(accepted, paper);
            turns = newTurns;
            reversal = newReversal;
            total += alt.points - old.points;
            len += alt.length - old.length;
            swap(old, alt);
            routes[i] = trial;
            if (change.r >= 0) {
                mask = m;
                sk.commit(mask, change);
                collectErrors();
                int costAfter = mismatchCost();
                if (costAfter < fewest) {
                    fewest = costAfter;
                    winner = routes;
                }
            }
            count++;
            continue;
        }
        if (!valid || area > (centerFirst ? 3100 : focusCell ? 2500 : varied ? 1200 : 650) ||
            (change.r < 0 && smoother <= 0 && (gain <= 0 || overlap >= overlapGoal))) {
            copyBox(paper, accepted);
            continue;
        }
        Img candidate = m;
        Box affected = change.r < 0 ? change : sk.update(candidate, change);
        if (affected.r < 0 && smoother <= 0 && (gain <= 0 || overlap >= overlapGoal)) {
            copyBox(paper, accepted);
            continue;
        }
        auto &prev = sk.masks.back();
        Img next = prev;
        for (int y = affected.y; y <= affected.b; y++)
            for (int x = affected.x; x <= affected.r; x++)
                next[128 * y + x] = candidate[128 * y + x];
        affected.grow(5);
        Grid g = grid;
        if (affected.r >= 0 && trackAgreement) {
            agreement.restore(affected);
            g.agreement = &agreement;
        }
        for (int y = affected.y; y <= affected.b; y++)
            for (int x = affected.x; x <= affected.r; x++) {
                int p = 128 * y + x;
                if (prev[p])
                    g.add(prev, p, -1);
                if (next[p])
                    g.add(next, p, 1);
            }
        if (g.agreement) {
            g.mismatch = agreement.loss(g.mass);
            g.agreement = nullptr;
        }
        if (paired) {
            double quality = cost(g, overlap + gain) - smoother;
            if (quality < minimum + pairLimit) {
                bool dup = false;
                for (auto &x : pool)
                    if (x.stroke == i && fabs(x.quality - quality) < 1e-7) {
                        dup = true;
                        break;
                    }
                if (!dup) {
                    int first = 0, last = lengths[i] - 1;
                    if (project) {
                        auto unchanged = [&](int k) {
                            return trial[k].x == routes[i][k].x && trial[k].y == routes[i][k].y;
                        };
                        while (first <= last && unchanged(first)) first++;
                        while (first <= last && unchanged(last)) last--;
                    }
                    if (first <= last)
                        pool.push_back({i, alt.points - old.points, trial, g, gain, smoother,
                                        quality, affected, first, last});
                }
            }
            copyBox(paper, accepted);

            continue;
        }
        if (cost(g, overlap + gain) - smoother + area * .000000018 + 1e-6 <
                cost(grid, overlap) + allowance &&
            cost(g, overlap + gain) + wobble(newReversal, newTurns) < minimum + .00035) {
            copyBox(accepted, paper);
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
                grid = layout(sk.masks.back());
            }
            double nextScore = cost(grid, overlap) + wobble(reversal, turns);
            if (nextScore < minimum) {
                minimum = nextScore;
                winner = routes;
            }
            count++;
        } else
            copyBox(paper, accepted);
    }
    // Pair separated edits using their measured changes in the 48 grid
    // values. Remove used edits before proposing the next combination.
    if (paired) {
        sort(pool.begin(), pool.end(),
             [](const auto &a, const auto &b) { return a.quality < b.quality; });
        if (pool.size() > 720)
            pool.resize(720);
        auto plus = [&](Grid &g, const Response &a) {
            for (int k = 0; k < 48; k++)
                g.v[k] += a.g.v[k] - grid.v[k];
            g.mass += a.g.mass - grid.mass;
            g.mismatch += a.g.mismatch - grid.mismatch;
        };
        auto disjoint = [globalTriples](const Response &a, const Response &b) {
            auto r = a.region, s = b.region;
            const int tolerance = globalTriples ? 0 : 4;
            return (a.stroke != b.stroke || a.last + 1 < b.first || b.last + 1 < a.first) &&
                   (r.x > s.r - tolerance || r.r < s.x + tolerance ||
                    r.y > s.b - tolerance || r.b < s.y + tolerance);
        };
        for (int attempt = 0; attempt < variants; attempt++) {
            Grid current = grid;
            vector<int> chosen;
            double match = overlap, smooth = 0;
            double best = cost(current, match) + wobble(reversal, turns);
            int samples = total;
#ifdef BIMOJI_EDIT_BEAM
            // Retain multiple disjoint partial plans, even if an early move
            // is unfavorable. Only a strict improvement can replace chosen.
            if (globalTriples) {
                struct Plan {
                    Grid state;
                    vector<int> edits;
                    double match, smooth;
                    int samples;
                };
                vector<Plan> front{{grid, {}, overlap, 0, total}};
                for (int depth = 0; depth < 7 && !front.empty(); ++depth) {
                    using Child = tuple<double, int, int>;
                    priority_queue<Child> top;
                    for (int parent = 0; parent < int(front.size()); ++parent) {
                        const auto &plan = front[parent];
                        for (int k = 0; k < int(pool.size()); ++k) {
                            const auto &edit = pool[k];
                            if (plan.samples + edit.n > 500) continue;
                            bool legal = true;
                            for (int idx : plan.edits) {
                                if (!disjoint(pool[idx], edit)) {
                                    legal = false;
                                    break;
                                }
                            }
                            if (!legal) continue;
                            Grid next = plan.state;
                            plus(next, edit);
                            double score = cost(next, plan.match + edit.gain) +
                                max(0., wobble(reversal, turns) - plan.smooth - edit.smooth);
                            if (score < best) {
                                best = score;
                                chosen = plan.edits;
                                chosen.push_back(k);
                            }
                            if (top.size() < 420 || score < get<0>(top.top())) {
                                top.emplace(score, parent, k);
                                if (top.size() > 420) top.pop();
                            }
                        }
                    }
                    if (best <= goal) break;
                    vector<Child> children;
                    while (!top.empty()) {
                        children.push_back(top.top());
                        top.pop();
                    }
                    vector<Plan> next;
                    for (auto it = children.rbegin(); it != children.rend() && next.size() < 86; ++it) {
                        auto [value, parent, k] = *it;
                        Plan candidate = front[parent];
                        auto &v = candidate.edits;
                        v.insert(lower_bound(v.begin(), v.end(), k), k);
                        if (any_of(next.begin(), next.end(), [&](const Plan &p){return v == p.edits;}))
                            continue;
                        const auto &edit = pool[k];
                        plus(candidate.state, edit);
                        candidate.match += edit.gain;
                        candidate.smooth += edit.smooth;
                        candidate.samples += edit.n;
                        next.push_back(std::move(candidate));
                    }
                    front.swap(next);
                }
            } else
#endif
            for (int iter = 0; iter < 9; iter++) {
                int a = -1, b = -1, c = -1;
                priority_queue<tuple<double, int, int>> topPairs;
                auto legal = [&](int u) {
                    for (int p : chosen)
                        if (!disjoint(pool[p], pool[u]))
                            return false;
                    return true;
                };
                for (int i = 0; i < int(pool.size()); i++) {
                    auto &p = pool[i];
                    if (!legal(i))
                        continue;
                    Grid g = current;
                    plus(g, p);
                    double val = cost(g, match + p.gain) +
                                 max(0., wobble(reversal, turns) - smooth - p.smooth);
                    if (val < best && samples + p.n <= 500) {
                        best = val;
                        a = i;
                        b = -1;
                    }
                    if (iter > (globalTriples ? 1 : 2) || i >= pairWidth)
                        continue;
                    for (int j = i + 1; j < int(pool.size()); j++) {
                        auto &q = pool[j];
                        if (samples + p.n + q.n > 500 || !disjoint(p, q) || !legal(j))
                            continue;
                        Grid pair = g;
                        plus(pair, q);
                        double v = cost(pair, match + p.gain + q.gain) +
                                   max(0., wobble(reversal, turns) - smooth - p.smooth - q.smooth);
                        if (project && iter == 0 &&
                            (topPairs.size() < pairCount || v < get<0>(topPairs.top()))) {
                            topPairs.emplace(v, i, j);
                            if (topPairs.size() > pairCount) topPairs.pop();
                        }
                        if (v < best) {
                            best = v;
                            a = i;
                            b = j;
                        }
                    }
                }
                // A third edit can balance residuals left by a promising pair.
                while (!topPairs.empty()) {
                    auto [value, i, j] = topPairs.top();
                    topPairs.pop();
                    auto &p = pool[i], &q = pool[j];
                    Grid pair = current;
                    plus(pair, p);
                    plus(pair, q);
                    for (int k = 0; k < int(pool.size()); k++) {
                        auto &r = pool[k];
                        if (samples + p.n + q.n + r.n > 500 || !disjoint(p, r) || !disjoint(q, r))
                            continue;
                        Grid next = pair;
                        plus(next, r);
                        double v = cost(next, match + p.gain + q.gain + r.gain) +
                            max(0., wobble(reversal, turns) - smooth - p.smooth - q.smooth - r.smooth);
                        if (v < best) {
                            best = v;
                            a = i;
                            b = j;
                            c = k;
                        }
                    }
                }
                if (a < 0)
                    break;
                for (int i : {a, b, c})
                    if (i >= 0) {
                        auto &p = pool[i];
                        chosen.push_back(i);
                        plus(current, p);
                        match += p.gain;
                        smooth += p.smooth;
                        samples += p.n;
                    }
                if (best <= goal)
                    break;
            }
            winner = routes;
            for (int i : chosen) {
                const auto &edit = pool[i];
                for (int k = edit.first; k <= edit.last; k++)
                    winner[edit.stroke][k] = edit.line[k];
            }
            int cur = 0;
            for (auto &line : winner)
                for (auto p : line)
                    paths[pos * attempt + cur++] = p;
            if (attempt == 0) {
                out[1] = pool.size();
                out[2] = best;
                out[3] = chosen.size();
            }
            sort(chosen.rbegin(), chosen.rend());
            for (int i : chosen)
                pool.erase(pool.begin() + i);
        }

        return minimum;
    }
    pos = 0;
    for (auto &line : winner)
        for (auto &p : line)
            paths[pos++] = p;
    out[1] = count;
    return grid.loss(target);
}

extern "C" double fit_candidates(int n, int *lengths, Point *paths, Byte *pixels, Byte *ref,
                            Byte *stamps, double *args, double *target, int seed, int steps,
                            double goal, double *out, int variants) {
    return fit_impl(n, lengths, paths, pixels, ref, stamps, args, target, seed, steps,
                    goal, out, variants, false);
}

extern "C" double fit_center(int n, int *lengths, Point *paths, Byte *pixels, Byte *ref,
                            Byte *stamps, double *args, double *target, int seed, int steps,
                            double goal, double *out, int variants) {
    return fit_impl(n, lengths, paths, pixels, ref, stamps, args, target, seed, steps,
                    goal, out, variants, true);
}
extern "C" double fit_worst_cell(int n, int *lengths, Point *paths, Byte *pixels, Byte *ref,
                            Byte *stamps, double *args, double *target, int seed, int steps,
                            double goal, double *out, int variants) {
    return fit_impl(n, lengths, paths, pixels, ref, stamps, args, target, seed, steps,
                    goal, out, variants, false, true);
}
extern "C" double fit_projection(int n, int *lengths, Point *paths, Byte *pixels, Byte *ref,
                            Byte *stamps, double *args, double *target, int seed, int steps,
                            double goal, double *out, int variants) {
    return fit_impl(n, lengths, paths, pixels, ref, stamps, args, target, seed, steps,
                    goal, out, variants, false, true, true);
}
extern "C" double fit_recover(int n, int *lengths, Point *paths, Byte *pixels, Byte *ref,
                            Byte *stamps, double *args, double *target, int seed, int steps,
                            double goal, double *out, int variants) {
    return fit_impl(n, lengths, paths, pixels, ref, stamps, args, target, seed, steps,
                    goal, out, variants, false, false, true);
}
extern "C" double fit_mixed_projection(int n, int *lengths, Point *paths, Byte *pixels, Byte *ref,
                            Byte *stamps, double *args, double *target, int seed, int steps,
                            double goal, double *out, int variants) {
    return fit_impl(n, lengths, paths, pixels, ref, stamps, args, target, seed, steps,
                    goal, out, variants, false, true, true, true);
}

// Keep all previous entry points on the 32x32 atlas, even for older callers.
extern "C" double fit_fine(int n, int *lengths, Point *paths, Byte *pixels, Byte *ref,
                           Byte *stamps, double *args, double *target, int seed, int steps,
                           double goal, double *out, int variants, int center, int cell,
                           int project, int mixed) {
    return fit_impl(n, lengths, paths, pixels, ref, stamps, args, target, seed, steps,
                    goal, out, variants, center, cell, project, mixed, 7);
}

extern "C" double fit_normal(int n, int *lengths, Point *paths, Byte *pixels, Byte *ref,
                           Byte *stamps, double *args, double *target, int seed, int steps,
                           double goal, double *out, int variants, int center, int cell,
                           int project, int mixed) {
    return fit_impl(n, lengths, paths, pixels, ref, stamps, args, target, seed, steps,
                    goal, out, variants, center, cell, project, mixed, 7, true);
}

extern "C" double fit_skeleton(int n, int *lengths, Point *paths, Byte *pixels, Byte *ref,
                              Byte *stamps, double *args, double *target, int seed, int steps,
                              double goal, double *out, int variants) {
    return fit_impl(n, lengths, paths, pixels, ref, stamps, args, target, seed, steps,
                    goal, out, 1, false, true, false, false, 7, false, true);
}
