#!/usr/bin/env python3
"""依頼のスレッドを、人が✅を押したら閉じる見張り (2026-10-15 導入、lib/discord_threads.py)。

Discord プラグインはリアクションを秘書に渡さないので、ここで API を見に行く。
Stop hook (discord_turn_end.py) が返事を届けた後にデタッチで起こす。見張るスレッドが
無くなったら自分で終わる (cron は要らない)。ロックで常に 1 本だけ。

見る所: 各スレッドの最後の受信メッセージ (close_targets の末尾)。返事が届くとそこに
bot が✅ (札があれば fuda_done) を付けているので、bot 以外の人がそれを押したら閉じる。
閉じたスレッドに書けば Discord が開き直し、次の返事でまた見張りに戻る。

  python3 scripts/discord_thread_closer.py          # 見張る (見張るスレッドが無くなるまで)
  python3 scripts/discord_thread_closer.py --once   # 1 回だけ見て終わる
"""
import argparse
import contextlib
import fcntl
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import discord_emoji                    # noqa: E402
from lib import discord_rest                     # noqa: E402
from lib import discord_threads as threads       # noqa: E402

INTERVAL_SEC = 30.0
CLOSE_EMOJI = "✅"


@contextlib.contextmanager
def _bot_env(state_dir):
    """スレッドを立てた bot のトークンで呼ぶ (2 体目の bot は DISCORD_STATE_DIR を替える)。"""
    old = os.environ.get("DISCORD_STATE_DIR")
    if state_dir:
        os.environ["DISCORD_STATE_DIR"] = state_dir
    else:
        os.environ.pop("DISCORD_STATE_DIR", None)
    try:
        yield
    finally:
        if old is None:
            os.environ.pop("DISCORD_STATE_DIR", None)
        else:
            os.environ["DISCORD_STATE_DIR"] = old


def _closer_user(chat_id, message_id, bot_id):
    """✅ (と札の fuda_done) を押した bot 以外の人の id。居なければ None。"""
    names = [CLOSE_EMOJI]
    fuda = discord_emoji.reaction_name(CLOSE_EMOJI, bot_id=bot_id)
    if fuda != CLOSE_EMOJI:
        names.insert(0, fuda)
    for name in names:
        users = discord_rest.reaction_user_ids(chat_id, message_id, name)
        for uid in users or []:
            if uid != str(bot_id):
                return uid
    return None


def check_once():
    """見張るスレッドを 1 回見る。閉じた数と、まだ見張る数を返す。"""
    closed = 0
    remaining = 0
    for tid, t in threads.open_threads():
        with _bot_env(t.get("bot_state_dir") or ""):
            bot_id = discord_emoji.bot_id_from_token(discord_rest.load_token())
            chat_id, message_id = t["close_targets"][-1][:2]
            uid = _closer_user(chat_id, message_id, bot_id)
            if uid is None:
                remaining += 1
                continue
            status, ok = discord_rest.archive_thread(tid)
        if ok or status == 404:
            threads.mark_archived(tid, by=uid if ok else "gone")
            closed += 1
            print(f"[closer] {time.strftime('%F %T')} thread={tid} closed_by={uid} status={status}", flush=True)
        else:
            remaining += 1
            print(f"[closer] {time.strftime('%F %T')} thread={tid} 閉じられなかった status={status}", flush=True)
    return closed, remaining


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    args = ap.parse_args(argv)

    os.makedirs(os.path.dirname(threads.closer_lock_path()), exist_ok=True)
    fd = os.open(threads.closer_lock_path(), os.O_CREAT | os.O_RDWR, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return 0  # もう 1 本動いている
    try:
        threads.prune()
        while True:
            _, remaining = check_once()
            if args.once or remaining == 0:
                return 0
            time.sleep(INTERVAL_SEC)
    finally:
        os.close(fd)


if __name__ == "__main__":
    sys.exit(main())
