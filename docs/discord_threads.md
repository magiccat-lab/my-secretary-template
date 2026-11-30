# 依頼ごとのスレッド

決めた ch で話しかけると、秘書がそのメッセージからスレッドを立て、返事をスレッドの中に出す。終わった依頼は ✅ を押すと閉じて、ch の一覧から消える。

## 見え方

1. ch で話しかけると、そのメッセージからスレッドが立つ。題はメッセージの 1 行目 (40 字まで)
2. 📨 → ▶ → ✅ の進み具合は今までどおり元のメッセージに付く。「作業中」の吹き出しはスレッドの中に出る
3. 返事はスレッドの中に出る。続きもスレッドの中で頼める
4. 返事が終わると元のメッセージに ✅ が付く。その ✅ を自分で押すと、30 秒ほどでスレッドが閉じる
5. 閉じたスレッドにまた書くと開き直り、続きとして答える
6. 押さずに放っておいても、Discord が 24 時間で自動で閉じる

## 入れ方

`.env` の 1 行で決める。テンプレの既定は `*` (許可している全部の ch でスレッドにする)。

```
DISCORD_AUTO_THREAD_CHANNEL_IDS=*                 # 許可している全部の ch
DISCORD_AUTO_THREAD_CHANNEL_IDS=1234567890,2345   # この ch だけ
DISCORD_AUTO_THREAD_CHANNEL_IDS=                  # 使わない (ch に直接答える)
```

変えたら秘書を再起動する。DM とフォーラムの投稿の中はスレッドを立てられないので、そこではいつも直接答える (1 回失敗した ch は 7 日試さない)。

bot には、その ch で次の権限が要る (SETUP.md §D の招待 URL で付ける。後から足すならサーバ設定 → ロール → bot のロール):

- Create Public Threads (公開スレッドの作成)
- Send Messages in Threads (スレッドでメッセージを送信)
- Manage Threads (スレッドの管理。✅ で閉じる所で使う)

`/discord:access` で ch に `requireMention` を付けている場合、スレッドの中の続きにも bot へのメンションが要る (プラグインはスレッドを親の ch の決まりで受け取る)。

## しくみ

| 部品 | 役目 |
|---|---|
| `scripts/lib/discord_threads.py` | 台帳 (`data/discord_threads/threads.json`)、どの ch をスレッドにするか、スレッドを立てる、閉じる見張りを起こす |
| `scripts/hooks/discord_progress_start.py` (UserPromptSubmit) | 依頼が来たらスレッドを立て、「返事はスレッドに」を additionalContext で秘書に渡す |
| `scripts/hooks/discord_thread_route.py` (PreToolUse、reply) | 秘書が元の ch 宛に reply しても、宛先をスレッドに替える (`updatedInput`)。案内を読み落としても返事はスレッドに出る |
| `scripts/hooks/discord_progress_posttool.py` ・ `discord_turn_end.py` | スレッド宛の返事も「届いた」と数える。返事の後に、その受信メッセージを ✅ の見張りに足す |
| `scripts/discord_thread_closer.py` | ✅ を bot 以外が押したらスレッドを閉じる。Stop hook がデタッチで起こし、見張るスレッドが無くなったら自分で終わる (cron は要らない) |

hook は同梱の `.claude/settings.json` に入っているので、追加の登録は要らない。

Discord プラグインはリアクションを秘書に渡さないので、✅ は見張りが 30 秒ごとに API で見に行く。見張るのは最後の返事から 1 日まで (それより後は Discord が自動で閉じる)。

スレッドは元のメッセージと同じ id になる。bot を 2 体置いて同じメッセージに同時に立てようとしても、2 本目は「もうある」と返るので同じスレッドを使う。

`scripts/lib/discord_emoji.py` は、bot のアプリの絵文字を進み具合のリアクションに使う任意の仕組み。`data/discord_emoji.json` が無ければ標準の絵文字 (📨 ▶ ✅ ⚠️) のままで、何もしなくてよい。

## テスト

```
python3 -m pytest -q tests/test_discord_threads.py tests/test_discord_progress.py
```
