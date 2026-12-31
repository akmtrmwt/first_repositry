# ルール6のWindows用経路を99.80点に近づける

開始時点は `9fd21c6`。全1,068字中13字はすでに99.80点以上で、残り1,055字が対象。[探索結果](windows-rule6-998.csv)の before は開始時、after は対戦用ファイルに反映した時点の予測点。未探索と改善できなかった文字はいずれも gain が0になる。

候補を作るときに、中心線の一致度を計算する条件を目標点に合わせて変える。区画の線量と向きが合っていても、中心線の一致度が99.80点を制限することがあるため。手本側の各点について、近くの描画点とその距離を覚えておく。描画を変更するときは、移動前の最近点が変更範囲に入った場合だけ範囲外の次の候補を探し、範囲内の新しい点と比較する。

単独の筆画の変更と、複数の変更を組み合わせる探索を順に試す。採用にはWindowsのお手本と従来のルール6採点器を使い、点数が上がった場合だけ対戦用経路を入れ替える。入力数500以下、80画以下、570 px/秒で推定9秒以内。実機での得点や所要時間は別途確認が必要。

## 追加探索

[前回の準備手順](windows-rule6-995.md)と同じフォント、お手本、「氏」の個別データを用意する。以下は現在の対戦用経路を起点にした例。作業を再開するときは同じ出力先を使い、別の初期値で探索を追加できる。

```bash
export OPENBLAS_NUM_THREADS=1
mkdir -p runs
g++ -O3 -std=c++17 -march=native -shared -fPIC layout_fit.cpp -o runs/liblayout.so
python layout_fit.py --prepare --root runs/next998 --custom runs/inv990/custom.json --library runs/liblayout.so --goal 99.80 --margin .01 --seed 319081 --steps 2800
python layout_fit.py --root runs/next998 --custom runs/inv990/custom.json --library runs/liblayout.so --goal 99.80 --margin .02 --seed 327721 --steps 6500 --paired
```

同じ基準のスナップショットから対戦用ファイルと一覧に反映する場合は次を実行する。新しい出力先では比較の基準も変わる。

```bash
python floor_checkpoint.py --root runs/next998 --goal 99.80 --local
python audit_timing.py --catalog profiles/site-windows.jsonl --routes-csv runs/next998/timing.tmp && mv runs/next998/timing.tmp docs/windows-timing.csv
```

## 曲がり角と筆画全体の移動

通常版で伸びにくい文字は、別の共有ライブラリで追加探索できる。筆画全体を平行移動したり、曲がり角を隣の2点を結ぶ線に近づけたり、前後の点を逆方向に動かしたりする。中心線を変えずにインクの重なりだけを増やす候補は、重なりの評価が0.92003に達したら打ち切る。いずれも候補生成だけの変更で、採用時の採点器は共通。

```bash
g++ -O3 -std=c++17 -march=native -DBIMOJI_VARY_STROKES -shared -fPIC layout_fit.cpp -o runs/varied.so
python layout_fit.py --root runs/next998 --custom runs/inv990/custom.json --library runs/varied.so --goal 99.80 --margin .015 --seed 527188 --steps 8300 --paired
```

`354044b` までに、通常版での4回の探索に加え、99.75点以上99.80点未満の172字にこの追加探索を試した。144字が改善し、49字が目標に達した。開始時からの合計では全1,068字中116字が99.80点以上、平均は99.688点だった。

## 中心線を先に調整する探索

区画ごとの線の分布と中心線の一致度が同じ点数付近で止まる場合は、`--center-first` を使う。最初の3回は候補の順位付けで中心線の不一致を94.8%、区画ごとの誤差を5.2%として、総合点の一時的な低下を許す。その後は通常の評価に戻し、最大12回、単独の変更と複数画の変更を交互に試す。各回で改善したかどうかは従来のルール6採点器で判定する。途中経路はメモリ上に置き、保存するのは元の経路を含めた最高得点の経路のみ。

上記の `runs/varied.so` を最新版で再ビルドしてから実行する。処理時間が長いため、特定の文字に絞る例を示す。

```bash
python layout_fit.py --root runs/next998 --custom runs/inv990/custom.json --library runs/varied.so --goal 99.80 --margin .024 --seed 740315 --steps 11200 --center-first --chars 報授教
```

## ずれが集中する区画の優先調整

