#!/usr/bin/env python3
"""依頼のスレッド (lib/discord_threads.py) の検証 (札の絵文字 lib/discord_emoji.py は任意)。2026-10-15。

ネットワーク不要。discord_rest の関数をフェイクに差し替えて、Discord API は叩かない。

実行:
  python3 -m unittest discover -s tests -p 'test_discord_threads.py'
"""
import base64
import io
import json
import os
import sys
import unittest
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from test_discord_progress import (  # noqa: E402
    REPLY_TOOL, RestPatchedTestCase, channel_tag, reply_success_text,
    row_tool_result, row_tool_use, row_user,
)
from lib import discord_emoji                    # noqa: E402
from lib import discord_progress_state as state  # noqa: E402
from lib import discord_rest                     # noqa: E402
from lib import discord_threads as threads       # noqa: E402
import discord_progress_start as start_hook       # noqa: E402
import discord_progress_posttool as posttool_hook  # noqa: E402
import discord_thread_route as route_hook         # noqa: E402
import discord_turn_end as turn_end_hook          # noqa: E402
import discord_thread_closer as closer            # noqa: E402

PARENT = "111"
MSG = "222"
THREAD = "777"
BOT_ID = "1000000000000000001"
USER_ID = "42"


def fake_token(bot_id=BOT_ID):
    head = base64.urlsafe_b64encode(bot_id.encode()).decode().rstrip("=")
    return f"{head}.xxxx.yyyy"


class ThreadTestCase(RestPatchedTestCase):
    def setUp(self):
        super().setUp()
        self.created = []
        self.archived = []
        self.reactions = {}  # (chat, mid, emoji) -> [user ids]
        self.closer_spawned = 0
        self._orig_extra = {n: getattr(discord_rest, n) for n in
                            ("create_thread", "archive_thread", "reaction_user_ids", "load_token")}
        self._orig_spawn_closer = threads.spawn_closer

        def create_thread(chat_id, message_id, name):
            self.created.append((str(chat_id), str(message_id), name))
            return 201, THREAD

        def archive_thread(thread_id):
            self.archived.append(str(thread_id))
            return 200, True

        def reaction_user_ids(chat_id, message_id, emoji):
            return self.reactions.get((str(chat_id), str(message_id), emoji), [])

        def spawn_closer():
            self.closer_spawned += 1
            return 1

        discord_rest.create_thread = create_thread
        discord_rest.archive_thread = archive_thread
        discord_rest.reaction_user_ids = reaction_user_ids
        discord_rest.load_token = lambda: fake_token()
        threads.spawn_closer = spawn_closer
        os.environ["DISCORD_AUTO_THREAD_CHANNEL_IDS"] = PARENT

    def tearDown(self):
        for name, fn in self._orig_extra.items():
            setattr(discord_rest, name, fn)
        threads.spawn_closer = self._orig_spawn_closer
        os.environ.pop("DISCORD_AUTO_THREAD_CHANNEL_IDS", None)
        super().tearDown()

    def run_start(self, chat_id=PARENT, message_id=MSG, body="明日の天気を調べて"):
        buf = io.StringIO()
        with redirect_stdout(buf):
            start_hook.main({"prompt": channel_tag(chat_id, message_id, body=body)})
        out = buf.getvalue().strip()
        return json.loads(out) if out else None

    def run_route(self, tool_input, rows):
        path = self.write_transcript(rows)
        buf = io.StringIO()
        with redirect_stdout(buf):
            route_hook.main({"tool_name": REPLY_TOOL, "tool_input": tool_input, "transcript_path": path})
        out = buf.getvalue().strip()
        return json.loads(out) if out else None


