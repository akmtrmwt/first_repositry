// Standalone differential test for the native fixed-crop search.
#include "layout_fit.cpp"
#include <iostream>

int main() {
    Tile initial{};
    Box crop{20, 25, 90, 95};
    initial[25*256+20] = initial[95*256+90] = 21;
    auto trial = initial;
    trial[25*256+20] = 20;
    trial[25*256+21] = 21;
    if (keepsCrop(initial, trial, crop, crop, true)) return 1; // lost left
    trial[26*256+20] = 21;
    if (!keepsCrop(initial, trial, crop, crop, true)) return 1;
    if (keepsCrop(initial, trial, crop, crop, false)) return 1;
    trial[96*256+40] = 21;
    if (keepsCrop(initial, trial, Box{20,25,90,96}, crop, true)) return 1;
    trial = initial;
    trial[95*256+90] = 0;
    if (keepsCrop(initial, trial, crop, crop, true)) return 1; // lost bottom and right
    if (!keepsCrop(initial, initial, crop, crop, false)) return 1;
    initThinningRules();
    Img target{};
    int p = 64 * 128 + 64;
    target[p] = 1;
    if (skeletonWeight(target, p) != 1) return 1;
    target[p + 129] = 1;
    if (skeletonWeight(target, p) != tipWeight || skeletonWeight(target, p + 1) != 1)
        return 1;
    target[p - 1] = 1;
    if (skeletonWeight(target, p) != 1 || skeletonWeight(target, p - 1) != tipWeight)
        return 1;
    target[0] = 1;
    if (skeletonWeight(target, 0) != 1) return 1;
    mt19937 gen(167);
    // Compare the scanline shortcut with checking every pixel. Include
    // identical strokes, shared ink, isolated dots and distant edits.
    Ink a{}, b{};
    for (int i = 0; i < 120; ++i) {
        a.clear();
        b.clear();
        for (int j = 0; j < i; ++j) {
            int x = gen() % 256, y = gen() % 256;
            a.box.add(x, y);
            b.box.add(x, y);
            a.data[y * 256 + x] = 127;
            b.data[y * 256 + x] = (j % 3 || i % 7 == 0) ? 127 : 255;
        }
        Box expected;
        for (int p = 0; p < 65536; ++p)
            if (a.data[p] != b.data[p]) expected.add(p % 256, p / 256);
        Box actual = differenceBounds(a, b);
        if (tie(actual.x, actual.y, actual.r, actual.b) !=
            tie(expected.x, expected.y, expected.r, expected.b)) return 1;
    }
    gen.seed(167);
    int longer = 0, shorter = 0;
    for (int phase = 0; phase < 5; ++phase) {
        Img mask{};
        Skeleton fast, baseline;
        fast.build(mask);
        fast.countInk();
        for (int i = 0; i < 240; ++i) {
            int x = 8 + gen() % 90, y = 8 + gen() % 90;
            int w = 1 + gen() % 20, h = 1 + gen() % 20;
            if (i % 10 == 0) {
                x = y = 8;
                w = h = 112;
            }
            Box box{x, y, x + w - 1, y + h - 1};
            Byte value = gen() % 2;
            for (int v = y; v < y + h; ++v)
                for (int u = x; u < x + w; ++u)
                    mask[v * 128 + u] = i % 4 ? value : gen() % 2;
            auto before = fast.masks.size();
            fast.commit(mask, box);
            baseline.build(mask);
            baseline.countInk();
            if (fast.sizes != baseline.sizes || fast.masks != baseline.masks) {
                cerr << "Mismatch at phase " << phase << ", edit " << i << '\n';
                return 1;
            }
            longer += fast.masks.size() > before;
            shorter += fast.masks.size() < before;
        }
    }
    cout << "1200 edits matched, " << longer << " longer, " << shorter << " shorter\n";
    return longer && shorter ? 0 : 1;
}
