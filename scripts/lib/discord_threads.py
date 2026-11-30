#!/usr/bin/env python3
"""依頼ごとにスレッドを立てて、そこで答える仕組みの台帳と判定 (2026-10-15 導入)。

決めた ch (DISCORD_AUTO_THREAD_CHANNEL_IDS) に来たメッセージから Discord のスレッドを
立て、秘書の返事はそのスレッドの中に出す。返事が届くと受信メッセージに✅が付き
(既存の進行表示)、その✅を人が押すとスレッドを閉じる (archive。一覧から消える)。
閉じたスレッドに書けば Discord が開き直すので、続きは同じスレッドで頼める。

設定 (環境変数、無ければ $SECRETARY_DIR/.env の行を読む):
  DISCORD_AUTO_THREAD_CHANNEL_IDS=1234,5678   # この ch だけスレッドにする
  DISCORD_AUTO_THREAD_CHANNEL_IDS=*           # 許可している全部の ch (DM は立てられないので素通り)
  未設定・空なら何もしない (今までどおり ch に直接答える)

台帳: $SECRETARY_DIR/data/discord_threads/threads.json
  {
    "threads": {
      "<thread_id>": {
        "parent_id": "...", "starter_id": "...", "name": "...",
        "created_at": 1234567890.0,
        "bot_state_dir": "",            # 立てた bot の DISCORD_STATE_DIR (2 体目の bot なら別の dir)
        "close_targets": [["<chat_id>", "<message_id>", <ts>], ...],  # ✅を見る受信メッセージ
        "archived_at": null, "closed_by": null
      }
    },
    "no_thread": {"<chat_id>": <ts>}   # 立てられなかった ch (DM ・ 既存のスレッドの中)。同じ ch で毎回失敗しない様に覚える
  }

hook の中から呼ばれる前提なので、外に例外を投げない (失敗はログ + None)。
"""
import contextlib
import fcntl
import json
import os
import re
import subprocess
import sys
import tempfile
import time

THREAD_NAME_MAX = 40
DEFAULT_NAME = "依頼"
# 閉じるのを見張るのは、最後の返事からこの日数まで (それより後は Discord が 24 時間で自動で閉じる)
WATCH_DAYS = 1.0
# 台帳から消すのは、閉じてからこの日数後
PRUNE_DAYS = 30.0
NO_THREAD_TTL_SEC = 7 * 24 * 3600


def _secretary_dir():
    return os.environ.get("SECRETARY_DIR") or os.path.expanduser("~/secretary")


def _dir():
    return os.path.join(_secretary_dir(), "data", "discord_threads")


def registry_path():
    return os.path.join(_dir(), "threads.json")


