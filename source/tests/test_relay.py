from collections import deque
import ctypes
from contextlib import closing
from datetime import datetime
import json
import os
from pathlib import Path
import pty
import select
import shlex
import sqlite3
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

PACKAGE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PACKAGE))
import relay  # noqa: E402


def window(minutes, used, reset):
    return {"windowDurationMins": minutes, "usedPercent": used, "resetsAt": reset}


class QuotaTests(unittest.TestCase):
    def test_task_updates_keep_heartbeat_and_send_changes_without_waiting(self):
        from task_monitor import Task

        sender = relay.TaskFrames()
        tasks = [Task("a", "First", 10), Task("b", "Second", 8), Task("c", "Hidden", 6)]
        self.assertEqual(sender.frames((100, tasks), 100)[0], b"CQ1 T 2 1\n")
        tasks[2] = Task("d", "Another hidden task", 1)
        self.assertFalse(sender.frames((102, tasks), 102))
        self.assertTrue(sender.frames((106, tasks), 106))
        self.assertEqual(sender.frames((107, []), 107)[0], b"CQ1 T 0 0\n")
        self.assertEqual(sender.frames((107, []), 123)[0], b"CQ1 T -1 0\n")
        self.assertFalse(sender.frames((124, None), 124))
        self.assertEqual(sender.frames((125, []), 125)[0], b"CQ1 T 0 0\n")

    def test_usb_session_delivers_burst_while_polling_quota(self):
        from task_monitor import Completion

        now = 100
        writes = []
        updates = SimpleNamespace(
            quota=(now, ((5, 100), (-1, -1))),
            tasks=None,
            completions=deque((now, Completion("D", f"Task {index}")) for index in range(10)),
            playback=relay.CompletionPlayback(),
        )

        class Link:
            def write(self, frame):
                writes.append((now, frame))

            def read(self, _):
                nonlocal now
                now += 1
                if now == 118:
                    updates.quota = (now, ((6, 100), (-1, -1)))
                if now == 150:
                    raise EOFError

        with patch("relay.time.monotonic", side_effect=lambda: now), self.assertRaises(EOFError):
            relay.session(Link(), updates, False)
        events = [(sent, frame) for sent, frame in writes if frame.startswith(b"CQ1 C ")]
        self.assertEqual([frame for _, frame in events],
                         [f"CQ1 C D Task {index}\n".encode() for index in range(10)])
        self.assertGreater(events[-1][0] - events[0][0], 25)
        self.assertIn((118, b"CQ1 R 6 100 -1 -1\n"), writes)

    def test_reconnect_discards_old_events_and_sends_current_task_snapshot(self):
        from task_monitor import Completion, Task

        playback = relay.CompletionPlayback()
        playback.collect(deque([(100, Completion("D", "Old"))]), 100)
        current = Completion("S", "Recent")
        playback.collect(deque([(102, Completion("D", "Offline")), (140, current)]), 141)
        self.assertEqual(playback.take(141), current)
        self.assertIsNone(playback.take(146))
        self.assertEqual(relay.TaskFrames().frames((100, [Task("a", "Old title", 5)]), 141),
                         (b"CQ1 T -1 0\n",))

    def test_quota_expires_without_a_new_sample(self):
        frames = relay.QuotaFrames()
        update = (100, ((20, 30), (-1, -1)))
        self.assertEqual(frames.frame(update, 102), b"CQ1 R 20 28 -1 -1\n")
        self.assertIsNone(frames.frame(update, 144))
        self.assertEqual(frames.frame(update, 146), relay.ERROR_FRAME)
        self.assertEqual(frames.status, "Stale")

    def test_describe_usage_includes_remaining_and_used(self):
        self.assertEqual(relay.describe_usage(27), "73% remaining · 27% used")
        self.assertEqual(relay.describe_usage(104), "0% remaining · 104% used")
        self.assertEqual(relay.describe_usage(-1), "quota unavailable")

    def test_flipper_usb_interfaces_detected_from_linux_descriptors(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            tty_root = root / "tty"
            device = root / "usb" / "3-2"
            device.mkdir(parents=True)
            for name, value in {
                "idVendor": "0483", "idProduct": "5740", "manufacturer": "Flipper Devices Inc.",
            }.items():
                (device / name).write_text(value + "\n")
            for port, number in (("ttyACM4", "00"), ("ttyACM9", "02")):
                interface = device / f"3-2:1.{int(number, 16)}"
                interface.mkdir()
                (interface / "bInterfaceNumber").write_text(number + "\n")
                (tty_root / port).mkdir(parents=True)
                (tty_root / port / "device").symlink_to(interface)
            (tty_root / "ttyACM0").mkdir()
            with patch.object(relay.sys, "platform", "linux"):
                self.assertEqual(relay.flipper_ports(tty_root), {"/dev/ttyACM4": 0, "/dev/ttyACM9": 2})
            (device / "manufacturer").unlink()
            (device / "serial").write_text("flip_test\n")
            with patch.object(relay.sys, "platform", "linux"):
                self.assertEqual(relay.flipper_ports(tty_root)["/dev/ttyACM9"], 2)
            (device / "serial").write_text("other_device\n")
            with patch.object(relay.sys, "platform", "linux"):
                self.assertEqual(relay.flipper_ports(tty_root), {})

    def test_windows_mapped_by_duration(self):
        result = {
            "rateLimits": {"primary": window(300, 100, None)},
            "rateLimitsByLimitId": {
                "codex": {"primary": window(10_080, 53, 4421),
                          "secondary": window(300, 0, 4201)},
                "other": {"primary": window(300, 5, None)},
            },
        }
        self.assertEqual(relay.extract_windows(result, 4100.5), ((0, 101), (53, 321)))

    def test_legacy_bucket_and_expired_reset(self):
        result = {"rateLimits": {"primary": window(300, 100, 230)}}
        self.assertEqual(relay.extract_windows(result, 300), ((100, 0), (-1, -1)))

    def test_missing_and_invalid_values_have_no_estimate(self):
        result = {"rateLimits": {"primary": window([], 55, 230),
                                 "secondary": window(10_080, True, 123)}}
        self.assertEqual(relay.extract_windows(result, 0), ((-1, -1), (-1, -1)))
        result = {"rateLimits": {"primary": window(300, 12, None),
                                 "secondary": window(10_080, 21, 1_800_000)}}
        self.assertEqual(relay.extract_windows(result, 0), ((12, -1), (21, -1)))
        self.assertEqual(relay.extract_windows({}, 0), ((-1, -1), (-1, -1)))
        with self.assertRaises(relay.SourceError):
            relay.extract_windows([], 0)


class QuotaWindow(ctypes.Structure):
    _fields_ = [("used_percent", ctypes.c_int16), ("reset_seconds", ctypes.c_int32)]


class QuotaParser(ctypes.Structure):
    _fields_ = [("line", ctypes.c_char * 192), ("len", ctypes.c_size_t),
                ("overflow", ctypes.c_bool)]


class QuotaTask(ctypes.Structure):
    _fields_ = [("index", ctypes.c_uint8), ("elapsed_seconds", ctypes.c_int32),
                ("state", ctypes.c_char), ("title", ctypes.c_char * 49)]


class QuotaSnapshot(ctypes.Structure):
    _fields_ = [("windows", QuotaWindow * 2), ("task_count", ctypes.c_int8),
                ("task_extra", ctypes.c_uint8), ("tasks", QuotaTask * 2),
                ("completion_status", ctypes.c_char), ("completion_title", ctypes.c_char * 49)]


class IntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.path = Path(cls.temp.name).resolve()
        library = cls.path / "parser.so"
        subprocess.run(
            ["cc", "-shared", "-fPIC", "-Wall", "-Wextra", "-Werror",
             str(PACKAGE / "source/flipper/quota_protocol.c"), "-o", str(library)],
            check=True,
        )
        cls.lib = ctypes.CDLL(str(library))
        cls.lib.quota_parse_byte.argtypes = [
            ctypes.POINTER(QuotaParser), ctypes.c_uint8, ctypes.POINTER(QuotaSnapshot),
        ]
        cls.lib.quota_remaining_percent.argtypes = [ctypes.c_int]
        cls.lib.quota_remaining_percent.restype = ctypes.c_int
        fake = cls.path / "codex"
        fake.with_suffix(".py").write_text(
            "import json, sys, time, os\n"
            "assert sys.argv[1:] == ['app-server', '--listen', 'stdio://']\n"
            "initialized = False\n"
            "for line in sys.stdin:\n"
            "    msg = json.loads(line)\n"
            "    method = msg['method']\n"
            "    if method == 'initialized':\n"
            "        initialized = True\n"
            "        continue\n"
            "    response = {'id': msg['id']}\n"
            "    if method == 'initialize':\n"
            "        assert msg['params']['clientInfo']['name'] == 'flipper_codex_quotas'\n"
            "        response['result'] = {}\n"
            "    elif method == 'account/rateLimits/read':\n"
            "        assert initialized\n"
            "        if os.getenv('FAKE_QUOTA_ERROR'):\n"
            "            response['error'] = {'code': -1, 'message': 'Sign in'}\n"
            "        else:\n"
            "            response['result'] = {'rateLimitsByLimitId': {'codex': {\n"
            "                'primary': {'windowDurationMins': 10080, 'usedPercent': 64},\n"
            "                'secondary': {'windowDurationMins': 300, 'usedPercent': 27,\n"
            "                              'resetsAt': int(time.time())+120}}}}\n"
            "    else:\n"
            "        raise AssertionError(method)\n"
            "    print(json.dumps(response), flush=True)\n"
        )
        thread_id = "00000000-0000-0000-0000-000000000001"
        date = datetime.now()
        directory = cls.path / date.strftime("sessions/%Y/%m/%d")
        directory.mkdir(parents=True)
        rollout = directory / f"rollout-{date:%Y-%m-%dT%H-%M-%S}-{thread_id}.jsonl"
        rollout.write_text("".join(json.dumps(record) + "\n" for record in [
            {"type": "session_meta", "payload": {"source": "vscode"}},
            {"type": "event_msg", "payload": {"type": "task_started", "turn_id": "turn",
                                             "started_at": time.time() - 90}},
        ]))
        with closing(sqlite3.connect(cls.path / "state_5.sqlite")) as db, db:
            db.execute("CREATE TABLE threads (id TEXT, name TEXT, title TEXT)")
            db.execute("INSERT INTO threads VALUES (?, ?, ?)", (thread_id, "Local Codex task", "Prompt"))
        fake_lsof = cls.path / "lsof"
        fake_lsof.with_suffix(".py").write_text(
            "import os, time\n"
            "time.sleep(float(os.environ.get('FAKE_TASK_DELAY', '0')))\n"
            f"print({f'p42{chr(10)}f3{chr(10)}aw{chr(10)}n{rollout}'!r})\n"
        )
        # A shebang cannot carry a Python interpreter path that contains spaces.
        for launcher in (fake, fake_lsof):
            launcher.write_text(f'#!/bin/sh\nexec {shlex.quote(sys.executable)} "$0.py" "$@"\n')
            launcher.chmod(0o755)


    def setUp(self):
        self.parser = QuotaParser()
        self.snapshot = QuotaSnapshot()
        self.snapshot.task_count = -1
        self.snapshot.windows[0] = QuotaWindow(-1, -1)
        self.snapshot.windows[1] = QuotaWindow(-1, -1)
        self.windows = self.snapshot.windows

    def parse(self, data):
        messages = []
        for byte in data:
            result = self.lib.quota_parse_byte(self.parser, byte, self.snapshot)
            if result:
                messages.append(result)
        return messages

    def test_firmware_parser_rejects_invalid_frames_then_recovers(self):
        self.assertEqual(self.parse(b"CQ1 R 10\x00 20 30 -1\n"), [])
        self.assertEqual(self.parse(b"CQ1 R 999999999 20 30 -1\n"), [])
        self.assertEqual(self.parse(b"CQ1 R -1 20 30 -1\n"), [])
        self.assertEqual(self.parse(b"CQ1 R 10 20 30 -1 EXTRA\n"), [])
        self.assertEqual(self.parse(b"CQ1 R " + b"1" * 300 + b"\n"), [])
        self.assertEqual(self.parse(b"CQ1 R 25 42"), [])
        self.assertEqual(self.parse(b" 64 -1\n"), [1])
        self.assertEqual(self.windows[0].used_percent, 25)
        self.assertEqual(self.windows[0].reset_seconds, 42)
        self.assertEqual(self.windows[1].reset_seconds, -1)

    def test_task_frames_parse_and_bound_fields(self):
        self.assertEqual(self.parse(b"CQ1 T 2 3\n"), [5])
        self.assertEqual(self.snapshot.task_count, 2)
        self.assertEqual(self.snapshot.task_extra, 3)
        self.assertEqual(self.parse(b"CQ1 X 1 3600 W Waiting for approval\n"), [6])
        self.assertEqual(self.snapshot.tasks[1].index, 1)
        self.assertEqual(self.snapshot.tasks[1].elapsed_seconds, 3600)
        self.assertEqual(self.snapshot.tasks[1].state, b"W")
        self.assertEqual(self.snapshot.tasks[1].title, b"Waiting for approval")
        self.assertEqual(self.parse(b"CQ1 C D Chat title\n"), [7])
        self.assertEqual(self.snapshot.completion_status, b"D")
        self.assertEqual(self.snapshot.completion_title, b"Chat title")
        self.assertEqual(self.parse(b"CQ1 T -1 0\n"), [5])
        self.assertEqual(self.snapshot.task_count, -1)
        self.assertEqual(self.parse(b"CQ1 X -1 2 R invalid\n"), [])
        self.assertEqual(self.parse(b"CQ1 X 0 2147483647 R invalid\n"), [])
        self.assertEqual(self.parse(b"CQ1 C X title\n"), [])

    def run_session(self, *args, error=False, target_message=None, task_delay=0):
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        env = {**os.environ, "PATH": str(self.path) + os.pathsep + os.environ["PATH"],
               "CODEX_HOME": str(self.path), "TMPDIR": str(self.path), "FAKE_TASK_DELAY": str(task_delay)}
        if error:
            env["FAKE_QUOTA_ERROR"] = "1"
        with subprocess.Popen(
            [sys.executable, str(PACKAGE / "relay.py"), "--port", os.ttyname(slave), *args],
            env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        ) as process:
            try:
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    if not select.select([master], [], [], 0.2)[0]:
                        continue
                    for message in self.parse(os.read(master, 512)):
                        if message == 4:
                            os.write(master, relay.READY)
                        elif target_message is None or message == target_message:
                            return message
                self.fail("The relay did not send a valid frame.")
            finally:
                process.terminate()
                process.communicate(timeout=3)

    def test_codex_to_usb_to_firmware_parser(self):
        self.assertEqual(self.run_session(target_message=1), 1)
        self.assertEqual(self.windows[0].used_percent, 27)
        self.assertGreaterEqual(self.windows[0].reset_seconds, 119)
        self.assertEqual(self.windows[1].used_percent, 64)
        self.assertEqual(self.windows[1].reset_seconds, -1)
        self.assertEqual(self.lib.quota_remaining_percent(self.windows[0].used_percent), 73)
        self.assertEqual(self.lib.quota_remaining_percent(self.windows[1].used_percent), 36)

    def test_active_desktop_task_reaches_firmware_parser(self):
        self.assertEqual(self.run_session(target_message=5), 5)
        self.assertEqual(self.snapshot.task_count, 1)
        self.assertEqual(self.run_session(target_message=6), 6)
        self.assertEqual(self.snapshot.tasks[0].title, b"Codex task")
        self.assertGreaterEqual(self.snapshot.tasks[0].elapsed_seconds, 90)
        self.assertLess(self.snapshot.tasks[0].elapsed_seconds, 110)

    def test_slow_task_discovery_does_not_block_quota_delivery(self):
        self.assertEqual(self.run_session(target_message=1, task_delay=2.8), 1)
        self.assertEqual(self.snapshot.task_count, -1)

    def test_remaining_percent_keeps_missing_data_and_handles_limits(self):
        for used, remaining in ((-1, -1), (0, 100), (50, 50), (99, 1), (100, 0), (104, 0)):
            with self.subTest(used=used):
                self.assertEqual(self.lib.quota_remaining_percent(used), remaining)

    def test_demo_is_explicit_on_wire(self):
        self.assertEqual(self.run_session("--demo"), 2)
        self.assertEqual(self.windows[0].reset_seconds, 7320)

    def test_api_error_has_no_fake_reading(self):
        self.assertEqual(self.run_session(error=True), 3)
        self.assertEqual(self.windows[0].used_percent, -1)


if __name__ == "__main__":
    unittest.main()

