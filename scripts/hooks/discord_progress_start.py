#!/usr/bin/env python3
"""UserPromptSubmit hook: Discordから来たターンの進行表示を早めに開始する(ベストエフォート)。

やること(見つかって DISCORD_PROGRESS_ENABLED != "0" の時だけ):
  1. promptの中のchannelタグから(chat_id, message_id)を取る
  2. 受信メッセージに📨をリアクション
  3. 状態が無ければstate.ensure_startedで新規作成し、editorを起動する
     (B1対策: 二重起動防止のflockはensure_started側で持つ)

注意: このhookがDiscord由来のchannel messageで本当に発火するかは未確認。
発火しなくても scripts/hooks/discord_progress_posttool.py (PostToolUse) が
最初のreply/edit_message成功時に同じ状態を作ってeditorも起動するので、
進行表示の正しさはこのhookに依存しない(📨が少し遅れて▶から始まるだけ)。

2026-10-15: スレッド (lib/discord_threads.py)。DISCORD_AUTO_THREAD_CHANNEL_IDS の ch の
依頼なら、ここで受信メッセージからスレッドを立て、「返事はこのスレッドに」を
additionalContext でモデルに渡す。ここが発火しなくても PreToolUse の
discord_thread_route.py が最初の reply の宛先をスレッドへ替える。

UserPromptSubmitのstdoutはモデルのcontextに注入されるため、スレッドを立てた時の
案内(JSON)以外は何も出力しない。
失敗しても必ずexit 0(モデルのターンを止めない)。lib importが失敗しても
(requestsが無い等)ImportErrorを外に漏らさずno-opにする。
"""
import json
import os
import sys

try:
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    from lib import discord_rest                     # noqa: E402
    from lib import discord_progress_state as state  # noqa: E402
    from lib import discord_threads as threads       # noqa: E402
    _IMPORT_OK = True
except Exception:
    _IMPORT_OK = False


def _enabled():
    return os.environ.get("DISCORD_PROGRESS_ENABLED", "1") != "0"


def main(payload=None):
    if not _IMPORT_OK:
        return
    if payload is None:
        try:
            payload = json.load(sys.stdin)
        except Exception:
            return

    prompt = payload.get("prompt") or ""
    parsed = state.parse_channel_tag(prompt)
    if not parsed:
        return
    chat_id, message_id = parsed

    thread_id = threads.ensure_thread(chat_id, message_id, threads.thread_name(prompt))
    if threads.open_threads():
        threads.spawn_closer()  # 再起動などで見張りが止まっていたら起こし直す
    if thread_id:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "UserPromptSubmit",
            "additionalContext": thread_hint(thread_id),
        }}, ensure_ascii=False))

    if not _enabled():
        return
    discord_rest.react(chat_id, message_id, "📨")
    state.ensure_started(chat_id, message_id)


def thread_hint(thread_id):
    return (f"[スレッド] この依頼のスレッドを立てた。返事は reply の chat_id を {thread_id} にして"
            "スレッドの中に出す (reply_to は付けない)。スレッドの中の自分の返事を edit_message で直す時も"
            "同じ chat_id。元のメッセージは元の ch にあるので、そこへの react は元の chat_id のまま。")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
