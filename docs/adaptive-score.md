# 勝敗に合わせて目標点を変える連戦

既定は Tor Browser です。Google Chrome で実行するときは各対戦コマンドに `--browser chrome` を追加します。[接続確認](duel.md)を済ませてから、まず練習対戦で1字75点の描画を試せます。

```powershell
python duel.py --check
python duel.py --practice-once --show --adaptive
```

月間レート戦を最大5試合行う場合は次のコマンドを使います。参加時にTOP100の入賞歴が無期限公開・取消不可となります。

```powershell
python duel.py --series --adaptive --matches 5
```

初期目標は `--adaptive` の直後に1字あたりの点数を指定します。例えば Chrome で1字82.5点から連戦する場合は次のコマンドを使います。

```powershell
python duel.py --browser chrome --series --adaptive 82.5
```

- Tor と Chrome の両方で、連戦と練習対戦に0〜99.95点を指定できます。`--adaptive` だけなら75点から始めます。1試合中の目標は固定です。
- 3試合目の終了から毎回、直近3試合で2敗以上なら次の目標を5点上げ、3勝なら2点下げます。引き分けは1試合として数え、中止や判定不明の結果は除外します。
- 例えば負・勝・負・負なら、4試合目は80点、5試合目は85点です。調整後も直近の結果を引き継ぎます。
- 目標の範囲は0〜99.95点です。各文字で実現できる得点は異なり、候補が少ない点数帯では目標から離れることがあります。
- 各試合の `result.json` に目標、直近の結果、次の目標を保存します。文字ごとに経路ID、予測点、字形（`hand_style`）、マウスを押す回数（`strokes`）、指定速度（`speed`）を記録します。
- `--matches` を省略すると連戦を続けます。Ctrl+C で次の申込を止めます。`--adaptive` を外せば通常の高得点経路を使います。

## Windows の Google Chrome で使う場合

```powershell
python duel.py --browser chrome --practice-once --show --adaptive
python duel.py --browser chrome --series --adaptive
```