def setting(name):
    """環境変数 → $SECRETARY_DIR/.env の順に読む (hook は .env を継がない起動もあるため)。"""
    value = os.environ.get(name)
    if value is not None:
        return value
    try:
        with open(os.path.join(_secretary_dir(), ".env"), encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line.startswith(name + "="):
                    return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return None


def auto_channels():
    """スレッドにする ch の集合。"*" なら {"*"}。未設定なら空。"""
    raw = (setting("DISCORD_AUTO_THREAD_CHANNEL_IDS") or "").strip()
    if not raw:
        return set()
    return {x.strip() for x in raw.split(",") if x.strip()}


@contextlib.contextmanager
def _locked():
    os.makedirs(_dir(), exist_ok=True)
    fd = os.open(registry_path() + ".lock", os.O_CREAT | os.O_RDWR, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        except OSError:
            pass
        os.close(fd)


def _load():
    try:
        with open(registry_path(), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    data.setdefault("threads", {})
    data.setdefault("no_thread", {})
    return data


def _save(data):
    os.makedirs(_dir(), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=_dir(), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, registry_path())
    except Exception:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def load():
    """台帳を読むだけ (ロック無し。判定用)。"""
    return _load()


def mutate(fn):
    """ロックの中で読み → fn(data) → 書く。fn の戻り値を返す。"""
    with _locked():
        data = _load()
        result = fn(data)
        _save(data)
        return result


def thread_for(chat_id, message_id, data=None):
    """(ch, 受信メッセージ) から立てたスレッドの id。無ければ None。"""
    if not chat_id or not message_id:
        return None
    data = data or _load()
    for tid, t in data["threads"].items():
        if str(t.get("parent_id")) == str(chat_id) and str(t.get("starter_id")) == str(message_id):
            return tid
    return None


def is_thread(chat_id, data=None):
    data = data or _load()
    return str(chat_id) in data["threads"]


def reply_chat(chat_id, message_id, data=None):
    """返事を出す先。スレッドがあればスレッド、無ければ元の ch。"""
    return thread_for(chat_id, message_id, data) or chat_id


def wants_thread(chat_id, data=None):
    """この ch の新しい依頼をスレッドにするか。スレッドの中の続きの発言は False。"""
    if not chat_id:
        return False
    chans = auto_channels()
    if not chans:
        return False
    if "*" not in chans and str(chat_id) not in chans:
        return False
    data = data or _load()
    if str(chat_id) in data["threads"]:
        return False
    ts = data["no_thread"].get(str(chat_id))
    if ts and time.time() - float(ts) < NO_THREAD_TTL_SEC:
        return False
    return True


_TAG_RE = re.compile(r"<channel\s[^>]*>(.*?)(?:</channel>|$)", re.S)


def thread_name(prompt_text):
    """受信メッセージの本文から、スレッドの題 (1 行目を 40 字まで) を作る。"""
    body = ""
    m = _TAG_RE.search(prompt_text or "")
    if m:
        body = m.group(1)
    else:
        body = prompt_text or ""
    for line in body.splitlines():
        line = re.sub(r"<[@#!&]*\d+>", "", line).strip()
        if line:
            return line[:THREAD_NAME_MAX]
    return DEFAULT_NAME


def ensure_thread(chat_id, message_id, name, rest=None):
    """(ch, 受信メッセージ) のスレッドを立てる (立ててあればその id)。立てられなければ None。

    立てられなかった ch は no_thread に覚え、7 日は試さない (DM ・ 手で立てたスレッドの中など)。
    同じメッセージに 2 本の bot が同時に立てようとした時は、Discord が「もうある」と返すので、
    そのスレッド (id はメッセージと同じ) を使う。
    """
    if not chat_id or not message_id:
        return None
    try:
        if rest is None:
            from lib import discord_rest as rest  # noqa: PLC0415
        with _locked():
            data = _load()
            existing = thread_for(chat_id, message_id, data)
            if existing:
                return existing
            if not wants_thread(chat_id, data):
                return None
            status, thread_id = rest.create_thread(chat_id, message_id, name or DEFAULT_NAME)
            if not thread_id:
                if status in (400, 403, 404):
                    data["no_thread"][str(chat_id)] = time.time()
                    _save(data)
                return None
            data["threads"][str(thread_id)] = {
                "parent_id": str(chat_id),
                "starter_id": str(message_id),
                "name": name or DEFAULT_NAME,
                "created_at": time.time(),
                "bot_state_dir": os.environ.get("DISCORD_STATE_DIR", ""),
                "close_targets": [],
                "archived_at": None,
                "closed_by": None,
            }
            _save(data)
            return str(thread_id)
    except Exception as e:
        _log(f"ensure_thread例外: chat_id={chat_id} message_id={message_id}: {e}")
        return None


def add_close_target(chat_id, message_id):
    """返事が届いた受信メッセージを、そのスレッドの「✅を見る所」に足す。足したスレッド id を返す。

    ch の依頼 (スレッドの元) なら (ch, 元のメッセージ)、スレッドの中の続きなら (スレッド, その発言)。
    閉じたスレッドで続きが来た時は、閉じた印を外してもう一度見張る。
    """
    def _fn(data):
        tid = thread_for(chat_id, message_id, data)
        if tid is None and str(chat_id) in data["threads"]:
            tid = str(chat_id)
        if tid is None:
            return None
        t = data["threads"][tid]
        target = [str(chat_id), str(message_id), time.time()]
        targets = [x for x in t.get("close_targets", []) if x[:2] != target[:2]]
        targets.append(target)
        t["close_targets"] = targets[-10:]
        t["archived_at"] = None
        t["closed_by"] = None
        return tid

    try:
        return mutate(_fn)
    except Exception as e:
        _log(f"add_close_target例外: {e}")
        return None


def open_threads(data=None, now=None):
    """見張る (閉じていない ・ 最後の返事から WATCH_DAYS 以内の) スレッド [(id, 台帳の行)]。"""
    data = data or _load()
    now = now or time.time()
    out = []
    for tid, t in data["threads"].items():
        if t.get("archived_at"):
            continue
        targets = t.get("close_targets") or []
        if not targets:
            continue
        if now - float(targets[-1][2]) > WATCH_DAYS * 86400:
            continue
        out.append((tid, t))
    return out


def mark_archived(thread_id, by):
    def _fn(data):
        t = data["threads"].get(str(thread_id))
        if t is None:
            return False
        t["archived_at"] = time.time()
        t["closed_by"] = by
        return True

    return mutate(_fn)


def prune(now=None):
    """閉じて PRUNE_DAYS 過ぎたスレッドと、古い no_thread を台帳から消す。"""
    now = now or time.time()

    def _fn(data):
        n = 0
        for tid in list(data["threads"]):
            t = data["threads"][tid]
            last = max([float(t.get("created_at") or 0)] + [float(x[2]) for x in t.get("close_targets") or []])
            if now - last > PRUNE_DAYS * 86400:
                del data["threads"][tid]
                n += 1
        for cid in list(data["no_thread"]):
            if now - float(data["no_thread"][cid]) > NO_THREAD_TTL_SEC:
                del data["no_thread"][cid]
        return n

    return mutate(_fn)


def inbound_home(chat_id, inbound):
    """PostToolUse / Stop で見た返事の宛先を、進行表示の状態の鍵 (受信した ch) に戻す。

    inbound は transcript の直近の受信 (ch, message_id)。返事がその依頼から立てた
    スレッド宛なら元の ch を返す。それ以外は chat_id のまま。
    """
    if not inbound:
        return chat_id
    in_chat, in_mid = inbound
    if str(chat_id) == str(in_chat):
        return chat_id
    tid = thread_for(in_chat, in_mid)
    if tid and str(tid) == str(chat_id):
        return in_chat
    return chat_id


# --- 閉じる見張り (discord_thread_closer.py) を起こす ---------------------------

def closer_script_path():
    return os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                                        "discord_thread_closer.py"))


def closer_lock_path():
    return os.path.join(_dir(), "closer.lock")


def closer_running():
    """見張りが動いているか (ロックが取れなければ動いている)。"""
    os.makedirs(_dir(), exist_ok=True)
    fd = os.open(closer_lock_path(), os.O_CREAT | os.O_RDWR, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return True
    fcntl.flock(fd, fcntl.LOCK_UN)
    os.close(fd)
    return False


def spawn_closer():
    """見張りが動いていなければデタッチで起こす。二重に起きても見張り側のロックで 1 本になる。"""
    try:
        if closer_running():
            return None
        logdir = os.path.join(_secretary_dir(), "data", "logs")
        os.makedirs(logdir, exist_ok=True)
        logf = open(os.path.join(logdir, "discord_thread_closer.log"), "a", encoding="utf-8")
        proc = subprocess.Popen([sys.executable, closer_script_path()], start_new_session=True,
                                stdout=logf, stderr=logf)
        return proc.pid
    except Exception as e:
        _log(f"spawn_closer例外: {e}")
        return None


def _log(message):
    try:
        path = os.path.join(_secretary_dir(), "data", "logs", "discord_threads.log")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%Y-%m-%dT%H:%M:%S')}] {message}\n")
    except Exception:
        pass