`--worst-cell-first` は配置の減点が一部の区画に集中する文字向けの追加探索。最初の3回は、16区画の線量と向きの誤差の合計に、その時点で最大の区画の誤差を4倍して加える。位置を固定しないので、調整中に最大の区画が変わると新たな区画に重点が移る。その後は通常の評価に戻し、最大9回、全体の誤差を減らす。重み付けは候補の順位付けだけに使い、保存する経路はルール6で再採点する。

「貧」では、変更前に配置の減点0.494点のうち0.262点が1区画に集中していた。区画を優先する段階でいったん総合点が下がったが、通常の評価に戻してから99.50点を99.54点に改善できた。

```bash
python layout_fit.py --root runs/next998 --custom runs/inv990/custom.json --library runs/varied.so --goal 99.80 --margin .022 --seed 240998 --steps 7800 --worst-cell-first --chars 貧協
```

## 過去の経路からの再探索

現在の経路で調整が止まった文字には、別の初期経路を試せる。`--restart-from` には全1,068字を含む経路一覧を指定する。過去の経路からは座標だけを使い、現在の速度とお手本で再採点する。9秒、500入力、80画のいずれかを超える経路は使わない。最初の2回は中心線を優先し、その後は通常の評価で最大12回調整する。保存済みの得点を超えた経路だけを採用する。同じ条件でも初期経路のIDが変われば再探索する。

次の例では99.80点への探索を開始した時点の一覧を使う。現在の対戦用経路は `--prepare` で別途保存する。

```bash
git show 9fd21c6:profiles/site-windows.jsonl > runs/previous.jsonl
python layout_fit.py --prepare --root runs/next998 --custom runs/inv990/custom.json --library runs/varied.so --goal 99.80 --margin .018 --seed 420027 --steps 6900 --restart-from runs/previous.jsonl --chars 在貸協
```

## 長い線の途中を独立に調整する

`--dense` で、マウス移動時に補間される位置を探索用の制御点にする。従来は両端を動かすと途中の線もまとめて移動していた。途中の点を独立に動かすと、始点や終点の位置を保ったまま、線の一部の向きや曲がり方を変えられる。

変更しなかった筆画は元の座標列に戻し、保存候補を実際の入力間隔で再描画する。移動によって入力数が変わる場合もあるため、保存時には引き続き500入力、80画、9秒の上限を確認する。`--paired` と併用すると別々の筆画の変更を組み合わせられる。

```bash
python layout_fit.py --prepare --root runs/next998 --custom runs/inv990/custom.json --library runs/varied.so --goal 99.80 --margin .014 --seed 875192 --steps 10900 --dense --paired --chars 村美貸
```

## 中心線のずれから調整する筆画を選ぶ

`BIMOJI_FOCUS_ERRORS` を有効にすると、各探索の開始時に、お手本の中心線上の各点と、位置や向きが最も近い出力側の点を対応づける。正規化時に使った拡大率と原点から出力側の点を描画座標に戻し、近くの筆画から制御点を1つずつ選ぶ。位置や向きの誤差が大きく、制御点までの距離が短いほど、選ばれる確率が高くなる。

候補がある場合も4回に1回は従来の探索を残す。残りは上記の確率で制御点を選び、そのうち約3分の2ではお手本に向かう移動も試す。候補の採用は他の方式と同じルール6の再採点で決める。

```bash
g++ -O3 -std=c++17 -march=native -DBIMOJI_VARY_STROKES -DBIMOJI_FOCUS_ERRORS -shared -fPIC layout_fit.cpp -o runs/focus.so
python layout_fit.py --prepare --root runs/next998 --custom runs/inv990/custom.json --library runs/focus.so --goal 99.80 --margin .020 --seed 712895 --steps 7200 --center-first --chars 在授協
```

## 入力に余裕を作ってから再調整する

`--compact-first` は、短い筆画や制御点を一つずつ省いた描画を評価する。短い筆画を省く段階では開始時からの低下を簡易採点で0.025点以内、点を省く段階では同じく0.036点以内に抑える。点を省いても補間後の入力が減らない場合は見送る。整理後にルール6で再採点し、制限を超えた場合や0.07点を超えて低下した場合は元の座標から探索する。

