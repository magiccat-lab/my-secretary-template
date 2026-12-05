# docs/INDEX.md — ドキュメント索引

起動時はこのファイルだけ読まれます。具体的なセットアップ・運用タスクが
来たら、下の表から該当ファイルを Read して参照してください。各ファイルは
スタンドアロンで完結しつつ、必要なときだけ相互リンクしています。

> 人間向けの**初回セットアップ手順**はリポジトリ直下の `SETUP.md` にあります。
> 「clone 直後〜 Discord で会話できるまで」はそちらが正。本 `docs/` 以下は
> **動き始めた後**の運用・再構築用のリファレンス。

## ルーティング表

| ユーザーが言いそうなこと | 読むファイル | 1行概要 |
|---|---|---|
| 「再構築したい」「別 VPS に移したい」「シークレット再発行」 | `docs/bootstrap.md` | 起動後の作り直し・移行・ローテーション |
| 「キャラ作って」「秘書の口調決めたい」「IDENTITY埋め直して」「自分のこと教える」 | `docs/bootstrap.md` §1 | `AGENT/IDENTITY.md` / `USER.md` の再構築と口調育成 |
| 「Discord bot作りたい」「チャンネルID教えた」「返信こない」「bot token取った」 | `docs/discord.md` | bot作成・token保管・チャンネルID・Discord返信の原則 |
| 「Googleカレンダー繋ぎたい」「Gmail監視」「Sheetsで見たい」「OAuth通らない」「invalid_grant」 | `docs/google.md` | Calendar/Gmail/Sheets共通の OAuth・再認証・ヘッドレスVPS手順 |
| 「〇〇を読んで勉強しておいて」「論文集めて」「読んで置いといて」「Kindleの本を覚えて」 | `docs/reading.md` | 論文 ・ 資料を探して読み、要点を貯めて索引に足す (本は送ってもらった分だけ) |
| 「cron追加して」「毎朝〇時にX」「定期実行」「時刻ずれてる」 | `docs/cron.md` | crontab構文・JST・フルパス/HOME等の落とし穴・推奨ジョブ一覧 |
| 「webhookで〇〇させたい」「systemdで常駐」「エンドポイント増やして」 | `docs/webhook.md` | webhook_server.pyのエンドポイント仕様・認証・systemdユニット |
| 「bot落ちた」「死活監視」「再起動」「ログ見たい」「何か壊れた」 | `docs/ops.md` | health_check/daily_handoff/定期再起動/トラブルシューティング |
| 「タスクどう保存してる」「スマホからタスク見たい」「スプシと同期」 | `docs/tasks.md` | pending_tasks.json の構造と Google Sheets 双方向同期 |
| 「ログインが切れた」「/login しろと言われた」「1 年トークン」「認証切れの通知が来た」 | `docs/claude_auth_token.md` | Claude Code の認証 (30 日の /login と 1 年トークン)、切れた時の直し方 |
| 「返信したのに差し戻された」「📨 ▶ ✅ のリアクション」「作業中バブル」 | `docs/discord_progress.md` | reply を送らずに終えると差し戻す hook と、進行表示の仕組み・止め方 |
| 「スレッドで答えて」「スレッドが立たない」「✅ で閉じない」 | `docs/discord_threads.md` | 依頼ごとにスレッドを立てて返事をその中に出す仕組み・止め方・要る権限 |
| 「テンプレの新しい版を取り込みたい」「本家が更新された」 | `docs/bootstrap.md` §7 | 自分の private リポジトリに公開テンプレの更新を merge する手順 |
| 「Notion と繋ぎたい」「タスク Notion で見たい」「Wishlist 追加して」「Notion 同期失敗」 | `docs/notion.md` | Notion DB との同期・Wishlist 追加・トラブルシュート |

## 既存ジョブ・これから追加するジョブ

cronで動いている定期ジョブ一覧・追加の流れは `AGENT/JOBS.md` を参照。
