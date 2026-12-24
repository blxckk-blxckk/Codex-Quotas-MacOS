#!/usr/bin/env python3
"""USB relay for the Flipper Codex Quotas application."""

import argparse
from collections import deque
import errno
import fcntl
import json
import math
from functools import partial
from pathlib import Path
from queue import Empty, Queue
import shutil
import subprocess
import os
import sys
from threading import Event, Thread
import tempfile
import time

from task_monitor import (
    COMPLETION_MAX_AGE,
    VISIBLE_TASKS,
    TaskMonitor,
    format_completion_frame,
    format_task_error_frame,
    format_task_frames,
)

POLL_SECONDS = 15
TASK_POLL_SECONDS = 2
TASK_HEARTBEAT = 6
QUOTA_TTL = 45
ANIMATION_INTERVAL = 4.2
MAX_RESET_SECONDS = 864_000
WINDOWS = (300, 10_080)
PROBE = b"CQ1?\n"
READY = b"CQ1 READY\n"
ERROR_FRAME = b"CQ1 E\n"


class SourceError(Exception):
    """The local server did not provide a usable response."""


class Codex:
    def __init__(self, executable):
        self.process = subprocess.Popen(
            [executable, "app-server", "--listen", "stdio://"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        self.responses = Queue()
        self.request_id = 0
        self.reader = Thread(target=self._read_responses, daemon=True)
        self.reader.start()
        try:
            self.request("initialize", {
                "clientInfo": {"name": "flipper_codex_quotas", "version": "1.6.0-rc.4"},
            })
            self._send({"method": "initialized", "params": {}})
        except BaseException:
            self.close()
            raise

    def _read_responses(self):
        try:
            for line in self.process.stdout:
                try:
                    message = json.loads(line)
                except ValueError:
                    continue
                if isinstance(message, dict) and type(message.get("id")) is int:
                    self.responses.put(message)
        finally:
            self.responses.put(None)

    def _send(self, message):
        try:
            self.process.stdin.write(json.dumps(message, separators=(",", ":")) + "\n")
            self.process.stdin.flush()
        except OSError as error:
            raise SourceError("The local Codex server stopped.") from error

    def request(self, method, params=None):
        self.request_id += 1
        message = {"id": self.request_id, "method": method}
        if params is not None:
            message["params"] = params
        self._send(message)
        deadline = time.monotonic() + 12
        while True:
            try:
                response = self.responses.get(timeout=max(0, deadline - time.monotonic()))
            except Empty as error:
                raise SourceError("Codex response timed out.") from error
            if response is None:
                raise SourceError("The local Codex server stopped.")
            if response.get("id") != self.request_id:
                continue
            if "error" in response or "result" not in response:
                if method == "account/rateLimits/read":
                    raise SourceError(
                        "Codex did not return quota data. Check your internet connection "
                        "and run `codex login status`."
                    )
                raise SourceError(f"Codex app-server rejected {method}.")
            return response["result"]

    def close(self):
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        self.reader.join(timeout=2)
        try:
            self.process.stdin.close()
        except OSError:
            pass
        self.process.stdout.close()


def extract_windows(result, now):
    if not isinstance(result, dict):
        raise SourceError("Could not read the quota response. Check your Codex CLI version.")

    by_id = result.get("rateLimitsByLimitId")
    quota = by_id.get("codex") if isinstance(by_id, dict) else None
    if not isinstance(quota, dict):
        legacy = result.get("rateLimits")
        if isinstance(legacy, dict) and legacy.get("limitId") in (None, "codex"):
            quota = legacy
    windows = {duration: (-1, -1) for duration in WINDOWS}
    if not isinstance(quota, dict):
        return tuple(windows.values())

    for slot in ("primary", "secondary"):
        record = quota.get(slot)
        if not isinstance(record, dict):
            continue
        duration = record.get("windowDurationMins")
        used = record.get("usedPercent")
        if type(duration) is not int or duration not in windows:
            continue
        if type(used) is not int or not 0 <= used <= 999:
            continue

        timestamp = record.get("resetsAt")
        remaining = -1
        if type(timestamp) is int and 0 < timestamp <= 253_402_300_799:
            seconds = max(0, math.ceil(timestamp - now))
            if seconds <= MAX_RESET_SECONDS:
                remaining = seconds
        windows[duration] = (used, remaining)
    return tuple(windows.values())


def read_windows(source):
    result = source.request("account/rateLimits/read")
    return extract_windows(result, time.time())


def format_frame(windows, demo=False):
    kind = "D" if demo else "R"
    fields = " ".join(str(value) for window in windows for value in window)
    return f"CQ1 {kind} {fields}\n".encode("ascii")


def describe_usage(used):
    if used < 0:
        return "quota unavailable"
    return f"{max(0, 100 - used)}% remaining · {used}% used"


def flipper_ports(tty_root=Path("/sys/class/tty")):
    """Detect Flipper USB serial interfaces on macOS."""
    if sys.platform == "darwin":
        try:
            from serial.tools import list_ports
        except ImportError:
            return {}
        ports = {}
        for port in list_ports.comports():
            # macOS exposes call-out devices as /dev/cu.*; these avoid waiting
            # for a carrier signal and are the appropriate serial endpoints.
            if not port.device.startswith("/dev/cu."):
                continue
            if (port.vid, port.pid) != (0x0483, 0x5740):
                continue
            identity = " ".join(filter(None, (
                port.manufacturer, port.product, port.serial_number, port.interface,
            )))
            if "flipper" not in identity.lower() and not (
                port.serial_number and port.serial_number.lower().startswith("flip_")
            ):
                continue
            # The Flipper may expose multiple CDC interfaces on macOS. Return
            # all matching candidates; the existing CQ1 handshake selects data.
            ports[port.device] = port.interface or ""
        return ports

    ports = {}
    for tty in sorted(tty_root.glob("ttyACM*")):
        try:
            interface = (tty / "device").resolve(strict=True)
            device = interface.parent
            if (device / "idVendor").read_text().strip().lower() != "0483":
                continue
            if (device / "idProduct").read_text().strip().lower() != "5740":
                continue
            manufacturer = device / "manufacturer"
            serial = device / "serial"
            if not (
                (manufacturer.exists() and "Flipper Devices" in manufacturer.read_text())
                or (serial.exists() and serial.read_text().strip().startswith("flip_"))
            ):
                continue
            number = int((interface / "bInterfaceNumber").read_text(), 16)
            ports[f"/dev/{tty.name}"] = number
        except (OSError, ValueError):
            # A device can disappear while ports are being enumerated.
            continue
    return ports


def handshake(link):
    link.reset_input_buffer()
    for _ in range(3):
        link.write(PROBE)
        if link.read_until(READY, size=64).endswith(READY):
            return True
    return False


class Updates:
    """Keep fresh results in memory while the display link is disconnected."""

    def __init__(self, executable, demo, monitor_factory=TaskMonitor):
        self.monitor_factory = monitor_factory
        self.quota = None
        self.tasks = None
        self.completions = deque(maxlen=16)
        self.playback = CompletionPlayback()
        self.stop = Event()
        self.workers = [Thread(target=self.poll_quota, args=(executable, demo), daemon=True)]
        if not demo:
            self.workers.append(Thread(target=self.poll_tasks, daemon=True))

    def __enter__(self):
        return self

    def start(self):
        for worker in self.workers:
            if worker.ident is None:
                worker.start()

    def __exit__(self, *_):
        self.stop.set()
        for worker in self.workers:
            if worker.ident is not None:
                worker.join(timeout=3)

    def poll_quota(self, executable, demo):
        source = None
        started = time.monotonic()
        last_message = None
        interval = 5 if demo else POLL_SECONDS
        try:
            while not self.stop.is_set():
                cycle = time.monotonic()
                try:
                    if demo:
                        age = int(cycle - started)
                        windows = ((min(100, 27 + age // 15), max(0, 7320 - age)),
                                   (64, max(0, 192300 - age)))
                    else:
                        if source is None:
                            source = Codex(executable)
                        windows = read_windows(source)
                    five_hours, weekly = (describe_usage(used) for used, _ in windows)
                    message = f"5 h [{five_hours}] | 7 days [{weekly}]"
                except (SourceError, OSError) as error:
                    windows = None
                    message = f"Codex · {error}"
                    if source is not None:
                        source.close()
                        source = None
                self.quota = (time.monotonic(), windows)
                if message != last_message:
                    print(message, flush=True)
                    last_message = message
                self.stop.wait(max(0, cycle + interval - time.monotonic()))
        finally:
            if source is not None:
                source.close()

    def poll_tasks(self):
        monitor = self.monitor_factory()
        last_error = None
        while not self.stop.is_set():
            try:
                tasks = monitor.sample()
                self.tasks = (monitor.sampled_at, tasks)
                self.completions.extend(monitor.finished)
                monitor.finished.clear()
                if last_error is not None:
                    print("Codex task tracking resumed.", flush=True)
                last_error = None
            except (OSError, subprocess.TimeoutExpired) as error:
                self.tasks = (time.monotonic(), None)
                if str(error) != last_error:
                    print(f"Codex tasks · {error}", flush=True)
                    last_error = str(error)
            self.stop.wait(TASK_POLL_SECONDS)


class TaskFrames:
    """Send changed rows immediately and keep the Flipper's local clock synced."""

    def __init__(self):
        self.signature = object()
        self.sent_at = float("-inf")

    def frames(self, update, now):
        if update is None:
            return ()
        if update[1] is None or now - update[0] > 15:
            if self.signature is None:
                return ()
            self.signature = None
            return (format_task_error_frame(),)

        sampled, tasks = update
        visible = tasks[:VISIBLE_TASKS]
        signature = (
            min(len(tasks), VISIBLE_TASKS + 99),
            tuple((t.thread_id, t.title, t.waiting, t.elapsed_seconds >= 0) for t in visible),
        )
        if signature == self.signature and now - self.sent_at < TASK_HEARTBEAT:
            return ()
        self.signature = signature
        self.sent_at = now
        return format_task_frames(tasks, max(0, int(now - sampled)))


class QuotaFrames:
    """Deliver fresh readings and report transport state independently of tasks."""

    def __init__(self):
        self.last_update = None
        self.status = None
        self.has_reading = False

    def frame(self, update, now, demo=False):
        if update is None:
            return None
        sampled, windows = update
        valid = windows is not None and any(used >= 0 for used, _ in windows)
        fresh = valid and now - sampled <= QUOTA_TTL
        status = "Live" if fresh else ("Stale" if self.has_reading else "Quotas unavailable")
        if update is self.last_update and status == self.status:
            return None
        self.last_update = update
        self.status = status
        if not fresh:
            return ERROR_FRAME
        self.has_reading = True
        age = max(0, int(now - sampled))
        return format_frame(tuple(
            (used, max(0, reset - age) if reset >= 0 else -1)
            for used, reset in windows
        ), demo)


class CompletionPlayback:
    """Admit fresh events while connected, then pace them independently of age."""

    def __init__(self):
        self.ready = deque(maxlen=16)
        self.last_contact = None
        self.next_event = 0.0

    def collect(self, incoming, now):
        if self.last_contact is not None and now - self.last_contact > COMPLETION_MAX_AGE:
            self.ready.clear()
        self.last_contact = now
        # The polling thread only appends. popleft remains safe if it appends concurrently.
        while incoming:
            ended, completion = incoming.popleft()
            if now - ended <= COMPLETION_MAX_AGE:
                self.ready.append(completion)

    def take(self, now):
        if self.ready and now >= self.next_event:
            self.next_event = now + ANIMATION_INTERVAL
            return self.ready.popleft()
        return None


def session(link, updates, demo):
    quota_frames = QuotaFrames()
    task_frames = TaskFrames()
    while True:
        now = time.monotonic()
        if frame := quota_frames.frame(updates.quota, now, demo):
            link.write(frame)
        for frame in task_frames.frames(updates.tasks, now):
            link.write(frame)
        updates.playback.collect(updates.completions, now)
        if completion := updates.playback.take(now):
            # USB has no acknowledgement. Do not replay a write with an unknown outcome.
            link.write(format_completion_frame(completion))
        # A read with a timeout detects USB removal and bounds delivery latency.
        link.read(64)


def run_usb(executable, demo, explicit_port, share_titles=False):
    try:
        import serial
    except ImportError as error:
        raise SourceError("Install pyserial with `python -m pip install -r requirements.txt`.") from error

    last_problem = None

    def report(message):
        nonlocal last_problem
        if message != last_problem:
            print(f"USB · {message}", flush=True)
            last_problem = message

    with Updates(executable, demo, monitor_factory=partial(TaskMonitor, share_titles=share_titles)) as updates:
        while True:
            detected = {} if explicit_port else flipper_ports()
            if explicit_port:
                ports = [explicit_port]
            elif sys.platform == "darwin":
                ports = sorted(detected)
            else:
                ports = [path for path, number in detected.items() if number == 2]
            if not ports:
                if detected:
                    report("Flipper found, but no data port. Close qFlipper and open Codex Quotas on the Flipper.")
                else:
                    report("No Flipper found. Check the USB data cable.")
            for path in ports:
                try:
                    if explicit_port is None and not Path(path).exists():
                        report("Flipper found. Waiting for the serial port.")
                        continue
                    with serial.Serial(
                        path, 115200, timeout=0.7, write_timeout=2, exclusive=True
                    ) as link:
                        if not handshake(link):
                            report("Flipper app did not respond. Open Codex Quotas and quit qFlipper.")
                            continue
                        print("Flipper connected over USB.", flush=True)
                        last_problem = None
                        updates.start()
                        session(link, updates, demo)
                except (serial.SerialException, OSError) as error:
                    report(str(error).replace(path, "the Flipper USB port"))
            time.sleep(1.5)


def exclusive_lock(path):
    """Acquire a local process lock; the kernel reclaims it after any process exit.

    Keep the lock file in place. Unlinking a held flock file can let another process
    create and lock a different inode, defeating single-instance protection.
    """
    descriptor = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    lock = os.fdopen(descriptor, "r+")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as error:
        lock.close()
        if error.errno not in (errno.EACCES, errno.EAGAIN):
            raise
        return None
    return lock


def relay_lock():
    path = Path(tempfile.gettempdir()) / f"codex-quotas-{os.getuid()}.lock"
    return exclusive_lock(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--demo", action="store_true", help="Use sample values.")
    modes.add_argument("--check", action="store_true", help="Check quotas without a Flipper.")
    parser.add_argument("--port", help="USB data port for diagnostics.")
    parser.add_argument("--share-task-titles", action="store_true", help="Share saved chat names with the Flipper.")
    arguments = parser.parse_args()

    try:
        executable = None if arguments.demo else shutil.which("codex")
        if not arguments.demo and executable is None:
            raise SourceError("Codex CLI was not found. Run the setup launcher and sign in.")
        if arguments.check:
            source = Codex(executable)
            try:
                for label, (used, reset) in zip(("5 h", "7 days"), read_windows(source)):
                    if used < 0:
                        print(f"{label} · quota unavailable")
                    else:
                        countdown = f"{reset} s until reset" if reset >= 0 else "reset time unknown"
                        print(f"{label} · {describe_usage(used)} · {countdown}")
            finally:
                source.close()
        else:
            lock = relay_lock()
            if lock is None:
                print("Codex Quotas relay is already running.")
            else:
                with lock:
                    run_usb(executable, arguments.demo, arguments.port, arguments.share_task_titles)
    except (SourceError, OSError) as error:
        parser.exit(1, f"{error}\n")
    except KeyboardInterrupt:
        print("\nRelay stopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
