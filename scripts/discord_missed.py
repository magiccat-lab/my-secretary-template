#!/usr/bin/env python3
"""返事の無い Discord の発言を一覧にする (再起動 ・ 落ちていた間の取りこぼしを拾う)。

秘書のセッションが止まっている間に来た発言は、Discord プラグインが後から渡してくれない。
再起動の直後にこれを打ち、出てきた発言に答える (restart.sh の「resumed!」が案内する)。

見る所: allowlist (~/.claude/channels/discord/access.json の groups) の ch と、
その中の開いているスレッド。最後の秘書 (bot) の発言より後の、人の発言だけを出す。
スレッドが立った発言と、秘書のリアクション (📨 ▶ ✅) が付いた発言は受け取り済みとして外す。
  python3 scripts/discord_missed.py [--hours 12]
出力: 1 行 1 件 `chat_id=<id> message_id=<id> <場所> <HH:MM> <名前>: <本文>`。無ければ何も出さない。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import discord_rest  # noqa: E402

JST = timezone(timedelta(hours=9))
ACCESS = Path.home() / ".claude" / "channels" / "discord" / "access.json"


def _ts(m: dict) -> datetime:
    return datetime.fromisoformat(m["timestamp"].replace("Z", "+00:00"))


def allowed_channels() -> list[str]:
    try:
        return list(json.loads(ACCESS.read_text(encoding="utf-8")).get("groups", {}).keys())
    except (OSError, ValueError):
        return []


def guild_id() -> str:
    gid = os.environ.get("DISCORD_GUILD_ID", "")
    if gid:
        return gid
    env = Path(__file__).resolve().parent.parent / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.startswith("DISCORD_GUILD_ID="):
                return line.split("=", 1)[1].strip()
    return ""


def unanswered(msgs: list[dict], cutoff: datetime) -> list[dict]:
    """新しい順の msgs から、最後の bot の発言より後の人の発言 (古い順)。"""
    out = []
    for m in msgs:  # 新しい順
        if m.get("author", {}).get("bot"):
            break
        if m.get("type", 0) not in (0, 19):  # 通常の発言と返信だけ (スレッド作成の通知などは外す)
            continue
        if _ts(m) < cutoff:
            break
        if m.get("thread") or any(r.get("me") for r in m.get("reactions", [])):
            continue  # スレッドで答えた ・ 秘書が 📨 ▶ ✅ を付けた = 受け取り済み
        out.append(m)
    return list(reversed(out))


def targets(chans: list[str]) -> list[tuple[str, str]]:
    allowed = set(chans)
    names: dict[str, str] = {}
    gid = guild_id()
    out = []
    if gid:
        _, all_ch = discord_rest.request_json("GET", f"/guilds/{gid}/channels")
        names = {c["id"]: c.get("name", c["id"]) for c in (all_ch or [])}
    out += [(f"#{names.get(c, c)}", c) for c in chans]
    if gid:
        _, active = discord_rest.request_json("GET", f"/guilds/{gid}/threads/active")
        for t in (active or {}).get("threads", []):
            if t.get("parent_id") in allowed:
                out.append((f"#{names.get(t['parent_id'], '?')} › {t.get('name', t['id'])}", t["id"]))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=float, default=12)
    a = ap.parse_args()
    cutoff = datetime.now(timezone.utc) - timedelta(hours=a.hours)
    for label, cid in targets(allowed_channels()):
        status, msgs = discord_rest.request_json("GET", f"/channels/{cid}/messages?limit=20")
        if status != 200 or not msgs:
            continue
        for m in unanswered(msgs, cutoff):
            a_ = m.get("author", {})
            who = a_.get("global_name") or a_.get("username", "?")
            text = " ".join((m.get("content") or "").split())[:200]
            if m.get("attachments"):
                text += f" [添付 {len(m['attachments'])}]"
            print(f"chat_id={cid} message_id={m['id']} {label} "
                  f"{_ts(m).astimezone(JST):%H:%M} {who}: {text}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
