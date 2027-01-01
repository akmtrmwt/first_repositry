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

## 中心線が一致した後の調整

`--scale-strokes` は中心線の不一致がゼロになっても目標未達の場合、縦横の走査線とインクが交わる回数をお手本に近づけ、続いてインクの重なりを改善する。後者では中心線、切り出し位置、幅と高さを固定し、制御点とその近傍だけを動かす。重なりの調整後に交差回数が変わることがあるので、最後にもう一度交差回数を調整する。

各段階で全項目を再採点し、最も得点が高かった経路を残す。例えば「証」の試行では、中心線が一致した時点で98.91点だった。交差回数の差を減らすと99.71点になり、重なりの改善を加えて99.95点に達した。探索回数は各処理とも `--polish` で設定でき、0を指定すると追加調整を省略する。

## 中心線のずれが数画素残った場合

`--local-outline` は現在の描画サイズを固定する。まず中心線を合わせ、その後は最大2回、ずれが残った各画素の半径7画素以内で、お手本との輪郭の違いと濃度差を減らす。中心線の不一致数が同じ候補を輪郭で比較する。最終的には通常のルール6で各候補を再採点し、得点が上がった経路だけを採用する。輪郭の比較は探索用で、対戦の得点計算には加えない。

「返」「好」の試験には次の旧経路を使った。上の手順でビルドしたライブラリを使う。

```bash
mkdir -p runs/repro-outline
git show 0efa04d:profiles/site-windows.jsonl > runs/repro-outline/base.jsonl
BIMOJI_FONT=runs/model.woff2 python aspect_fit.py --local-outline --goal 99.95 --rounds 1750 --polish 1800 --seed 299289 --chars 返好 --catalog runs/repro-outline/base.jsonl --root runs/repro-outline --library runs/repro-strokes/layout.so
```

## 中心線の不一致を別の開始条件から探す

`--restart-skeleton` は、中心線の不一致画素を描画座標に戻し、近くの制御点を変更する。12回の探索のうち、3回に1回はそれまでで最も中心線が近い候補から再開する。残りは元の経路に戻って乱数の初期値を変える。描画サイズが変わった候補は除外し、中心線がすべて揃ったときは必要に応じてインクの重なりと交差を調整する。

探索中は中心線が近くても得点が低い経路を一時的に使う。採用するのは通常の採点器で元の得点を上回り、入力数と時間の制約を満たした経路だけ。採点器と描画速度は変わらない。

「活」「矢」「訳」の試験を再現するには、上で説明したWindowsのお手本とフォントを用意し、更新後のライブラリをビルドする。

```bash
mkdir -p runs/repro-starts
git show 0efa04d:profiles/site-windows.jsonl > runs/repro-starts/base.jsonl
g++ -O3 -std=c++17 -march=native -shared -fPIC layout_fit.cpp -o runs/repro-starts/layout.so
python aspect_fit.py --restart-skeleton --goal 99.95 --seed 803311 --rounds 6200 --polish 1300 --catalog runs/repro-starts/base.jsonl --chars 活矢訳 --root runs/repro-starts --library runs/repro-starts/layout.so
```

この旧経路からは3字とも99.95点になった。現在の経路を使う場合は `--catalog` を省略し、旧経路と異なる出力先を `--root` に指定する。

### 中心線の差分更新

`--restart-skeleton` で候補を採用したとき、細線化の各段階で変更が伝わる範囲だけを再計算する。黒画素数を段階ごとに記録し、収束までの回数が増減した場合も全画面の再計算と同じところで止める。次のテストでは1,200回の変更について、各段階の画像と黒画素数を全画面の再計算と比較する。

```bash
mkdir -p runs/repro-starts
g++ -std=c++17 -O2 test_skeleton_update.cpp -o runs/repro-starts/test-skeleton
runs/repro-starts/test-skeleton
```

「走琴氏利央魚府羽己辞議部」の12字で、各6,200回の候補探索（乱数シードは987718に文字コードを加えた値）の出力は更新前と一致した。この環境での候補生成の合計CPU時間は9.12秒から4.09秒に短縮した。採点や経路の再生を含む全体の所要時間は別途計測が必要。

### 中心線が一致しても線が分断される場合

`repairCrossings` は、中心線の誤差が0画素になった後にインクの連結成分も確認する。採点器に合わせ、濃度115以上の画素を半径2でつなぎ、32画素以上の成分を数える。お手本より成分が多い場合は、距離3以内にある異なる成分の境界に短い筆画を追加して再描画する。成分数が減り、中心線と描画範囲が変わらず、入力数・筆画数・時間の制約を守れる候補を使う。最終採用には通常の全項目の再採点で得点の改善が必要。

「朝」「群」の試行ではお手本が1成分、中心線の一致した探索途中の候補が2成分で、分断の減点は各3.5点。補修とインク量の調整後に再描画して、どちらも99.95点になった。分断判定や制約の単体テストは `node test_reconnect.js` で実行できる。

補修用の1画を足すと時間・入力数・筆画数のいずれかが上限を超える場合、まず6入力以内の短い筆画から最大3本を省いてみる。1本ずつ再描画し、中心線、描画範囲、連結成分数が変わらないことを条件とする。補修できなければ元の経路を残す。「保」の探索途中の候補は80画で、補修後は78画・390入力で99.95点に到達した。

### 線の端が1画素足りない場合

中心線がほぼ一致した候補から再探索するとき、`-DBIMOJI_PRIORITY_TIPS` でお手本の端点を優先できる。開始時に不足している画素のうち、お手本の中心線上で周囲8画素に隣接点が1個だけあるものを端点とする。探索中はこれらの不一致を13、それ以外を1と数える。周囲にいくつかの不一致が生じても、まず端点を合わせた経路を残せるようにするための重みである。採点器は変更せず、最終的な採用は全項目の再採点で決める。

上記のライブラリと別の名前でビルドし、対象の経路を含むカタログを指定する。次は現在の対戦用経路から試す例。すでに目標を満たす文字は探索を省く。

```bash
mkdir -p runs/tip-search
g++ -O3 -std=c++17 -march=native -DBIMOJI_PRIORITY_TIPS -DBIMOJI_VARY_STROKES -shared -fPIC layout_fit.cpp -o runs/tip-search/tips.so
python aspect_fit.py --restart-skeleton --goal 99.95 --rounds 14300 --seed 674929 --chars 会労 --root runs/tip-search --library runs/tip-search/tips.so
```

「勤」「状」では、保存した探索途中の候補から端点を優先して再計算し、99.95点の対戦用経路と経路IDの一致を確認した。通常の探索では `-DBIMOJI_PRIORITY_TIPS` を省く。
