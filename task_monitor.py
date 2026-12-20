"""Read active Codex turns from existing local rollout files."""

from collections import deque
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta
import json
import math
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import time
import unicodedata

VISIBLE_TASKS = 2
MAX_TITLE = 48
MAX_ELAPSED_SECONDS = 31_536_000
READ_BLOCK = 64 * 1024


@dataclass(frozen=True)
class Task:
    thread_id: str
    title: str
    elapsed_seconds: int
    waiting: bool = False


@dataclass(frozen=True)
class Completion:
    status: str
    title: str


@dataclass
class Rollout:
    identity: tuple
    offset: int = 0
    turn_id: str | None = None
    started_at: float | None = None
    title: str = "Codex task"
    internal: bool = False
    finished_turn_id: str | None = None


def clean_title(value):
    """Make a short, single-line ASCII title safe for the CQ1 serial protocol."""
    if not isinstance(value, str):
        return "Codex task"
    value = unicodedata.normalize("NFKD", value)
    value = value.encode("ascii", "ignore").decode("ascii")
    value = " ".join("".join(ch if 32 <= ord(ch) <= 126 else " " for ch in value).split())
    return value[:MAX_TITLE].strip() or "Codex task"


def timestamp(value):
    if type(value) in (int, float) and math.isfinite(value) and value > 0:
        return value
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if parsed.tzinfo is not None:
                return parsed.timestamp()
        except (ValueError, OverflowError, OSError):
            pass
    return None


def event(line):
    try:
        record = json.loads(line)
    except (ValueError, RecursionError):
        return None, {}, None
    if isinstance(record, dict) and isinstance(record.get("payload"), dict):
        return record.get("type"), record["payload"], record.get("timestamp")
    return None, {}, None


def is_rollout(path):
    return path.name.startswith("rollout-") and path.suffix == ".jsonl"


def lifecycle_start(stream):
    """Find the last lifecycle event without reading the entire existing rollout."""
    end = stream.seek(0, os.SEEK_END)
    prefix = b""
    while end > 0:
        start = max(0, end - READ_BLOCK)
        stream.seek(start)
        offset = end + len(prefix)
        lines = (stream.read(end - start) + prefix).split(b"\n")
        prefix = lines[0]
        for line in reversed(lines[1:]):
            offset -= len(line) + 1
            if b'"task_started"' in line or b'"task_complete"' in line or b'"turn_aborted"' in line:
                kind, payload, _ = event(line)
                if kind == "event_msg" and payload.get("type") in (
                    "task_started", "task_complete", "turn_aborted"
                ):
                    return offset + 1
        end = start
    return 0


def open_rollouts(sessions):
    """Find local Codex writers using OS file descriptors, without touching locks."""
    executable = shutil.which("lsof") or "/usr/sbin/lsof"
    result = subprocess.run(
        [executable, "-nP", "-a", "-u", str(os.getuid()), "-c", "codex", "-Ffan"],
        capture_output=True, text=True, errors="replace", timeout=3, check=False,
    )
    if result.returncode not in (0, 1) or result.stderr.strip():
        raise OSError("Could not inspect local Codex session writers.")
    writable = False
    paths = set()
    for field in result.stdout.splitlines():
        if field.startswith(("p", "f")):
            writable = False
        elif field in ("aw", "au"):
            writable = True
        elif field.startswith("n") and writable:
            path = Path(field[1:])
            if is_rollout(path):
                path = path.resolve()
                if sessions in path.parents:
                    paths.add(path)
    return paths