Chrome 版では [KanjiVG](https://kanjivg.tagaini.net/) の筆順と各画の向きを使い、Windows のお手本に合わせて線の長さと曲がり方を調整します。「木」は横画、縦画、左払い、右払いの順です。1画につきマウスを1回押します。目標に届かなくても通常の高得点用経路は使いません。筆順や字形には字体・流派による違いがあります。[データの出典とライセンス](../profiles/chrome-hand.LICENSE.md) を参照してください。

### 85〜95点の手書き候補

`profiles/chrome-targets.json` に収録した文字には85・87・89・91・93・95点の各目標に合わせた手書き経路があります。例として `python duel.py --browser chrome --series --adaptive 90` では90点から始まり、各文字の候補の再採点値が目標に最も近い経路を使います。`hand_target` は選ばれた候補の目標、`predicted` はその経路の得点です。候補があっても目標との差が2点を超える場合があり、その場合は描画前に通知します。未収録の文字は従来の手書き候補を使います。

配信版 `index-shape-cc7a487dccbe0278.js` のルール6をオフラインで実行し、Windowsのお手本を使用しました。「氏」には配信版の専用お手本を使います。旧経路 `d37662eed140653113f5` は旧予測84.92点、配信版の再採点71.94点でした。「示」の旧経路 `a63193f59393f197a3e5` は予測83.55点で、旧表にそれ以上の候補がありませんでした。

| 文字 | 85 | 87 | 89 | 91 | 93 | 95 |
|---|---:|---:|---:|---:|---:|---:|
| 示（5画） | 84.93 | 86.90 | 88.93 | 91.05 | 93.02 | 94.49 |
| 氏（4画） | 85.01 | 87.00 | 88.99 | 91.00 | 92.99 | 94.30 |

### 従来の手書き候補だけを使った測定

従来の配布表の全1,068字で、60〜80点の整数目標はすべて予測との差が2点以内です。Windows 用のお手本と Linux Chromium でルール6を再現した値です。73・75・80点は全字を再描画して照合しました。Windows Chrome の実戦での精度は未確認です。

| 1字の目標 | 差が2点以内の文字数 | 平均絶対差 | 最大絶対差 |
|---:|---:|---:|---:|
| 73 | 1,068 | 0.59 | 1.94 |
| 75 | 1,068 | 0.58 | 1.93 |
| 80 | 1,068 | 0.62 | 1.92 |
| 85 | 1,054 | 0.75 | 6.92 |
| 90 | 746 | 1.93 | 11.92 |
| 95 | 145 | 5.34 | 16.92 |

試合後の「実得点−目標」は試合開始時の目標を基準にします。差がちょうど±2点なら範囲内です。時間切れの0点も含めます。実得点を読み取れなかった文字は除外します。従来の「実得点−予測」は確定ボタンを押した文字だけを別に集計します。予測が目標から2点を超えて離れる場合は、描画前に通知して最も近い候補を選びます。

保存済みの手書き対戦をまとめて確認するには `python audit_duel.py --target` を使います。以前の版や Tor の記録も含まれます。個別の試合は末尾に `result.json` のパスを指定します。

対戦せずに Chrome 版の筆順を確認できます。

```powershell
python handwriting_sheet.py --browser chrome --steps --chars 木 --targets 75 --output steps.svg
```

## 手でまねできる書き方

![一・二・十・木・今・教を目標75点、80点、90点で書いた例](handwriting.svg)

お手本の中心線から抽出した線を、それぞれ一度ずつなぞります。例えば「一」は左から右へ一度だけ引き、両端の高さをそろえたまま中央を少し丸めます。「二」では上下の線の長さや間隔も変えます。文字全体の中心は用紙の中央に固定し、回転させません。Tor 版では複雑な字は交差点で線を分ける場合があり、マウスを押す回数や順序は教科書の画数や筆順とは異なります。

ルール6の採点線は用紙幅の2.9%で一定です。線を重ねて太さを調整する処理はありません。マウス操作では筆圧を指定できないので、見た目の太さがなるべくそろうよう、1字の中では一定の速度を指定します。344pxの用紙で毎秒320pxを基本とし、長い経路では毎秒570pxまで上げます。ブラウザ上の表示には実際の速度やイベント間隔による差が出ます。

得点表から目標に最も近い字形を選びます。`hand_style` は0が元の中心線、正が横長、負が縦長で、絶対値が大きいほど長さや丸みも変わります。目標が高くても手書きの範囲を保つので、目標に届かないことがあります。予測はWindows用のお手本を使ったローカル採点値です。実得点にはブラウザや入力タイミングによる差があります。

## 対戦せずに見本を作る

```powershell
python handwriting_sheet.py --chars 一木今生教 --targets 75 80 90 --output handwriting.svg
```

見本には実際のマウス入力用の座標を使い、採点時の線幅で表示します。

1本ずつ練習するときは `--steps` で文字と目標点を1つずつ指定します。丸が書き始め、緑が今回引く線、灰色がすでに書いた線です。

```powershell
python handwriting_sheet.py --steps --chars 木 --targets 75 --output steps.svg
```

![木を4回に分けて書く手順](handwriting-steps.svg)

## 開発用の得点表

試合前に Chrome 版は `profiles/chrome-hand.json`、Tor 版は `profiles/shape-scores.json` を読み込みます。候補は `[hand_style, 予測点]` または `[hand_style, 予測点, hand_form]` です。`hand_form` は0が無加工、1〜63が筆画の丸み7段階と長さ9段階の組み合わせ、64以上は各筆画の長さを個別に調整する番号です。`--catalog` を併用する場合も同じ形式の手書き用ファイルを指定してください。通常の高得点経路の更新には依存しません。

再生成には `runs/model.woff2`、`runs/windows/refs.zip`、`runs/inv990/custom.json` とオフライン描画用Chromiumが必要です。Tor 版は `python calibrate_shape.py --jobs 3` で文字別の経路と点数を生成します。書き方や採点器を変更した場合は `runs/hand-cache-v2` を退避してから再生成してください。


Chrome 版を再生成するときだけ、追加で `svgpathtools` と [KanjiVG の ZIP](https://codeload.github.com/KanjiVG/kanjivg/zip/9b39713b8901dbd8ac7fc69d27935168e3e44553) を用意します。通常の対戦に追加のインストールは不要です。再採点はオフラインで、目標ごとに選択された経路を Chromium に描画します。

```powershell
python -m pip install svgpathtools==1.8.0
python calibrate_chrome.py --archive kanjivg.zip --jobs 3
python calibrate_chrome.py --verify 73 75 80 --jobs 3
```
