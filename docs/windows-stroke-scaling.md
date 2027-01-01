# 筆画ごとの拡縮で縦横比を調整する

ルール6の採点では、128×128画素の中心線を求めた後、お手本と描画の縦横比に応じて座標を補正する。「才」の旧経路は中心線の284画素がすべて一致していたが、お手本の162×172に対して描画は170×181だったため、補正後の線の分布に差が残っていた。

| 「才」のオフライン計測 | 旧経路 | 新経路 |
|---|---:|---:|
| 描画の幅×高さ | 170×181 | 176×187 |
| 中心線の不一致画素 | 0 | 0 |
| 分布の評価 | 99.9049 | 99.9754 |
| 中心線の一致度 | 99.9990 | 99.9999 |
| 総合点 | 99.90 | 99.95 |
| 入力数 | 333 | 385 |
| 推定秒数 | 3.519 | 4.907 |

`--scale-strokes` は、位置とサイズの減点を考慮した上限が目標以上で、縦横比の相対誤差が現状の45%未満になる整数サイズを、長辺の変化が小さい順に最大3つ試す。各筆画の制御点の平均位置を移動し、その周囲の拡縮を5段階で弱めながら折り返しの減点が少ない形を探す。その後、中心線のずれを修正し、全体を再採点して得点が上がった経路だけを保存する。入力数や時間が増えることがある。すでに縦横比が一致する文字は対象外となる。

## 「才」を再現する

[オフライン探索の準備](windows-rule6-998.md)と同じフォント、Windowsのお手本、氏の補正データ、Chromiumを使用する。リポジトリ直下の Bash で実行する。旧経路は専用ファイルに書き出すため、対戦用の経路は変わらない。

```bash
mkdir -p runs/repro-strokes
git show ba659fe:profiles/site-windows.jsonl > runs/repro-strokes/base.jsonl
g++ -O3 -std=c++17 -march=native -shared -fPIC layout_fit.cpp -o runs/repro-strokes/layout.so
python aspect_fit.py --scale-strokes --goal 99.95 --rounds 1800 --polish 1100 --seed 193991 --chars 才 --catalog runs/repro-strokes/base.jsonl --root runs/repro-strokes --library runs/repro-strokes/layout.so
```

今回の環境で `runs/repro-strokes/才.json` に相当する出力の経路IDは `c1e63175da42d1f5c650`。採点器と制限値は従来のまま。ブラウザの描画差があるため、上記は実対戦の得点保証ではない。
