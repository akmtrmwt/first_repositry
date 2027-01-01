# 美文字のマウス描画実験

対戦は [Tor Browser と Google Chrome](docs/duel.md) を選べます。既定は Tor です。Chrome では `python duel.py --browser chrome --check` で接続確認、`python duel.py --browser chrome --series` で連戦します。Chrome は Tor を経由せず、対戦専用のプロフィールを保存します。 `python duel.py --series` で初戦から確認入力なしで自動連戦します。10試合で終了するには `--matches 10` を追加します。戦績の確認は `python duel.py --stats` です。

[配布フォント全1,068字の対戦前練習](docs/site.md) に対応しました。1文字の描画は `python draw.py 学 --profile site --show`、フォント準備後の連続ローカル採点は `python site_practice.py "$BIMOJI_FONT" 学校議` で実行できます。

[得点計算の流れ — 入力から最終得点までの図解と「木」の計算例](docs/score-flow.md)

[ローカル採点器の使い方と検証結果](docs/replay.md) — 「木」の同一入力9件で実サイトとの最大得点差は0.00点でした。

[研究報告 — 採点の仕組み、描画経路、全28試行の記録と今後の改善点](docs/research.md)

[「一・十・三・日・大」の描画結果](docs/other-glyphs.md) も比較しました。
[「田・林・時」の得点と描画時間](docs/complex-glyphs.md) では5画から10画までを試しました。
[「田」の中心線と線幅の調整](docs/ta.md) で97.69点を記録した経路は `python draw.py 田 --profile ta --show` で描けます。
[「鬱」29画と「議」20画の実験](docs/dense.md) では「鬱」のみ同書体の完全版で参考測定しました。
「木」のローカル採点向けには `python draw.py 木 --profile optimized --show` を使います。
[探索方法とブラウザ実測](docs/optimization.md) に新旧経路の比較をまとめました。
従来の `fitted` はサイトのオフライン採点で96.19点と95.80点を記録した設定です。

Python 3.12 と Playwright を使用します。従来の個別設定では「一」「十」「三」「日」「大」「木」「田」「林」「時」「鬱」「議」を一画ずつ描きます。
以下は従来の個別描画やオフライン採点用です。これらは Chromium を使用します。対戦のみの場合は [対戦ブラウザの準備](docs/duel.md) を参照してください。

```sh
python -m pip install -r requirements.txt
python -m playwright install chromium
python -m unittest -v
python draw.py 木 --scale 0.97 --speed 140 --spacing 4 --sweep 4
```

## 描画条件

標準ではローカル練習用紙に書き、runs/ に PNG と drawings.csv を保存します。
画面を表示するには --show を指定します。

- --scale は中心基準の倍率。--dx と --dy は用紙の幅・高さに対する百分率で右と下が正です。
- --speed は目標速度（CSS px/秒）。0 ではブラウザに任せます。
- --spacing は補間間隔の上限（CSS px）。細かくするとブラウザの描画周期の影響で目標速度を下回ることがあります。
- --sweep は「木」の右払いの終点を下げる量（倍率適用前の用紙高さに対する百分率）。始点は固定します。

## 個人戦のオフライン比較

```sh
python experiment.py
```

