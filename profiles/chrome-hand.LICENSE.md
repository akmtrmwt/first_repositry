# Chrome 版の筆順データ

`chrome-hand.json` は [KanjiVG](https://kanjivg.tagaini.net/) の筆順・線形を利用しています。

KanjiVG © 2009–2011 Ulrich Apel. [Source revision 9b39713](https://github.com/KanjiVG/kanjivg/tree/9b39713b8901dbd8ac7fc69d27935168e3e44553). [Creative Commons Attribution-ShareAlike 3.0](https://creativecommons.org/licenses/by-sa/3.0/).

SVG の各筆画を筆順どおりに標本化し、サイト用の中心線に合わせて座標と端点を補正して折れ線に変換しました。「一二三十」は同じ筆順の直線データを使用しています。文字ごとに縦横比・曲線・長さを調整し、ローカル採点値を付加しています。加工後の `chrome-hand.json` も [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) で配布します。

`chrome-targets.json` は同じ筆順データの各画の長さ・曲がり方・端点を調整し、目標点ごとに座標と採点値を記録した派生データです。同じ CC BY-SA 3.0 で配布します。
