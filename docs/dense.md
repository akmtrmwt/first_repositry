# 「鬱」と「議」のローカル描画実験

「鬱」はサイト配布の model-B2ELnnlW.woff2 に収録されていない。今回は同書体の Klee One SemiBold の TTF で参考測定した。配布版を誤って使った場合はシステムフォントで採点してしまうのを防ぐため停止する。「議」はサイト配布版に収録されている。どちらも実サイトとの得点差は未検証。

| 文字 | お手本 | 初期 | 調整後 | 調整後の時間 | お手本再現 | はみ出し少 | インク量比 |
|---|---|---:|---:|---:|---:|---:|---:|
| 鬱（29画） | 完全版・参考値 | 96.11 | 97.36 | 7.601秒 | 82% | 97% | 73% |
| 議（20画） | サイト配布版 | 69.41 | 97.65 | 6.133秒 | 85% | 96% | 76% |

![正規化したお手本と調整後の入力](dense-overlap.png)

濃紺は重なり、橙は塗り残し、青ははみ出し。採点用に正規化した画像の不透明度50%以上を着色した。[全4件の記録](dense-benchmark.csv)はオフラインの Chromium で各条件1回。344px角、目標速度300px/秒、補間間隔7px以下。時間は画間の移動を含み、フォントの読み込み・事前探索・採点を除く。実行環境によるばらつきは未測定。

「議」の上昇幅が大きかった主因は、骨格から検出した隣り合う横線の長短関係に対する減点。記録した入力を再生すると、[bar_loss](../skeleton.py) が初期の0.28から調整後の0になった。面の評価は0.8529から0.8495へわずかに下がっており、得点差の大半は横線の判定で説明できる。

## 手順

- フォントの字形に沿って[初期の座標列](../profiles/dense-base.json)を手作業で作成。「田」の格子専用の抽出や折り返しは使わず、[前回](ta.md)の総合点と面の評価を組み合わせる方法を適用した。
- マウスの基準線幅はお題の画数に応じて10画以下が3.3%、11〜15画が2.9%、16〜21画が2.5%、22画以上が2.1%。骨格を比較する側の固定幅は2.9%を維持した。
- [探索](../fit_dense.py)ではシード7で各120回、制御点を初期位置から用紙幅の1.5%以内で動かした。総合点に面の評価の10倍を足した値を探索に使用し、表には通常の総合点を掲載した。ブラウザ実測は[保存した経路](../profiles/dense.json)への入力を記録し、各点の座標と時刻から線幅を復元した。

## 再現

[配布フォントの準備](replay.md)に加えて「鬱」の測定には [Klee One SemiBold](https://github.com/google/fonts/tree/main/ofl/kleeone) を用意し、TTF のパスを KLEE_FULL に指定する。今回の TTF の SHA-256 は `b031ec426c23ca1143ef1f7d58bee7a79efe119ed654152f121c922202b303fd`。

```bash
python draw.py 鬱 --profile optimized --show
python benchmark_ki.py "$KLEE_FULL" profiles/dense.json --batch --char 鬱 --save runs/dense
python benchmark_ki.py "$BIMOJI_FONT" profiles/dense.json --batch --char 議 --save runs/dense
python fit_dense.py 鬱 "$KLEE_FULL" runs/utsu.json
python fit_dense.py 議 "$BIMOJI_FONT" runs/gi.json
```