class TestSettings(ThreadTestCase):
    def test_only_listed_channels(self):
        self.assertTrue(threads.wants_thread(PARENT))
        self.assertFalse(threads.wants_thread("999"))

    def test_star_means_every_channel(self):
        os.environ["DISCORD_AUTO_THREAD_CHANNEL_IDS"] = "*"
        self.assertTrue(threads.wants_thread("999"))

    def test_unset_means_off(self):
        os.environ.pop("DISCORD_AUTO_THREAD_CHANNEL_IDS")
        self.assertFalse(threads.wants_thread(PARENT))

    def test_reads_dotenv_when_env_missing(self):
        os.environ.pop("DISCORD_AUTO_THREAD_CHANNEL_IDS")
        with open(os.path.join(self.tmpdir, ".env"), "w", encoding="utf-8") as f:
            f.write("DISCORD_AUTO_THREAD_CHANNEL_IDS=555,666\n")
        self.assertTrue(threads.wants_thread("666"))
        self.assertFalse(threads.wants_thread(PARENT))

    def test_failed_channel_is_remembered(self):
        discord_rest.create_thread = lambda c, m, n: (400, None)  # DM などで立てられない
        self.assertIsNone(threads.ensure_thread(PARENT, MSG, "x"))
        self.assertFalse(threads.wants_thread(PARENT))

    def test_thread_already_exists_uses_message_id(self):
        calls = []

        class Resp:
            status_code = 400
            content = b"1"
            text = "exists"

            @staticmethod
            def json():
                return {"code": discord_rest.THREAD_ALREADY_EXISTS}

        orig = discord_rest._request
        discord_rest._request = lambda *a, **k: calls.append(a) or Resp()
        try:
            self.assertEqual(self._orig_extra["create_thread"](PARENT, MSG, "x"), (400, MSG))
        finally:
            discord_rest._request = orig

    def test_thread_name_first_line(self):
        self.assertEqual(threads.thread_name(channel_tag(PARENT, MSG, body="<@123> 天気\n二行目")), "天気")
        self.assertEqual(threads.thread_name(channel_tag(PARENT, MSG, body="")), threads.DEFAULT_NAME)
        self.assertEqual(len(threads.thread_name("あ" * 100)), threads.THREAD_NAME_MAX)


