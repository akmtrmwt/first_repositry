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