class TaskMonitor:
    def __init__(self, home=None, *, share_titles=False):
        self.home = Path(home or os.environ.get("CODEX_HOME") or Path.home() / ".codex").resolve()
        self.share_titles = share_titles
        self.sessions = self.home / "sessions"
        self.rollouts = {}
        self.started = time.time()
        # Remember files that finished recently, so a closed writer is read once.
        self.recent = {}
        self.writers = set()
        self.finished = deque(maxlen=32)

    def title(self, thread_id):
        if not self.share_titles:
            return "Codex task"
        try:
            uri = (self.home / "state_5.sqlite").as_uri() + "?mode=ro"
            with closing(sqlite3.connect(uri, uri=True, timeout=0.15)) as db:
                columns = {column[1] for column in db.execute("PRAGMA table_info(threads)")}
                if not {"name", "first_user_message", "preview"} <= columns:
                    return "Codex task"
                title_column = ", title" if "title" in columns else ""
                row = db.execute(
                    "SELECT name, first_user_message, preview" + title_column + " FROM threads WHERE id = ?",
                    (thread_id,),
                ).fetchone()
            if row and row[0]:
                name = clean_title(row[0])
                if name not in {clean_title(text) for text in row[1:]}:
                    return name
        except sqlite3.Error:
            pass
        return "Codex task"

    def recent_rollouts(self, now):
        # Include recent files from short-lived CLI processes that closed between samples.
        for day in (datetime.fromtimestamp(now), datetime.fromtimestamp(now) - timedelta(days=1)):
            folder = self.sessions / day.strftime("%Y/%m/%d")
            for path in folder.glob("rollout-*.jsonl"):
                try:
                    stamp = path.stat().st_mtime_ns
                except FileNotFoundError:
                    continue
                if stamp / 1e9 >= max(self.started, now - 30) and self.recent.get(path) != stamp:
                    self.recent[path] = stamp
                    yield path
        self.recent = {path: stamp for path, stamp in self.recent.items() if stamp / 1e9 >= now - 30}

    def read_rollout(self, path, thread_id):
        with path.open("rb") as stream:
            info = os.fstat(stream.fileno())
            identity = (info.st_dev, info.st_ino)
            state = self.rollouts.get(path)
            if state is None or state.identity != identity or state.offset > info.st_size:
                kind, meta, _ = event(stream.readline())
                if kind != "session_meta":
                    return None
                state = Rollout(
                    identity, offset=lifecycle_start(stream),
                    internal=isinstance(meta.get("source"), dict) and "subagent" in meta["source"],
                )
                self.rollouts[path] = state
            if state.internal:
                return state
            stream.seek(state.offset)
            while stream.tell() < info.st_size:
                line = stream.readline(info.st_size - stream.tell())
                if not line.endswith(b"\n"):
                    break
                state.offset = stream.tell()
                if b'"task_started"' not in line and b'"task_complete"' not in line and b'"turn_aborted"' not in line:
                    continue
                kind, payload, recorded_at = event(line)
                turn_id = payload.get("turn_id")
                if kind != "event_msg" or not isinstance(turn_id, str):
                    continue
                action = payload.get("type")
                if action == "task_started":
                    # The envelope timestamp is also produced by Codex at the start event.
                    state.started_at = timestamp(payload.get("started_at")) or timestamp(recorded_at)
                    if state.turn_id != turn_id:
                        state.title = self.title(thread_id)
                    state.turn_id = turn_id
                elif action in ("task_complete", "turn_aborted"):
                    # An event for a different turn cannot finish the running turn.
                    if state.turn_id is not None and state.turn_id != turn_id:
                        continue
                    ended_at = timestamp(recorded_at) or timestamp(payload.get("completed_at"))
                    if state.finished_turn_id != turn_id and (
                        state.turn_id == turn_id or (ended_at is not None and ended_at >= self.started)
                    ):
                        if state.title == "Codex task":
                            state.title = self.title(thread_id)
                        code = "S" if action == "turn_aborted" else ("F" if payload.get("error") else "D")
                        self.finished.append((time.monotonic(), Completion(code, state.title)))
                    state.finished_turn_id = turn_id
                    state.turn_id = None
                    state.started_at = None
            return state

    def sample(self, now=None):
        now = time.time() if now is None else now
        writers = open_rollouts(self.sessions)
        paths = writers | self.writers | set(self.recent_rollouts(now))
        active = []
        for path in paths:
            thread_id = path.stem[-36:]
            try:
                state = self.read_rollout(path, thread_id)
            except FileNotFoundError:
                state = None
            if path in writers and state is not None and state.turn_id is not None and not state.internal:
                if state.title == "Codex task":
                    state.title = self.title(thread_id)
                elapsed = -1
                if state.started_at is not None and 0 <= now - state.started_at <= MAX_ELAPSED_SECONDS:
                    elapsed = int(now - state.started_at)
                active.append((state.started_at or 0, Task(thread_id, state.title, elapsed)))
        self.writers = writers
        self.rollouts = {path: state for path, state in self.rollouts.items()
                         if path in writers or path in self.recent}
        return [task for _, task in sorted(active, key=lambda item: (-item[0], item[1].thread_id))]


def format_task_frames(tasks, age=0):
    """Encode a CQ1 task snapshot. Legacy firmware safely ignores these frame types."""
    visible = tasks[:VISIBLE_TASKS]
    extra = min(99, max(0, len(tasks) - len(visible)))
    frames = [f"CQ1 T {len(visible)} {extra}\n"]
    for index, task in enumerate(visible):
        elapsed = task.elapsed_seconds + age if task.elapsed_seconds >= 0 else -1
        if elapsed < 0 or elapsed > MAX_ELAPSED_SECONDS:
            elapsed = -1
        state = "W" if task.waiting else "R"
        frames.append(f"CQ1 X {index} {elapsed} {state} {clean_title(task.title)}\n")
    return [frame.encode("ascii") for frame in frames]


def format_task_error_frame():
    """Mark task discovery unavailable without confusing it with zero active tasks."""
    return b"CQ1 T -1 0\n"


def format_completion_frame(completion):
    return f"CQ1 C {completion.status} {clean_title(completion.title)}\n".encode("ascii")
