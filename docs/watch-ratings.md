# 全国対戦の月間TOP100を監視する

Windows の PowerShell で、対戦とは別のウィンドウを開く。対戦用の Playwright と Chromium を使用する。

```powershell
git pull origin work
python watch_ratings.py --test-notify
python watch_ratings.py
```

起動時に初回のランキングを記録する。以降は10分ごとに全国対戦 TOP100 を専用の一時ブラウザで表示し、同じ月の公開プロフィール識別子で照合する。対戦への参加、プロフィール変更、外部への通知送信は行わない。監視中はPCを起動したままにし、停止は Ctrl+C。複数同時に起動しない。

- 10分で50以上、または60分で100以上のレート上昇で、端末とWindowsの通知領域に表示する。Windowsの通知設定により表示されない場合もある。
- `python watch_ratings.py --short 30 --hourly 80` で上昇幅を変更できる。`--once` は1回だけ記録して終了する。
- 比較時刻の許容差は90秒。圏外や通信失敗などで比較元がない場合、月替わり時、初登場時には判定しない。60分の通知後は、直近1時間の通知時からさらに設定幅以上伸びるまで同じ60分の通知を抑える。
- `%LOCALAPPDATA%\BimojiDuel\ranking` に比較用の直近約1時間の履歴（history.json）と通知履歴（alerts.jsonl）を保存する。通知履歴は追記式。実名などの私的な情報は追加しない。
