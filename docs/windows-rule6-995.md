# ルール6で99.50点を目指す探索

`1257be8` の Windows 予測で99.50点に満たなかった994字を対象にする。残り74字は維持する。[探索結果](windows-rule6-995.csv)の before は今回の開始時、after は採用済みの予測点。[全字予測](windows-scores.csv)の before はルール6導入時の値。

1. `fill_routes.py` で不足するインクを補い、中心線と4×4区画の線の向き・分布を調整する。各字に対して99.50点まで探索する。
2. `layout_fit.py` は候補の選択に C++ を使う。Chromium の筆先を縦横1/32画素間隔で見本にし、筆画を動かした際の濃度差を128×128画素のお手本と同じ座標に変換する。中心線を細くする処理では、各段階で変化する範囲を追跡して再計算する。4×4区画の評価が改善する移動を組み合わせ、ブラウザでまとめて描き直す。必要に応じて1画ずつも試す。
3. 候補選択の近似では中心線の一致度や正規化の丸め差で点がずれる。採用時はWindowsの手本とPython採点器を使用し、点数が上がった経路だけを保存する。「氏」は専用手本を使う。上限は80画、500入力、推定9秒。実機での所要時間は[別途計測](windows-strokes80.md)する。

## ローカルでの追加探索

Linux、C++17、Python環境と[ルール6用のデータ](windows-rules6.md)を使う。過去の探索途中の結果を利用するには同じ出力先を指定する。新しい出力先ではその時点の Windows 経路から開始する。候補の探索と採用は別々に実行する。

```bash
export OPENBLAS_NUM_THREADS=1
python fill_routes.py --out runs/r6995 --custom runs/inv990/custom.json --polish --repack --goal 99.5 --seed 713021 --rounds 260
g++ -std=c++17 -O3 -march=native -fPIC -shared layout_fit.cpp -o runs/liblayout.so
python layout_fit.py --root runs/r6995 --custom runs/inv990/custom.json --library runs/liblayout.so --seed 258032 --steps 11000
python -c 'from floor_checkpoint import Path, checkpoint; checkpoint(Path("runs/r6995"),99.5,local=True,name="windows-rule6-995")'
```

追加探索では乱数の初期値を変更する。`--chars 候氏` のように対象を限定できる。すでに目標到達済みの文字は処理しない。試験段階で別の初期値を適用した文字もあるため、上記は追加探索の例である。

## 重なりと中心線の再調整

現在の候補選択では、2種類のぼかしによる再現率・適合率と面積一致度から、画素ごとのインク量を変えたときの得点の変化を推定する。大きな移動は推定誤差が増えるので、出発点からの濃度差の二乗に応じて割り引く。筆先が短い間隔で逆方向に曲がる場合も、揺れによる減点が増える候補は避ける。

中心線の一致度が低い場合は、描画からお手本、お手本から描画への両方向で、近傍の中心線との距離と向きを比較する。候補選択では10画素までの近傍に絞る。いずれの推定も採用判定には使わず、最後は両方向の距離と面積一致度を再計算する。候補全体の反映と、元の経路から1画ごとに採用した場合の両方を試す。候補全体で目標に達したら、その時点で再採点に進む。

初回と同じ出力先に、別の初期値で再探索する例を示す。共有ライブラリは現在のソースでビルドしたものを使う。

```bash
python layout_fit.py --root runs/r6995 --custom runs/inv990/custom.json --library runs/liblayout.so --seed 625819 --steps 7000 --margin .035
BIMOJI_LAYOUT=runs/liblayout.so BIMOJI_CUSTOM=runs/inv990/custom.json python -m unittest test_layout_fit
```

## 複数の筆画の組み合わせ

標準の追加探索では、初めは小さな減点を一定の確率で許し、終盤は改善した候補だけを採る。途中で見つけた最良経路を返す。

`--paired` では1画ずつ動かし、16区画の線の量と向きに生じた変化を記録する。異なる場所の変更を組み合わせたときの点数を近似し、4通りの組み合わせをブラウザで検証する。1画ずつの変更では増えた減点が、別の画の変更で相殺される場合も探せる。画数や入力数、予測点の最終判定は従来と同じ。

```bash
python layout_fit.py --root runs/r6995 --custom runs/inv990/custom.json --library runs/liblayout.so --paired --seed 423791 --steps 23000 --margin .08
```