class TestFlow(ThreadTestCase):
    def test_start_creates_thread_and_tells_model(self):
        out = self.run_start()
        self.assertEqual(self.created, [(PARENT, MSG, "明日の天気を調べて")])
        ctx = out["hookSpecificOutput"]["additionalContext"]
        self.assertIn(THREAD, ctx)
        self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "UserPromptSubmit")
        # 受け取りの📨は元の ch の元のメッセージに付ける
        self.assertIn(("react", PARENT, MSG, "📨"), self.fake.calls)
        self.assertEqual(threads.reply_chat(PARENT, MSG), THREAD)

    def test_start_prints_nothing_when_off(self):
        os.environ.pop("DISCORD_AUTO_THREAD_CHANNEL_IDS")
        self.assertIsNone(self.run_start())
        self.assertEqual(self.created, [])

    def test_route_moves_reply_into_thread(self):
        self.run_start()
        out = self.run_route({"chat_id": PARENT, "text": "晴れです", "reply_to": MSG},
                             [row_user(channel_tag(PARENT, MSG))])
        hso = out["hookSpecificOutput"]
        self.assertEqual(hso["hookEventName"], "PreToolUse")
        self.assertEqual(hso["updatedInput"], {"chat_id": THREAD, "text": "晴れです"})

    def test_route_creates_thread_when_start_hook_did_not_run(self):
        out = self.run_route({"chat_id": PARENT, "text": "晴れです"},
                             [row_user(channel_tag(PARENT, MSG, body="天気"))])
        self.assertEqual(self.created, [(PARENT, MSG, "天気")])
        self.assertEqual(out["hookSpecificOutput"]["updatedInput"]["chat_id"], THREAD)

    def test_route_leaves_other_channels_alone(self):
        self.run_start()
        self.assertIsNone(self.run_route({"chat_id": "999", "text": "通知"},
                                         [row_user(channel_tag(PARENT, MSG))]))
        self.assertIsNone(self.run_route({"chat_id": THREAD, "text": "もうスレッド宛"},
                                         [row_user(channel_tag(PARENT, MSG))]))

    def test_route_does_nothing_when_off(self):
        os.environ.pop("DISCORD_AUTO_THREAD_CHANNEL_IDS")
        self.assertIsNone(self.run_route({"chat_id": PARENT, "text": "x"},
                                         [row_user(channel_tag(PARENT, MSG))]))

    def _turn_rows(self, reply_chat):
        return [
            row_user(channel_tag(PARENT, MSG)),
            row_tool_use("t1", REPLY_TOOL, {"chat_id": reply_chat, "text": "晴れです"}),
            row_tool_result("t1", reply_success_text("888")),
        ]

    def test_posttool_and_turn_end_with_thread_reply(self):
        self.run_start()
        rows = self._turn_rows(THREAD)
        path = self.write_transcript(rows)
        posttool_hook.main({
            "tool_name": REPLY_TOOL,
            "tool_input": {"chat_id": THREAD, "text": "晴れです"},
            "tool_response": {"content": [{"type": "text", "text": reply_success_text("888")}]},
            "transcript_path": path,
        })
        # 状態は受信した元の ch の鍵のまま進む
        self.assertEqual(state.load(PARENT)["stage"], state.STAGE_WORKING)
        self.assertIn(("react", PARENT, MSG, "▶"), self.fake.calls)

        buf = io.StringIO()
        with redirect_stdout(buf):
            turn_end_hook.main({"transcript_path": path})
        self.assertEqual(buf.getvalue().strip(), "")  # 差し戻さない (スレッド宛の返事も配信済み)
        self.assertIn(("react", PARENT, MSG, "✅"), self.fake.calls)
        self.assertIsNone(state.load(PARENT))
        t = threads.load()["threads"][THREAD]
        self.assertEqual([x[:2] for x in t["close_targets"]], [[PARENT, MSG]])
        self.assertEqual(self.closer_spawned, 1)

    def test_turn_end_counts_original_channel_reply_too(self):
        """PreToolUse で替えた後の宛先が transcript に残らない版でも、元の ch 宛を配信済みと数える。"""
        self.run_start()
        path = self.write_transcript(self._turn_rows(PARENT))
        buf = io.StringIO()
        with redirect_stdout(buf):
            turn_end_hook.main({"transcript_path": path})
        self.assertEqual(buf.getvalue().strip(), "")
        self.assertIn(THREAD, threads.load()["threads"])
        self.assertTrue(threads.load()["threads"][THREAD]["close_targets"])

    def test_follow_up_inside_thread(self):
        self.run_start()
        self.created.clear()
        # スレッドの中の続きの発言: 新しいスレッドは立てず、返事もそのまま
        self.assertIsNone(self.run_start(chat_id=THREAD, message_id="333"))
        self.assertEqual(self.created, [])
        self.assertIsNone(self.run_route({"chat_id": THREAD, "text": "続き"},
                                         [row_user(channel_tag(THREAD, "333"))]))
        threads.mark_archived(THREAD, by=USER_ID)
        path = self.write_transcript([
            row_user(channel_tag(THREAD, "333")),
            row_tool_use("t2", REPLY_TOOL, {"chat_id": THREAD, "text": "続き"}),
            row_tool_result("t2", reply_success_text("889")),
        ])
        with redirect_stdout(io.StringIO()):
            turn_end_hook.main({"transcript_path": path})
        t = threads.load()["threads"][THREAD]
        self.assertIsNone(t["archived_at"])  # 続きが来たらもう一度見張る
        self.assertEqual(t["close_targets"][-1][:2], [THREAD, "333"])