最初の4回は、配置の減点が中心線の減点を0.065点より大きく上回るときは最もずれた区画を、それ以外では中心線を優先する。残りの最大14回で総合点を調整する。元の得点を超える経路だけを保存する。

「協」の試行では、499入力の99.56点から400入力の99.52点に整理した後、482入力で99.78点まで改善した。上の `runs/focus.so` を使う場合の実行例を示す。

```bash
python layout_fit.py --prepare --root runs/next998 --custom runs/inv990/custom.json --library runs/focus.so --goal 99.80 --margin .020 --seed 831217 --steps 7200 --compact-first --chars 協樹仮
```

## 間引きの許容幅を広げる

`--deep-compact` は元の経路から短い筆画を除くときに最大0.055点、入力点を減らすときに累計最大0.068点まで、探索中の推定点の低下を許容する。間引き後の経路を再採点し、元の経路から0.075点を超えて下がる場合は元の経路から探索する。最初の4回は中心線または誤差の大きい区画を優先し、残り最大17回で全体を調整する。元の得点を超える経路だけを保存する。

試験時の「朝」は499入力から一度418入力に減らし、8回の調整で99.61点から99.80点に到達した。「教」は間引き後も500入力のままで、追加の調整で99.60点から99.62点に伸びた。開始経路によって結果は変わる。

```bash
python layout_fit.py --prepare --root runs/next998 --custom runs/inv990/custom.json --library runs/focus.so --goal 99.80 --margin .020 --seed 856321 --steps 7100 --deep-compact --chars 教型朝
```

## 長い線を分けて調整する

`--split-first` は、長い線の一部分を動かしたときにほかの部分までずれる場合に使う。入力数が460を超えるか画数が70を超える場合は、先に間引きを試す。再採点での低下が0.10点以内ならその経路から分割を始める。

10入力以上の線を長い順に選び、中央から前後3入力までの位置で二つに分ける。分割位置は両方の線に残し、重複する入力とペンを上げる時間を含めて制限を確認する。1回の分割で予測点が0.021点、分割全体で0.06点を超えて下がる候補は除外する。最大3巡で追加は22画まで、全体で80画・500入力・推定9秒以内とする。

分割後の再採点で元の経路からの低下が0.19点以内なら、最初の2回は中心線を優先し、その後は全体の配置も含めて最大13回調整する。最終的に元の経路を上回ったものだけを保存する。試験では「旗」が99.66点から99.79点、「臓」が99.68点から99.79点になった。「教」「樹」は分割後の調整で元の点を超えなかった。

```bash
python layout_fit.py --prepare --root runs/parts-trial --custom runs/inv990/custom.json --library runs/focus.so --goal 99.80 --margin .020 --seed 577219 --steps 7100 --split-first --chars 旗臓
```

### 分割した線の端の重なりを調整する

`--split-overlap` は分割点の手前と奥の入力を結ぶ区間で、前の線の終点と次の線の始点を独立に動かす。区間に隙間を残す、同じ点を共有する、一部を重ねるという組み合わせを最大7通り試す。ペンの太さがあるため、座標上の隙間がそのまま描画の途切れになるとは限らない。

9入力以上の線を対象に最大4巡、追加は18画まで。分割候補を680回以上評価したら、新たな線の分割には進まない。予測点の低下は1回につき0.027点、全体で0.085点まで許容する。分割後の調整と最終採用条件は `--split-first` と同じで、追加のペン上げも含めて80画・500入力・推定9秒以内で再採点する。

大きさ・位置・傾きを調整した後の経路で試すと、「次」は99.78点から99.80点、「飲」は99.74点から99.77点、「印」は99.77点から99.78点になった。「今」「仏」では改善しなかった。以下は「飲」「印」の試験条件で、出発点は `c6c29ab` の経路。

```bash
python layout_fit.py --prepare --root runs/overlap-trial --custom runs/inv990/custom.json --library runs/focus.so --goal 99.80 --margin .015 --seed 976421 --steps 7950 --workers 1 --split-overlap --dense --chars 飲印
```

## 大きさと位置を変えて再探索する

`--scale-first` は、描画を128×128画素に正規化したときに残るずれを減らすため、文字全体の大きさと位置を少しずつ変えてから各筆画を動かす。460入力を超えるときは先に間引きを試す。間引きで入力数が減り、再採点での低下が0.13点未満なら、そこから探索を始める。

