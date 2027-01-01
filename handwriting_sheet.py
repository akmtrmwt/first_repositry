"""Export an offline comparison of the adaptive mouse paths, without opening a match."""
import argparse
from pathlib import Path
from xml.sax.saxutils import escape

from adaptive_score import CHROME_HAND_CATALOG, HAND_CATALOG, INITIAL_TARGET, load_handwriting, shape_for_target
from optimize_ki import samples


def stroke_path(stroke):
    """Use the same midpoint quadratic interpolation as raster.js."""
    pts = [(p["x"]*100, p["y"]*100) for p in stroke]
    path = [f"M{pts[0][0]:.2f} {pts[0][1]:.2f}"]
    for a, b in zip(pts[1:-1], pts[2:]):
        path.append(f"Q{a[0]:.2f} {a[1]:.2f} {(a[0]+b[0])/2:.2f} {(a[1]+b[1])/2:.2f}")
    path.append(f"L{pts[-1][0]:.2f} {pts[-1][1]:.2f}")
    return " ".join(path)


def sheet(rows, chars, targets):
    width = 130 + 165*len(chars)
    height = 93 + 173*len(targets)
    items = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
             f'width="{width}" height="{height}" font-family="sans-serif" text-anchor="middle">',
             '<rect width="100%" height="100%" fill="#f4f6f5"/>',
             '<text x="24" y="30" text-anchor="start" fill="#254e49" font-size="17">'
             '手書きモード　｜　Windows 予測点・マウスを押す回数</text>']
    for i, char in enumerate(chars):
        x = 200+165*i
        items.append(f'<text x="{x}" y="69" font-size="22" fill="#214441">{escape(char)}</text>')
    for j, target in enumerate(targets):
        y = 83+173*j
        items.append(f'<text x="58" y="{y+70}" font-size="14" fill="#254e49">目標 {target:g} 点</text>')
        for i, c in enumerate(chars):
            row = shape_for_target(rows[c], target)
            strokes = samples(row["paths"], row["speed"], char=c)["strokes"]
            x = 200+165*i
            items.extend([f'<rect x="{x-77}" y="{y}" width="154" height="164" rx="6" fill="white"/>',
                          f'<g transform="translate({x-67} {y}) scale(1.34)" fill="none">',
                          '<path d="M50 5V95M5 50H95" stroke="#ccdcd7" stroke-width=".55" stroke-dasharray="2 2"/>'])
            for stroke in strokes:
                items.append(f'<path d="{stroke_path(stroke)}" stroke="#183635" stroke-width="2.9" '
                             'stroke-linecap="round" stroke-linejoin="round"/>')
            items.append(f'</g><text x="{x}" y="{y+151}" fill="#286559" font-size="14">'
                         f'{row["score"]:.2f} 点　{len(strokes)} 回</text>')
    return "\n".join(items+["</svg>", ""])


def steps(row, target):
    """Mark each pen-down point and show one stroke at a time."""
    result = shape_for_target(row, target)
    strokes = samples(result["paths"], result["speed"], char=row["char"])["strokes"]
    width = 648
    height = 84 + 174*((len(strokes)+3)//4)
    items = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
             f'width="{width}" height="{height}" font-family="sans-serif">',
             '<rect width="100%" height="100%" fill="#f4f6f5"/>',
             f'<text x="16" y="29" font-size="18" fill="#183635">{escape(row["char"])}　'
             f'目標 {target:g} 点　予測 {result["score"]:.2f} 点</text>',
             '<text x="16" y="57" font-size="14" fill="#254e49">丸から書き始め、緑の線を一度だけ引きます。</text>']
    for i, stroke in enumerate(strokes):
        x, y = 8+160*(i%4), 72+174*(i//4)
        items.extend([f'<rect x="{x}" y="{y}" width="152" height="166" rx="6" fill="white"/>',
                      f'<text x="{x+10}" y="{y+19}" font-size="13" fill="#254e49">{i+1}</text>',
                      f'<g transform="translate({x+6} {y+19}) scale(1.4)" fill="none" '
                      'stroke-width="2.9" stroke-linecap="round" stroke-linejoin="round">'])
        for j, line in enumerate(strokes[:i+1]):
            color = "#008363" if j == i else "#8a9b9a"
            items.append(f'<path d="{stroke_path(line)}" stroke="{color}"/>')
        items.append(f'<circle cx="{stroke[0]["x"]*100:.2f}" cy="{stroke[0]["y"]*100:.2f}" '
                     'r="2" stroke-width="1.4" stroke="#00674c" fill="white"/></g>')
    return "\n".join(items+["</svg>", ""])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", choices=("tor", "chrome"), default="tor")
    parser.add_argument("--chars", default="一二十木今教")
    parser.add_argument("--targets", type=float, nargs="+", default=[INITIAL_TARGET, INITIAL_TARGET + 5, 90])
    parser.add_argument("--steps", action="store_true", help="1字・1目標の書き方を順番に表示")
    parser.add_argument("--output", type=Path, default=Path("handwriting.svg"))
    args = parser.parse_args()
    rows = load_handwriting(CHROME_HAND_CATALOG if args.browser == "chrome" else HAND_CATALOG)
    if not args.chars or set(args.chars)-rows.keys() or not all(0 <= t <= 99.95 for t in args.targets):
        parser.error("対象文字と目標点を確認してください")
    if args.steps:
        if len(args.chars) != 1 or len(args.targets) != 1:
            parser.error("--steps では --chars と --targets を1つずつ指定してください")
        svg = steps(rows[args.chars], args.targets[0])
    else:
        svg = sheet(rows, args.chars, args.targets)
    args.output.write_text(svg, encoding="utf8")
