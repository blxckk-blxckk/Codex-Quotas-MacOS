from contextlib import closing
from datetime import datetime
import json
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest
from unittest.mock import patch

from task_monitor import (
    Completion,
    Task,
    TaskMonitor,
    clean_title,
    format_completion_frame,
    format_task_error_frame,
    format_task_frames,
)


class TaskMonitorTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve()
        self.now = time.time()
        self.thread_id = "00000000-0000-0000-0000-000000000001"
        date = datetime.fromtimestamp(self.now)
        directory = self.home / date.strftime("sessions/%Y/%m/%d")
        directory.mkdir(parents=True)
        self.path = directory / f"rollout-{date:%Y-%m-%dT%H-%M-%S}-{self.thread_id}.jsonl"
        self.meta = {"type": "session_meta", "payload": {"source": "vscode"}}
        self.append(self.meta)
        with closing(sqlite3.connect(self.home / "state_5.sqlite")) as db, db:
            db.execute("CREATE TABLE threads (id TEXT, name TEXT, title TEXT, first_user_message TEXT, preview TEXT)")
            db.execute("INSERT INTO threads VALUES (?, ?, ?, ?, ?)", (self.thread_id, "Desktop task", "Prompt", "Prompt", "Preview"))
        self.monitor = TaskMonitor(self.home, share_titles=True)
        self.writers = {self.path}
        writer_patch = patch("task_monitor.open_rollouts", side_effect=lambda _: self.writers.copy())
        writer_patch.start()
        self.addCleanup(writer_patch.stop)

    def append(self, record):
        with self.path.open("a") as file:
            file.write(json.dumps(record) + "\n")

    def emit(self, kind, turn="turn", **payload):
        timestamp = datetime.now().astimezone().isoformat()
        self.append({"type": "event_msg", "timestamp": timestamp,
                     "payload": {"type": kind, "turn_id": turn, **payload}})

    def test_default_keeps_active_and_completion_titles_generic(self):
        self.monitor = TaskMonitor(self.home)
        self.emit("task_started", started_at=self.now - 1)
        with patch("task_monitor.sqlite3.connect", side_effect=AssertionError("opened title database")):
            self.assertEqual(self.monitor.sample(self.now)[0].title, "Codex task")
            self.emit("task_complete")
            self.monitor.sample(time.time())
        self.assertEqual(self.monitor.finished.pop()[1], Completion("D", "Codex task"))

    def test_active_turn_picks_up_saved_rename_without_using_prompt(self):
        self.emit("task_started", started_at=self.now - 1)
        self.assertEqual(self.monitor.sample(self.now)[0].title, "Desktop task")
        with closing(sqlite3.connect(self.home / "state_5.sqlite")) as db, db:
            db.execute("UPDATE threads SET name = 'Renamed chat' WHERE id = ?", (self.thread_id,))
        self.assertEqual(self.monitor.sample(self.now + 11)[0].title, "Renamed chat")
        with closing(sqlite3.connect(self.home / "state_5.sqlite")) as db, db:
            db.execute("UPDATE threads SET name = NULL WHERE id = ?", (self.thread_id,))
        self.assertEqual(self.monitor.sample(self.now + 22)[0].title, "Codex task")

    def test_attaches_to_active_desktop_turn_and_reads_only_new_records(self):
        self.emit("task_started", started_at=self.now - 90)
        self.append({"type": "response_item", "payload": {"text": "x" * 180_000}})
        self.assertEqual(self.monitor.sample(self.now), [Task(self.thread_id, "Desktop task", 90)])
        state = self.monitor.rollouts[self.path]
        self.assertEqual(state.offset, self.path.stat().st_size)
        self.assertEqual(self.monitor.sample(self.now + 2)[0].elapsed_seconds, 92)

    def test_missing_source_timestamp_stays_unknown(self):
        self.append({"type": "event_msg", "payload": {"type": "task_started", "turn_id": "turn"}})
        self.assertEqual(self.monitor.sample(self.now)[0].elapsed_seconds, -1)

    def test_partial_terminal_record_and_mismatched_turn_do_not_clear_live_turn(self):
        self.emit("task_started", started_at=self.now - 10)
        self.monitor.sample(self.now)
        self.emit("task_complete", turn="previous", error=None)
        with self.path.open("a") as file:
            file.write('{"type":"event_msg","payload":{"type":"turn_aborted",')
        self.assertEqual(len(self.monitor.sample(self.now)), 1)
        with self.path.open("a") as file:
            file.write('"turn_id":"turn"}}\n')
        self.assertEqual(self.monitor.sample(self.now), [])
        self.assertEqual([completion for _, completion in self.monitor.finished],
                         [Completion("S", "Desktop task")])

    def test_done_and_failed_after_writer_closes_without_duplicates(self):
        for index, (error, status) in enumerate(((None, "D"), ({"message": "Failed"}, "F"))):
            turn = f"turn-{index}"
            self.writers.add(self.path)
            self.emit("task_started", turn, started_at=self.now - 1)
            self.assertEqual(len(self.monitor.sample(self.now)), 1)
            self.emit("task_complete", turn, error=error)
            self.writers.clear()
            self.assertEqual(self.monitor.sample(time.time()), [])
            self.assertEqual(self.monitor.finished.pop()[1], Completion(status, "Desktop task"))
            self.monitor.sample(time.time())
            self.assertFalse(self.monitor.finished)

    def test_multiple_short_turns_between_samples_are_delivered_once(self):
        self.writers.clear()
        for turn in ("one", "two", "three"):
            self.emit("task_started", turn)
            self.emit("task_complete", turn)
        self.assertEqual(self.monitor.sample(), [])
        self.assertEqual(len(self.monitor.finished), 3)
        self.monitor.finished.clear()
        self.emit("task_complete", "two")
        self.assertEqual(self.monitor.sample(), [])
        self.assertFalse(self.monitor.finished)

    def test_exited_writer_without_terminal_event_disappears_without_invented_status(self):
        self.emit("task_started", started_at=self.now - 10)
        self.assertEqual(len(self.monitor.sample(self.now)), 1)
        self.writers.clear()
        self.assertEqual(self.monitor.sample(time.time()), [])
        self.assertFalse(self.monitor.finished)

    def test_subagent_sessions_do_not_count(self):
        self.meta["payload"]["source"] = {"subagent": "review"}
        self.path.write_text(json.dumps(self.meta) + "\n")
        self.emit("task_started", started_at=self.now - 10)
        self.assertEqual(self.monitor.sample(self.now), [])

    def test_frames_are_ascii_bounded_and_distinguish_unavailable_from_idle(self):
        frames = format_task_frames([
            Task("1", "Cafe\nChat", 62),
            Task("2", "Approval", -1, waiting=True),
            Task("3", "Hidden", 10),
        ], age=2)
        self.assertEqual(frames[0], b"CQ1 T 2 1\n")
        self.assertEqual(frames[1], b"CQ1 X 0 64 R Cafe Chat\n")
        self.assertEqual(frames[2], b"CQ1 X 1 -1 W Approval\n")
        self.assertEqual(format_task_error_frame(), b"CQ1 T -1 0\n")
        self.assertEqual(format_completion_frame(Completion("D", "Done")), b"CQ1 C D Done\n")
        self.assertEqual(clean_title("\n\x00"), "Codex task")


if __name__ == "__main__":
    unittest.main()
