"""個人戦の表示見本とブラウザのフォント描画を照合する。入力・採点操作なし。"""
import json
import shutil

from playwright.sync_api import sync_playwright

from draw import SITE

RENDER = """
    function surface(n) {
        const canvas = document.createElement('canvas');
        canvas.width = canvas.height = n;
        return canvas.getContext('2d', {willReadFrequently:true});
    }
    function alpha(ctx) {
        const n = ctx.canvas.width;
        const rgba = ctx.getImageData(0, 0, n, n).data;
        const a = new Uint8ClampedArray(n*n);
        for (let i=0; i<a.length; i++) a[i]=rgba[4*i+3];
        return a;
    }
    function render(char, family, side, n = 128) {
        const ctx = surface(256);
        ctx.font = '600 189px ' + family;
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        ctx.fillText(char, 128, 135.68);
        return normalize(ctx, side, n);
    }
    function normalize(ctx, side, n=128, reuse=null) {
        let left = 256, top = 256, right = 0, bottom = 0;
        const rgba = ctx.getImageData(0,0,256,256).data;
        for (let i=0; i<65536; i++) {
            if (rgba[4*i+3] <= 20) continue;
            const x = i & 255, y = i >> 8;
            left = Math.min(left, x);
            top = Math.min(top, y);
            right = Math.max(right, x);
            bottom = Math.max(bottom, y);
        }
        const w = right-left+1, h = bottom-top+1;
        if (w <= 0 || h <= 0) throw Error('空の字形です');
        const scale = side / Math.max(w, h);
        const out = reuse || surface(n);
        if (reuse) out.clearRect(0,0,n,n);
        out.drawImage(ctx.canvas, left, top, w, h, (n-w*scale)/2, (n-h*scale)/2,
                      w*scale, h*scale);
        return {pixels:alpha(out), bounds:[w,h], origin:[left,top]};
    }
"""

CHECK = """
async image => {
    await image.decode();
    const label = image.closest('[role="img"]').getAttribute('aria-label');
    const char = label.replace(/^お手本\\s*/, '');
    if (Array.from(char).length !== 1) throw Error('お題を取得できません');
    const loaded = await document.fonts.load('600 189px "Bimoji Klee"', char);
    if (!loaded.length) throw Error('Bimoji Klee が未ロードです');

""" + RENDER + """
    const n = image.naturalWidth;
    if (n !== 128 || image.naturalHeight !== n) throw Error('見本サイズが変わりました');
    const model = surface(n);
    model.drawImage(image, 0, 0);
    const actual = alpha(model);
    if (!actual.some(a => a > 20)) throw Error('見本が空です');

    function compare(family) {
        const {pixels:guess, bounds} = render(char, family, 0.7*n);
        let different = 0, total = 0;
        actual.forEach((a, i) => {
            total += Math.abs(a-guess[i]);
            if (a !== guess[i]) different++;
        });
        return {different, meanAbsoluteError: total/actual.length, bounds};
    }
    return {char, pixels:actual.length, model:compare('"Bimoji Klee"'), control:compare('serif')};
}
"""


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        context = browser.new_context(service_workers="block")
        page = context.new_page()
        page.goto(SITE, wait_until="domcontentloaded")
        sample = page.locator('[role="img"][aria-label^="お手本"] img:visible')
        sample.wait_for(timeout=12000)
        page.evaluate("document.fonts.ready")
        context.set_offline(True)
        result = sample.evaluate(CHECK)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        browser.close()
        if result["model"]["different"]:
            raise SystemExit("見本と差分があります")


if __name__ == "__main__":
    main()
