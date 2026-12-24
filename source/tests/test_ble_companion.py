import asyncio
from collections import deque
import ctypes
import os
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from ble_companion import Delivery, Replies, dashboard, discover, remember, remembered, resolve_device, send_bytes
from relay import CompletionPlayback, exclusive_lock
from task_monitor import Completion, TaskMonitor
from test_relay import QuotaParser, QuotaSnapshot


ROOT = Path(__file__).resolve().parents[2]


class FirmwareProtocolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        lib = Path(folder.name) / "ble_parser.dylib"
        subprocess.run(
            ["cc", "-shared", "-fPIC", "-Wall", "-Wextra", "-Werror",
             str(ROOT / "source/flipper/quota_protocol.c"),
             str(ROOT / "source/flipper_ble/ble_protocol.c"), "-o", str(lib)],
            check=True,
        )
        cls.feed = ctypes.CDLL(str(lib)).ble_protocol_feed
        cls.feed.argtypes = [
            ctypes.POINTER(QuotaParser), ctypes.c_uint8, ctypes.POINTER(QuotaSnapshot),
            ctypes.POINTER(ctypes.c_char),
        ]
        cls.feed.restype = ctypes.c_int

    def test_fragmented_completion_and_recovery(self):
        parser, snapshot = QuotaParser(), QuotaSnapshot()
        event = ctypes.create_string_buffer(13)

        def feed_chunks(*chunks):
            accepted = []
            for chunk in chunks:
                for byte in chunk:
                    result = self.feed(parser, byte, snapshot, event)
                    if result:
                        accepted.append((result, event.value))
            return accepted

        self.assertEqual(feed_chunks(b"CQB C a1f", b"bb383dca2 F local test"), [])
        self.assertEqual(feed_chunks(b"\n"), [(7, b"a1fbb383dca2")])
        self.assertEqual(snapshot.completion_status, b"F")
        self.assertEqual(snapshot.completion_title, b"local test")
        self.assertEqual(feed_chunks(b"CQ1 C D unwrapped\n", b"CQB C a1{bb383dca2 D bad\n"), [])
        self.assertEqual(feed_chunks(b"A" * 240, b"\nCQ1?", b"\n"), [(4, b"")])