描画範囲の長辺を基準に、±2画素まで0.5画素刻みで倍率を変える。さらに縦方向の倍率を5通り、位置を7通り試す。倍率が両方向とも変わらない場合を除くと最大308通りになる。中心線のずれ、配置の誤差、総合点の減点をそれぞれ1、0.24、0.16の重みで足し、小さい順に横倍率の異なる候補を最大2つ選ぶ。各候補を再採点してから最大21回調整する。最初の2回は中心線を優先する。元の経路を上回ることを通常のルール6で確認したものだけを保存する。

試験では「黒」が99.65点から99.80点、「美」が99.62点から99.69点になった。「口」では元の点数を超えなかった。再実行時にはその時点の保存経路が出発点になる。

```bash
python layout_fit.py --prepare --root runs/next998 --custom runs/inv990/custom.json --library runs/focus.so --goal 99.80 --margin .020 --seed 367819 --steps 7200 --scale-first --chars 黒美然
```

通常の倍率変更で伸びない文字には `--wide-scale` を指定できる。長辺を基準に3〜7画素の縮小と3〜6画素の拡大を1画素刻みで試す。縦倍率は9通り、位置は7通りで最大567通りになる。候補の順位付けでは中心線のずれ、配置の誤差、総合点の減点の重みを1、0.14、0.08にして、横倍率の異なる最大3候補を調整する。採用条件と時間・入力制限は通常と同じ。「口」の試験では、4画素分の拡大から調整した経路で99.64点から99.70点に改善した。

```bash
python layout_fit.py --prepare --root runs/wide-trial --custom runs/inv990/custom.json --library runs/focus.so --goal 99.80 --margin .020 --seed 326913 --steps 7200 --wide-scale --chars 口今
```

## 大きさ・位置・傾きを同時に調整する

`--affine-first` は縦横の倍率、平行移動、縦横のせん断を組み合わせる。ハルトン列を使い、6つのパラメータの範囲から340通りを選ぶ。`--seed` で列の開始位置を変えられる。描画範囲の長辺に対して±1.2画素と±4.2画素の範囲を交互に調べる。

中心線のずれ、配置の誤差、総合点の減点をそれぞれ1、0.22、0.11の重みで足し、最も小さい候補を選ぶ。倍率の調整幅が最初の候補から1.1画素分を超えて離れていれば、もう1候補を選ぶ。各候補を最大21回調整し、通常のルール6の再採点で元の点数を超えた経路だけを採用する。

試験では `e8b3c11` の「飲」が99.72点から99.74点に改善した。「今」「仏」はどちらも99.73点のままだった。すでに改善後の経路を使っている場合は、その経路からの再探索になる。

```bash
python layout_fit.py --prepare --root runs/affine-trial --custom runs/inv990/custom.json --library runs/focus.so --goal 99.80 --margin .015 --seed 984173 --steps 7050 --affine-first --dense --chars 飲今仏
```

## オフラインでの再採点と一覧照合

`python audit_windows.py` は全1,068字の対戦用経路を読み、`docs/windows-scores.csv` の文字順、経路ID、予測点、推定時間を確認する。Windowsのお手本と「氏」の個別データを使い、ローカルのChromiumで再描画する。再計算した得点、速度、時間、画数、入力数が保存値と異なる場合や、実行中に対象経路が更新された場合は失敗する。実対戦やサイトへの接続は不要。

目標は既定で99.80点。未達の文字がある場合は集計を表示し、終了コード1を返す。`--chars` で指定した場合、再描画と目標判定はその文字だけに限定する。得点一覧は常に全件照合する。

```bash
python audit_windows.py --chars 氏教武磁貧協樹仮在授村貸械宙性 --goal 99.50
python audit_windows.py --goal 99.80
```

## 線の向きのずれを角度ごとに調整する

`--project` は、4×4の各区画でお手本と描画の方向ベクトルの差を計算し、選んだ軸に沿う成分を優先して減らす。軸は8方向から試行ごとに選ぶ。最初の10回のうち6回でこの方法を使い、残りの回では全体の配置と中心線の一致度を調整する。候補を作る際に、離れた位置なら同じ筆画の一部を独立して動かし、最大3か所の変更を一度に組み合わせる。外枠を保てる場合は、その辺に沿う移動も試す。