class TestCloser(ThreadTestCase):
    def _ready(self):
        self.run_start()
        threads.add_close_target(PARENT, MSG)

    def test_closes_when_person_presses_check(self):
        self._ready()
        self.reactions[(PARENT, MSG, "✅")] = [BOT_ID, USER_ID]
        closed, remaining = closer.check_once()
        self.assertEqual((closed, remaining), (1, 0))
        self.assertEqual(self.archived, [THREAD])
        self.assertEqual(threads.load()["threads"][THREAD]["closed_by"], USER_ID)
        self.assertEqual(threads.open_threads(), [])

    def test_bot_only_check_keeps_open(self):
        self._ready()
        self.reactions[(PARENT, MSG, "✅")] = [BOT_ID]
        self.assertEqual(closer.check_once(), (0, 1))
        self.assertEqual(self.archived, [])

    def test_fuda_done_counts(self):
        self._ready()
        self.write_emoji_table({"done": "<:fuda_done:555>"})
        self.reactions[(PARENT, MSG, "fuda_done:555")] = [BOT_ID, USER_ID]
        self.assertEqual(closer.check_once(), (1, 0))

    def test_old_threads_are_not_watched(self):
        self._ready()
        later = threads.load()["threads"][THREAD]["close_targets"][-1][2] + 2 * 86400
        self.assertEqual(threads.open_threads(now=later), [])

    def write_emoji_table(self, marks, bot_id=BOT_ID):
        os.makedirs(os.path.join(self.tmpdir, "data"), exist_ok=True)
        with open(os.path.join(self.tmpdir, "data", "discord_emoji.json"), "w", encoding="utf-8") as f:
            json.dump({"bots": {bot_id: {"name": "ryu", "marks": marks}}}, f)


class TestEmoji(ThreadTestCase):
    def setUp(self):
        super().setUp()
        os.makedirs(os.path.join(self.tmpdir, "data"), exist_ok=True)
        with open(os.path.join(self.tmpdir, "data", "discord_emoji.json"), "w", encoding="utf-8") as f:
            json.dump({"bots": {BOT_ID: {"name": "ryu", "marks": {"done": "<:fuda_done:555>",
                                                                "todo": "<:fuda_todo:556>"}}}}, f)

    def test_bot_id_from_token(self):
        self.assertEqual(discord_emoji.bot_id_from_token(fake_token()), BOT_ID)
        self.assertIsNone(discord_emoji.bot_id_from_token("garbage"))

    def test_mark_and_reaction_name(self):
        self.assertEqual(discord_emoji.mark("todo", "📌"), "<:fuda_todo:556>")
        self.assertEqual(discord_emoji.mark("note", "📝"), "📝")
        self.assertEqual(discord_emoji.reaction_name("✅"), "fuda_done:555")
        self.assertEqual(discord_emoji.reaction_name("📨"), "📨")  # 表に無い札は標準のまま

    def test_other_bot_gets_standard(self):
        discord_rest.load_token = lambda: fake_token("999999")
        self.assertEqual(discord_emoji.reaction_name("✅"), "✅")

    def test_react_falls_back_to_standard_when_fuda_fails(self):
        tried = []
        orig_raw = discord_rest._react_raw
        discord_rest.react = self._orig_rest["react"]
        discord_rest._react_raw = lambda c, m, e: tried.append(e) or e == "✅"
        try:
            self.assertTrue(discord_rest.react(PARENT, MSG, "✅"))
        finally:
            discord_rest._react_raw = orig_raw
        self.assertEqual(tried, ["fuda_done:555", "✅"])


class TestSettingsHooks(unittest.TestCase):
    def test_route_hook_registered(self):
        root = os.path.abspath(os.path.join(HERE, ".."))
        with open(os.path.join(root, ".claude", "settings.json"), encoding="utf-8") as f:
            settings = json.load(f)
        groups = settings["hooks"]["PreToolUse"]
        self.assertEqual(groups[0]["matcher"], "mcp__plugin_discord_discord__reply")
        self.assertIn("discord_thread_route.py", groups[0]["hooks"][0]["command"])


if __name__ == "__main__":
    unittest.main()