class CompanionTests(unittest.IsolatedAsyncioTestCase):
    async def test_cached_timeout_falls_back_to_scanning(self):
        with (patch("ble_companion.saved_peripheral", AsyncMock(side_effect=TimeoutError)),
              patch("ble_companion.discover", AsyncMock(return_value="device")) as scan):
            self.assertEqual(await resolve_device("id", "name", lambda _: None), "device")
            scan.assert_awaited_once_with(timeout=7, address="id")

    async def test_scan_first_falls_back_to_saved_peripheral(self):
        with (patch("ble_companion.saved_peripheral", AsyncMock(return_value="device")) as saved,
              patch("ble_companion.discover", AsyncMock(return_value=None))):
            self.assertEqual(await resolve_device("id", "name", lambda _: None, True), "device")
            saved.assert_awaited_once_with("id", "name")

    async def test_discovery_accepts_app_name_without_service_and_identity_without_name(self):
        device = SimpleNamespace(address="ABC", name="CQ-Test")
        adv = SimpleNamespace(local_name=None, service_uuids=[])
        stock = SimpleNamespace(address="DEF", name="Flipper")
        scanner = SimpleNamespace(
            discover=AsyncMock(return_value={"ABC": (device, adv), "DEF": (stock, adv)}),
        )

        async def find(predicate, timeout):
            self.assertFalse(predicate(stock, adv))
            self.assertTrue(predicate(SimpleNamespace(address="abc", name=None), adv))
            return device

        scanner.find_device_by_filter = find
        with patch.dict(sys.modules, {"bleak": SimpleNamespace(BleakScanner=scanner)}):
            self.assertEqual(await discover(), [("ABC", "CQ-Test")])
            self.assertIs(await discover(address="ABC"), device)

    def test_lock_excludes_second_instance_and_recovers_after_forced_exit(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "companion.lock"
            script = (
                "from pathlib import Path; import time; from relay import CompletionPlayback, exclusive_lock; "
                f"lock=exclusive_lock(Path({str(path)!r})); "
                "print('locked', flush=True); time.sleep(60)"
            )
            env = dict(os.environ)
            env["PYTHONPATH"] = str(ROOT)
            process = subprocess.Popen(
                [sys.executable, "-c", script],
                env=env, stdout=subprocess.PIPE, text=True,
            )
            try:
                self.assertEqual(process.stdout.readline().strip(), "locked")
                self.assertIsNone(exclusive_lock(path))
                process.send_signal(signal.SIGKILL)
                process.wait(timeout=5)
                recovered = exclusive_lock(path)
                self.assertIsNotNone(recovered)
                recovered.close()
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()
                process.stdout.close()

    async def test_write_splits_into_acknowledged_writes(self):
        writes = []

        class Client:
            async def write_gatt_char(self, _, data, response):
                self.assert_response = response
                writes.append((bytes(data), response))

        payload = b"X" * 44
        await send_bytes(Client(), payload)
        self.assertEqual(writes, [(b"X" * 20, True), (b"X" * 20, True), (b"X" * 4, True)])

    async def test_replies_bound_and_match_pending_ack(self):
        replies = Replies()
        replies.awaiting = b"00aabbccdd11"
        replies.receive(None, b"X" * 65 + b"CQ1 READY\nCQ1")
        self.assertFalse(replies.ready.is_set())
        replies.receive(None, b" READY\nCQB A 00aabbccdd12\n")
        self.assertTrue(replies.ready.is_set())
        self.assertFalse(replies.ack.is_set())
        replies.receive(None, b"CQB A 00aabb")
        replies.receive(None, b"ccdd11\n")
        self.assertTrue(replies.ack.is_set())

    async def test_retry_keeps_identity_until_ack_then_consumes_event(self):
        delivery = Delivery()
        playback = CompletionPlayback()
        playback.collect(deque([(10, Completion("D", "An alias"))]), 10)
        replies = Replies()
        writes = bytearray()

        class Client:
            async def write_gatt_char(self, _, data, response):
                writes.extend(data)

        await delivery.step(Client(), replies, playback, 10)
        original = writes.splitlines()[0]
        with self.assertRaises(TimeoutError):
            await delivery.step(Client(), replies, playback, 13)
        delivery.sent_at = None  # New connection with a fresh reply parser.
        replies = Replies()
        await delivery.step(Client(), replies, playback, 14)
        self.assertEqual(writes.splitlines(), [original, original])
        replies.receive(None, b"CQB A " + original.split()[2] + b"\n")
        await delivery.step(Client(), replies, playback, 15)
        self.assertIsNone(delivery.pending)
        self.assertFalse(playback.ready)

    async def test_dashboard_delivers_burst_and_reports_quota_state_independently(self):
        now = 100
        writes = []
        statuses = []
        updates = SimpleNamespace(
            quota=(now, ((-1, -1), (-1, -1))),
            tasks=(now, None),
            completions=deque((now, Completion("D", f"Task {index}")) for index in range(10)),
            playback=CompletionPlayback(),
        )

        class Disconnect:
            def is_set(self):
                return now >= 160

            async def wait(self):
                nonlocal now
                now += 1
                if now == 102:
                    updates.quota = (now, ((5, 100), (-1, -1)))
                if now == 104:
                    updates.quota = (now, None)

        class Client:
            read_gatt_char = AsyncMock()

            async def start_notify(self, _, callback):
                self.reply = callback
                self.buffer = bytearray()

            async def write_gatt_char(self, _, data, response):
                self.buffer.extend(data)
                if not data.endswith(b"\n"):
                    return
                for frame in self.buffer.splitlines():
                    writes.append((now, bytes(frame)))
                    if frame == b"CQ1?":
                        self.reply(None, b"CQ1 READY\n")
                    elif frame.startswith(b"CQB C"):
                        self.reply(None, b"CQB A " + frame.split()[2] + b"\n")
                self.buffer.clear()

        clock = SimpleNamespace(monotonic=lambda: now, time=lambda: now)
        with patch("ble_companion.time", clock):
            await dashboard(Client(), Disconnect(), updates, Delivery(), statuses.append, lambda: None)
        self.assertEqual(statuses[1:], [
            "Quotas unavailable · authenticated Bluetooth",
            "Live · authenticated Bluetooth",
            "Stale · authenticated Bluetooth",
        ])
        events = [(sent, frame) for sent, frame in writes if frame.startswith(b"CQB C ")]
        self.assertEqual([frame.split(b" ", 4)[-1] for _, frame in events],
                         [f"Task {index}".encode() for index in range(10)])
        self.assertGreater(events[-1][0] - events[0][0], 25)
        self.assertIn((102, b"CQ1 R 5 100 -1 -1"), writes)
        self.assertIn((104, b"CQ1 E"), writes)
        self.assertIn((100, b"CQ1 T -1 0"), writes)

    def test_device_preferences_contain_only_device_selection(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "device.json"
            address = "00000000-0000-0000-0000-000000000001"
            remember(address, path)
            self.assertEqual(remembered(path), (address, "Paired Flipper"))
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_bluetooth_labels_exclude_prompt_and_preview(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict("os.environ", CODEX_HOME=folder):
            db = sqlite3.connect(Path(folder) / "state_5.sqlite")
            db.execute("CREATE TABLE threads (id, name, first_user_message, preview)")
            db.executemany("INSERT INTO threads VALUES (?, ?, ?, ?)", [
                ("a", "Release checks", "A private message", "A private preview"),
                ("b", "A private message", "A private message", "A private preview"),
                ("c", None, "Another message", "A preview"),
            ])
            db.commit()
            db.close()
            self.assertEqual(TaskMonitor().title("a"), "Codex task")
            monitor = TaskMonitor(share_titles=True)
            self.assertEqual(monitor.title("a"), "Release checks")
            self.assertEqual(monitor.title("b"), "Codex task")
            self.assertEqual(monitor.title("c"), "Codex task")