| モード | 初期経路 | 最大反復数 |
|---|---|---:|
| `direct` | 現在の経路から始める | 19 |
| `mixed` | 現在の経路から始め、方向に加えて線の量も調整する | 19 |
| `expanded` | マウスの入力点に展開し、筆画の中央付近で分ける | 21 |
| `nodes` | 元の制御点を使い、中央から両端へ分割位置を探す | 21 |

`mixed` は、各区画の線の量の差に、選んだ方向のずれを足す、引く、または量の差だけを使う、という3通りの評価を切り替える。線の量と向きが同時に変わる候補も残せる。評価を変えるのは候補を選ぶ6回だけで、採用時には毎回同じ採点器で確認する。

分割直後に得点が下がっても、下げ幅が0.19点以内なら調整を続ける。通常のルール6採点で元の得点を超えた経路だけを採用する。入力数・画数・所要時間の制限は共通。補間点の調整は隔回で行うため、`--dense` との併用は不要。

以下は探索例。入力の経路が変わると結果も変わる。共有ライブラリは更新後に再ビルドする。

```bash
export OPENBLAS_NUM_THREADS=1
mkdir -p runs
g++ -O3 -std=c++17 -march=native -DBIMOJI_VARY_STROKES -DBIMOJI_FOCUS_ERRORS -shared -fPIC layout_fit.cpp -o runs/projection.so
python layout_fit.py --prepare --root runs/project --library runs/projection.so --custom runs/inv990/custom.json --goal 99.80 --margin .017 --steps 8200 --seed 643274 --project nodes --chars 今
python layout_fit.py --root runs/project --library runs/projection.so --custom runs/inv990/custom.json --goal 99.80 --margin .017 --steps 8200 --seed 961681 --project expanded --chars 仏
python layout_fit.py --root runs/project --library runs/projection.so --custom runs/inv990/custom.json --goal 99.80 --margin .017 --steps 8200 --seed 953042 --project direct --chars 冷
python layout_fit.py --root runs/project --library runs/projection.so --custom runs/inv990/custom.json --goal 99.80 --margin .017 --steps 7300 --seed 773323 --project mixed --chars 寸
```

### 筆先の位置を細かく近似する `--fine-brush`

C++ で候補を探すときの筆先の座標を、通常の 1/32 画素刻みから 1/128 画素刻みに切り替える。
Chromium で事前に描いた直径 7.424 画素の円の濃度を使う。筆幅、入力間隔、速度、採点用のお手本は変えない。
筆先の表はワーカーごとに約 1.56 MiB を使う。従来のライブラリでこのオプションを使う場合は再ビルドする。

```bash
g++ -O3 -std=c++17 -march=native -DBIMOJI_VARY_STROKES -DBIMOJI_FOCUS_ERRORS -shared -fPIC layout_fit.cpp -o runs/fine.so
python layout_fit.py --prepare --root runs/fine --library runs/fine.so --custom runs/inv990/custom.json --workers 1 --goal 99.80 --margin .017 --steps 8600 --seed 312797 --project direct --fine-brush --chars 今
```

`f0da349` の「今教迷土寸口百自美仏辛羊在年心」で、同じ筆先座標を使って描いた画像を Chromium の描画と比較した。
各筆画の濃度を合成し、Chromium の実描画から得た外枠で 128×128 に正規化すると、
濃度 115 以上かどうかが一致しない画素は 15 字合計で 66 個から 34 個に減った。
外枠まで近似画像から求めると「土」の左端が 1 画素ずれるため、同じ条件で比較するには実描画の外枠を使う。
画素の一致数だけでは採用を決めず、各経路を通常のルール 6 で再採点して改善があった場合だけ反映する。

### 線の向きに合わせて調整する `--normal-brush`

各入力点の前後から線の方向を求め、周辺の入力点をまとめて垂直方向に動かす。
端点では線に沿って長さを調整する。6 回に 1 回は従来の移動候補も試す。
このモードは 1/128 画素の筆先を使うため、`--fine-brush` は併用しない。
同じ乱数シードで再開する場合も両モードの探索履歴は区別する。

```bash
g++ -O3 -std=c++17 -march=native -DBIMOJI_VARY_STROKES -DBIMOJI_FOCUS_ERRORS -shared -fPIC layout_fit.cpp -o runs/normal.so
python layout_fit.py --prepare --root runs/normal --library runs/normal.so --custom runs/inv990/custom.json --workers 1 --goal 99.80 --margin .017 --steps 7800 --seed 754421 --project mixed --normal-brush --chars 百
```

