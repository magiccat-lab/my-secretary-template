#!/usr/bin/env python3
"""PreToolUse hook (matcher: mcp__plugin_discord_discord__reply): 依頼の返事をスレッドへ回す。

2026-10-15 導入 (lib/discord_threads.py)。モデルが元の ch 宛に reply しても、その依頼から
スレッドを立ててあれば (無ければここで立てて) 宛先をスレッドに替える。
UserPromptSubmit (discord_progress_start.py) の案内をモデルが読み落としても、
返事は必ずスレッドの中に出る。

替えるのは「直近の受信メッセージと同じ ch 宛の reply」だけ。reply_to が前の依頼
(スレッドあり) を指していればそのスレッドへ。新しく立てるのは直近の受信メッセージだけ。
スレッドの中には元のメッセージが無いので reply_to は外す。
スレッドにしない ch ・ 別の ch 宛 ・ 判定できない時は何も出さない (そのまま通す)。

Print: 宛先を替える時だけ hookSpecificOutput.updatedInput の JSON。always exit 0。
"""
import json
import os
import sys

try:
    HOOKS_DIR = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, os.path.join(HOOKS_DIR, ".."))
    from lib import discord_progress_state as state  # noqa: E402
    from lib import discord_threads as threads       # noqa: E402
    _IMPORT_OK = True
except Exception:
    _IMPORT_OK = False

REPLY_TOOL = "mcp__plugin_discord_discord__reply"


def _latest_inbound(transcript_path):
    """transcript の直近の受信 ((chat_id, message_id), 本文)。無ければ (None, "")。"""
    rows = state.load_transcript_rows(transcript_path)
    idx = state.find_latest_inbound_index(rows)
    if idx is None:
        return None, ""
    text = state.text_of(rows[idx])
    return state.parse_channel_tag(text), text


def route(payload):
    """替えた後の tool_input を返す。替えないなら None。"""
    if payload.get("tool_name") != REPLY_TOOL:
        return None
    tool_input = payload.get("tool_input") or {}
    chat_id = tool_input.get("chat_id")
    if not chat_id:
        return None

    data = threads.load()
    if threads.is_thread(chat_id, data):
        return None  # もうスレッド宛

    inbound, text = _latest_inbound(payload.get("transcript_path"))
    if not inbound or str(inbound[0]) != str(chat_id):
        return None  # この依頼の ch 宛ではない (別の ch への通知など)
    message_id = inbound[1]

    # reply_to が前の依頼 (スレッドあり) を指していればそのスレッド。新しく立てるのは今の依頼だけ
    thread_id = threads.thread_for(chat_id, tool_input.get("reply_to"), data) \
        or threads.thread_for(chat_id, message_id, data)
    if thread_id is None:
        thread_id = threads.ensure_thread(chat_id, message_id, threads.thread_name(text))
    if not thread_id:
        return None

    new_input = dict(tool_input)
    new_input["chat_id"] = str(thread_id)
    new_input.pop("reply_to", None)
    return new_input


def main(payload=None):
    if not _IMPORT_OK:
        return
    if payload is None:
        try:
            payload = json.load(sys.stdin)
        except Exception:
            return
    new_input = route(payload)
    if new_input is None:
        return
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "allow",
        "permissionDecisionReason": "依頼のスレッドへ返事を回した",
        "updatedInput": new_input,
    }}, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