[日替わり美文字](https://mana11.app/bimoji/) の読み込みには通信が必要です。
一時ブラウザで用紙を読み込んだ後、通信を切ったまま6条件を試します。
「木」以外の日や結果を取得できない場合は停止します。オンライン採点への切り替えはありません。
各試行の入力画像、結果画像、trials.csv を runs/ の実行時刻別フォルダに保存します。
seconds はペン移動を含む描画の実測秒数です。

| CSV | 画面上の意味 |
|---|---|
| score | 点数 |
| size / offset | お手本に対する大きさ / 中心のずれ（%） |
| recall | お手本再現。お手本側から見た重なり（%） |
| precision | はみ出し少。書いた側から見た重なり（%） |
| ink | インク量比。位置・大きさをそろえた後のインク量をお手本と比較（%） |

重なりは近傍も考慮した評価です。ほかにも厳しい重なり判定や位置と大きさの評価があり、
表示3指標の単純平均では得点を再現できません。

## オンラインでの手動確認

自動入力が認められた場面でのみ、画面のある環境で
`python draw.py 木 --practice` を実行します。個人戦の空の入力欄を確認し、
端末で Enter を押し、位置と寸法から canvas 番号を選びます。空欄で中止できます。
得点の転記は任意です。**サイトで採点すると全国ランキングに自動参加し、
匿名でも TOP100 入賞歴が無期限公開され、取り消せません。**

## 「木」の比較結果

[全9試行の記録](docs/ki.csv) は各条件1回のオフライン実測です。
基準84.50点から、右払いの終点を4%下げると87.67点、さらに倍率を97%にすると89.64点でした。
この形で補間間隔を2pxにすると90.31点、間隔4pxのまま目標速度を70px/秒にすると90.38点でした。
後者2条件は描画時間も近く、速度と補間間隔の効果は切り分けられていません。
同じ設定でも端末の負荷やタイミングで得点は変動します。

```sh
# 3通りの組み合わせをオフライン採点
python experiment.py --combined
# 初期9試行で最高点を得た設定をローカル練習用紙で確認
python draw.py 木 --scale 0.97 --sweep 4 --speed 70 --spacing 4 --show
```

## 採点ロジックの調査

[お手本のフォント、面と骨格の評価、初見での検証方針](docs/scoring.md) を参照してください。
`python verify_reference.py` は個人戦の見本とフォント描画を比較し、採点は行いません。

[木の追加実験](docs/ki-profiles.csv) は固定座標による過去の測定です。
`python draw.py 木 --profile balanced --speed 160 --spacing 4` でローカル描画できます。
`python compare.py reference.png sample.png` は白地または透明背景に黒で描いた「木」の
画像2枚から23断面の中心差を出力します。各画像は長辺70%に正規化し、正値は縦画では右、それ以外では下へのずれを用紙幅の百分率で示します。

## 「木」の事前計算済み経路

```sh
python draw.py 木 --profile fitted --speed 225 --spacing 7 --show
```

お手本の形から計算した経路を読み込み、ローカル用紙に描きます。フォントや最適化処理は実行時に不要です。
線幅を調整するため、横画、縦画、右払いにはマウスを押したまま折り返す部分があります。
`python experiment.py --fitted` は「木」の日に限り、ページ読み込み後にオフラインで3試行します。

| 目標速度 (CSS px/s) | 補間間隔 (px) | 得点 | 描画秒数 |
|---:|---:|---:|---:|
| 225 | 7 | 96.19 | 6.33 |
| 290 | 8 | 94.95 | 5.31 |
| 225 | 7 | 95.80 | 8.27 |

上記は個人戦画面のオフライン実測。起動・読み込み時間は含みません。描画のタイミングにより結果は変わります。

### 再計算

`python fit_ki.py /path/to/model.woff2` はローカルの Klee One SemiBold から「木」の
採点用サイズの濃淡配列を作り、4画の制御点を JSON で標準出力します。サイトへの通信や採点は行いません。
試験にはサイト配布版 model-B2ELnnlW.woff2 を使用しました。フォントは同梱していません。
線幅を用紙の3.8%と仮定し、ぼかした誤差と輪郭の誤差を小さくするように、
初期経路の各座標を用紙幅の±0.75%以内で調整します。得点そのものを予測するモデルではありません。
初期経路は「木」専用であり、他の文字に対する自動経路生成は含みません。

## 対戦時の描画経路

全国対戦の目標速度は用紙幅344px換算で570px/秒です。補間間隔は7pxのままです。速度は経路IDに含まれるため、`audit_duel.py --current` は以前の285px/秒の試合を除外します。

Windows の `duel.py` は [Windows向け経路](profiles/site-windows.jsonl) を自動選択します。
通常は `git pull origin work` で更新するだけです。起動時に読み込んだファイル名を表示します。
[Windowsでの予測得点一覧](docs/windows-scores.csv) の before と after は[対戦ルール6](docs/windows-rules6.md) で採点した再最適化前後の値です。
[対戦の80画制限と0点の調査](docs/windows-strokes80.md)に実行時間の確認方法をまとめました。
ほかのOSでは従来の `profiles/site.jsonl` を使います。`audit_duel.py --current` も同じ基準です。

[中心線の逆算と検証結果](docs/windows-9995.md) ではWindows基準のローカル予測で13字が99.95点に達しました。[全国対戦ルール5](docs/windows-rules5.md) で[複数の線を同時調整](docs/windows-joint.md)した後、[区画別探索と99点未満の再調整](docs/windows-dual.md)を実施しました。Windows用の全1,068字で平均99.941点、最低99.90点、99.50点以上は1,068字です。[99.80点への追加探索](docs/windows-rule6-998.md)と[ルール6で全字99.50点に到達した結果と探索方法](docs/windows-rule6-995.md)を掲載しています。[99.50点を目指す一巡の記録](docs/windows-pass995.md)と[達成・未達の比較](docs/windows-gap995.md)も参照できます。[99.45〜99.49点の集中探索](docs/windows-focus997.csv)も掲載しています。[99.30点未満の改善記録](docs/windows-min993.csv)を掲載しています。[逆算方式の101字の結果](docs/windows-inverse101.md)も参照してください。[99.30〜99.69点の逆算結果](docs/windows-inverse990.csv)も掲載しています。[99.50点未満の中心線調整](docs/windows-floor995.md)も掲載しています。[99.70点への調整](docs/windows-floor997.md)も掲載しています。目標点は `--goal` で変更できます。通常の対戦では計算済みの経路を読み込むため、再探索は不要です。

## Windowsのお手本で全字を再採点・最適化（任意）

98点を目標にする場合は `python windows_routes.py --target98 --out runs/windows98` でWindows向けの保存経路から再探索します。再開時も `--target98` と同じ出力先を指定して `--resume` を追加します。

対戦に使うWindowsのPowerShellで、リポジトリ直下から実行します。

```powershell
python windows_routes.py
```

配布フォントを初回に取得し、採点用の Chromium を起動します。
お手本を保存し、全1,068字の既存経路を再採点してから、97点未満の文字を低い順に探索します。
「浅」はWindows向けの保存候補も再採点します。候補の順位付けと最終判定に同じお手本を使用し、
完全版の予測が改善した経路だけを採用します。オンライン対戦や実サイトへの採点送信は行いません。

- `runs/windows/refs.zip` はお手本、フォントのハッシュ、Chromiumの版です。既存のZIPは再利用します。
- `before.jsonl` は全字再採点直後、`site.jsonl` は改善ごとに更新する全字カタログ、`progress.jsonl` は探索履歴です。いずれも同じフォルダ内です。
- 再採点で止めるには初回に `--score-only`、最適化の続行は `python windows_routes.py --resume`。再採点中に中断した場合は全字を再採点します。ブラウザ更新後は `--out runs/windows2` など新しいフォルダを指定してください。
- お手本だけを作るには `python windows_routes.py --export-only`。別環境では `python windows_routes.py --refs runs/windows/refs.zip` で取り込めます。入力線の描画は実行環境のChromiumを使います。
- 過去の「浅」診断ZIPだけで検証する場合は `python windows_routes.py --asai-only --refs runs/asai-日時.zip` で実ファイル名を指定します。

対戦時は `python duel.py --practice-once --show --catalog runs/windows/site.jsonl` のように指定します。
`--catalog` 指定時はOSによる自動選択より指定ファイルを優先します。


### 月間TOP100のレート監視

別の端末で `python watch_ratings.py` を起動すると、10分ごとに全国対戦の公開ランキングを確認します。[通知の設定と照合の制約](docs/watch-ratings.md) を参照してください。