## 独立した点・短い払いの中心線を合わせる

`component_fit.py` は、用紙内の独立した部分ごとに、複数の筆画をまとめて再構築する。128×128の固定線幅画像でインクが縦・横・斜めにつながる範囲を求め、手本と描画の両方で面積の55%以上が重なる部分を対応付ける。複数の部分にまたがる筆画は対象外。手本の中心線が2〜32画素で、現状と異なる部分だけ試す。

候補探索中は文字全体の切り出し範囲と倍率を固定する。手本と描画の両方について、中心線上の不一致画素から相手の中心線までの距離を測り、違いが小さくなるように端点や途中の座標を動かす。最後に全筆画を合わせ、通常の自動サイズ調整を含むルール6で再採点する。全体の得点が改善し、入力数・画数・時間の制限にも収まった候補だけを作業フォルダに出力する。

```bash
python component_fit.py --chars 寸河迷 --goal 99.90 --root runs/isolated
```

配布フォント `runs/model.woff2`、Windowsのお手本 `runs/windows/refs.zip`、氏の補正用手本 `runs/inv990/custom.json` とオフライン描画用Chromiumを使う。入力の指定には `--catalog` を使う。実対戦も対戦用ファイルの書き換えも行わない。

`3034e4d` 時点の「寸」は左側の点の中心線が約1画素ずれていた。8本の経路をまとめて調整して手本の13画素と一致させた結果、文字全体で99.79→99.86点、260→256入力、39→37画、推定3.916→3.787秒になった。

## 縦横比を先に合わせて中心線を修正する

切り出し範囲の縦横比が異なると、128×128画素で中心線が一致していても、配置評価では座標に補正がかかる。「今」の元経路は178×173画素、お手本は180×176画素。元の比率のまま中心線を手本と同じにした場合、配置の評価は計算上99.7544点。高さを1画素増やした178×174画素なら99.9896点になる。これは配置のみの試算で、総合点の上限は99.95点。

`aspect_fit.py` は描画の長辺を維持し、お手本の縦横比から短辺を整数画素で逆算する。線幅と切り出し中心の半画素の変化を見込んで経路を拡縮し、指定の寸法で描けた候補を調べる。

1. 中心線が異なる画素を描画座標に戻し、付近の筆画を動かす。必要に応じて短い線を追加・削除する。画数上限に達したときは既存の短い線の移動も試す。
2. 中心線が一致しても得点が足りない場合、縦横の走査線がインクに入る回数を16区画で比較する。完全版は濃度を単精度に丸めてから倍精度で0.4と比較する。102/255は丸めると約0.400000006になるため、探索でも8ビット値102以上を数え、中心線を崩さず差を縮める。
3. さらに改善の余地があれば `layout_fit.py` の方向と分布の探索を使う。採否は通常のルール6再描画で決め、570px/秒、500入力、80画、9秒の制限を守り、元より高得点の経路だけを別フォルダに保存する。

`75df466` の経路から検証する例。配布フォント、Windows用のお手本、氏の補正データは上記と同じものを使う。

```bash
mkdir -p runs/aspect
git show 75df466:profiles/site-windows.jsonl > runs/aspect/old.jsonl
g++ -O3 -std=c++17 -march=native -DBIMOJI_VARY_STROKES -DBIMOJI_FOCUS_ERRORS -shared -fPIC layout_fit.cpp -o runs/aspect/normal.so
python aspect_fit.py --catalog runs/aspect/old.jsonl --chars 今生 --root runs/aspect --library runs/aspect/normal.so --goal 99.95
```

| 文字 | 変更前 | 変更後 | 入力 | 画数 | 推定秒数 |
|---|---:|---:|---:|---:|---:|
| 今 | 99.75 | 99.95 | 443 | 80 | 6.389 |
| 生 | 99.79 | 99.95 | 404 | 46 | 4.656 |

「今」は拡縮直後に116画素あった中心線の差が4画素、次いで0画素になった。「生」は中心線の差が0画素になった段階で98.15点だった。走査線との交差回数の差を13.82%から11.67%まで減らし、12%超過による減点を解消した。
