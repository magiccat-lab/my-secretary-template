#!/usr/bin/env python3
"""秘書専用の絵文字「紙の札」(fuda_*) を使う所 (2026-10-15 導入)。

絵 (任意) を bot の
アプリの絵文字 (Application Emoji) として上げ、id を data/discord_emoji.json に書く。
アプリの絵文字はサーバの絵文字の枠を使わず、bot が入っているどのサーバでも使える。
ただし bot ごとに別なので、表は bot の id で分けて持つ。

  {"bots": {"<bot_id>": {"name": "...", "marks": {"done": "<:fuda_done:123>", ...}}}}

表が無い ・ その bot の分が無い時は、元の標準の絵文字のまま (今までと同じ見た目) になる。

使い方:
  from lib import discord_emoji
  discord_emoji.mark("todo", "📌")        # 本文に入れる <:fuda_todo:id> (無ければ "📌")
  discord_emoji.reaction_name("✅")        # リアクションの URL に入れる fuda_done:id (無ければ "✅")
"""
import base64
import json
import os
import re

# 進行表示などで付ける標準の絵文字 → 札の名前 (fuda_ の後ろ)
REACTION_FUDA = {
    "📨": "received", "▶": "doing", "▶️": "doing", "🔄": "doing", "✅": "done",
    "⚠️": "fail", "⏳": "wait", "✏️": "pen", "📥": "inbox", "🛑": "cancel", "❓": "ask",
    "⏸": "queued", "☀️": "lunch", "🌙": "dinner",
}

_CUSTOM_RE = re.compile(r"^<?a?:?([A-Za-z0-9_]{2,32}):(\d+)>?$")


def _secretary_dir():
    return os.environ.get("SECRETARY_DIR") or os.path.expanduser("~/secretary")


def config_path():
    return os.environ.get("DISCORD_EMOJI_CONFIG") or os.path.join(_secretary_dir(), "data", "discord_emoji.json")


def bot_id_from_token(token):
    """bot のトークンの 1 つ目の区切りは bot の id を base64 にした物。通信せずに id が分かる。"""
    try:
        head = str(token).split(".", 1)[0]
        head += "=" * (-len(head) % 4)
        value = base64.urlsafe_b64decode(head.encode()).decode()
        return value if value.isdigit() else None
    except Exception:
        return None


def _current_bot_id():
    try:
        from lib import discord_rest  # noqa: PLC0415
        return bot_id_from_token(discord_rest.load_token())
    except Exception:
        return None


def load_table():
    try:
        with open(config_path(), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def marks(bot_id=None):
    """今の bot (または bot_id) の {札の名前: "<:fuda_x:id>"}。無ければ空。"""
    bot_id = bot_id or _current_bot_id()
    if not bot_id:
        return {}
    entry = (load_table().get("bots") or {}).get(str(bot_id)) or {}
    return entry.get("marks") or {}


def mark(key, fallback="", bot_id=None):
    """本文に入れる札。無ければ fallback。"""
    return marks(bot_id).get(key) or fallback


def reaction_name(emoji, bot_id=None):
    """リアクションの URL に入れる名前。札があれば fuda_x:id、無ければ元の絵文字。"""
    key = REACTION_FUDA.get(emoji)
    if not key:
        return emoji
    m = _CUSTOM_RE.match(marks(bot_id).get(key, ""))
    return f"{m.group(1)}:{m.group(2)}" if m else emoji
