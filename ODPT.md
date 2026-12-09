# 西武バスの発車予測（試作）

既存の時刻表・公式リンクはそのまま。公式 GTFS-Realtime に対象停留所の新しい
発車予測があるときだけ、時刻表との差を別枠で表示する。バスの位置や「データなし」
から遅れ／定刻を推定しない。

1. [ODPT 開発者サイト](https://developer.odpt.org/)で無料登録し、利用条件を確認。
   API キーはサーバーの秘密環境変数 `ODPT_CONSUMER_KEY` に保存する。
   ブラウザー、コミット、GitHub Pages のファイルには含めない。
2. Vercel 等の Python 関数環境で `api/realtime.py` を動かし、運行時間に
   泉30・泉30-2、片山二丁目発と大泉学園駅北口発の更新を照合する。
   GTFS の路線略称・停留所名・予測の実データは未照合。予測がない環境でも
   発車予測なしとして既存表示に戻る。
3. データ利用条件と出典表示を確認後、`index.html` の `LIVE_ENDPOINT` に
   関数の HTTPS URL を設定。公開 URL で方向切替・ダイヤ手動選択・欠測を確認する。

実データや API キーの配布は行わない。未設定のままなら、公開サイトは従来通り。
開発テスト: `python -m pip install -r requirements.txt`、
`python -m unittest discover -s tests -v`。
