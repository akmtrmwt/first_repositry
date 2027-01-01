// Standalone differential test for the native fixed-crop search.
#include "layout_fit.cpp"
#include <iostream>

int main() {
    initThinningRules();
    mt19937 gen(167);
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
