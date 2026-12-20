#!/usr/bin/env python3
"""Local macOS companion for the experimental Codex Quotas BLE Flipper app."""

import argparse
import asyncio
from functools import partial
import json
import os
from pathlib import Path
import queue
import re
import secrets
import shutil
import tempfile
from threading import Thread
import time
from uuid import UUID

from relais import ERROR_FRAME, PROBE, READY, TaskFrames, Updates, exclusive_lock, format_frame, relay_lock
from task_monitor import TaskMonitor, clean_title

RX = "19ed82ae-ed21-4c9d-4145-228e62fe0000"
TX = "19ed82ae-ed21-4c9d-4145-228e61fe0000"
ACK = re.compile(rb"CQB A ([0-9a-f]{12})\n")
CONFIG = Path.home() / "Library/Application Support/Codex Quotas BLE/device.json"
CHUNK = 20
EVENT_TTL = 25
RETRY_DELAYS = (1, 2, 4, 8, 15)
DEVICE_LOOKUP_TIMEOUT = 8


class Replies:
    def __init__(self):
        self.buffer = bytearray()
        self.discarding = False
        self.ready = asyncio.Event()
        self.ack = asyncio.Event()
        self.awaiting = None

    def receive(self, _sender, data):
        for byte in data:
            if byte == 10:
                if not self.discarding:
                    line = bytes(self.buffer) + b"\n"
                    if line == READY:
                        self.ready.set()
                    elif (match := ACK.fullmatch(line)) and match[1] == self.awaiting:
                        self.ack.set()
                self.buffer.clear()
                self.discarding = False
            elif not self.discarding:
                if len(self.buffer) >= 32:
                    self.discarding = True
                else:
                    self.buffer.append(byte)


async def send_bytes(client, payload):
    for start in range(0, len(payload), CHUNK):
        await asyncio.wait_for(
            client.write_gatt_char(RX, payload[start:start + CHUNK], response=True), 12
        )


async def discover(timeout=5, address=None):
    from bleak import BleakScanner

    if address:
        return await BleakScanner.find_device_by_filter(
            lambda device, _: device.address.upper() == address.upper(),
            timeout=timeout,
        )
    return [
        (device.address.upper(), name)
        for device, adv in (await BleakScanner.discover(timeout=timeout, return_adv=True)).values()
        if (name := adv.local_name or device.name or "").startswith("CQ-")
    ]


async def saved_peripheral(address, name):
    """Resolve a paired device even when CoreBluetooth still owns its link after wake."""
    from bleak.backends.corebluetooth.CentralManagerDelegate import CentralManagerDelegate
    from bleak.backends.device import BLEDevice
    from Foundation import NSUUID

    manager = CentralManagerDelegate()
    await asyncio.wait_for(manager.wait_until_ready(), 20)
    identifier = NSUUID.alloc().initWithUUIDString_(address)
    peripherals = manager.central_manager.retrievePeripheralsWithIdentifiers_([identifier])
    if peripherals:
        return BLEDevice(address, peripherals[0].name() or name, (peripherals[0], manager))
    return None


async def resolve_device(address, name, status, scan_first=False):
    async def cached():
        status("Looking up " + name)
        return await asyncio.wait_for(saved_peripheral(address, name), DEVICE_LOOKUP_TIMEOUT)

    async def scanned():
        status("Searching for " + name)
        return await discover(timeout=7, address=address)

    lookups = (scanned, cached) if scan_first else (cached, scanned)
    for lookup in lookups:
        try:
            device = await lookup()
        except Exception as error:
            status(str(error) or "Bluetooth lookup timed out.")
        else:
            if device is not None:
                return device
    return None


def remember(address, path=CONFIG):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    handle, staging = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(handle, "w") as file:
            json.dump({"address": str(UUID(address)).upper()}, file)
        os.replace(staging, path)
    finally:
        Path(staging).unlink(missing_ok=True)


def remembered(path=CONFIG):
    try:
        data = json.loads(path.read_text())
        return str(UUID(data["address"])).upper(), "Paired Flipper"
    except (OSError, ValueError, KeyError, TypeError):
        return None


class Delivery:
    """Keep only a pending, acknowledged completion in memory across reconnects."""

    def __init__(self):
        self.pending = None
        self.next_event = 0.0

    def event(self, updates, now):
        if self.pending and now - self.pending[0] > EVENT_TTL:
            self.pending = None
        if self.pending is None and now >= self.next_event:
            while updates.completions:
                ended, completion = updates.completions.popleft()
                if now - ended <= EVENT_TTL:
                    identity = secrets.token_hex(6).encode("ascii")
                    payload = (
                        b"CQB C " + identity
                        + f" {completion.status} {clean_title(completion.title)}\n".encode("ascii")
                    )
                    self.pending = ended, identity, payload
                    break
        return self.pending

    async def send(self, client, replies, event):
        _, identity, payload = event
        replies.awaiting = identity
        replies.ack.clear()
        await send_bytes(client, payload)
        await asyncio.wait_for(replies.ack.wait(), 3)
        self.pending = None
        self.next_event = time.monotonic() + 4.2


async def dashboard(client, disconnected, updates, delivery, status, connected):
    replies = Replies()
    # Authentication is enforced on the characteristic by the Flipper. On
    # macOS the first protected GATT access opens the OS pairing dialogue.
    status("Connecting · approve the Flipper PIN if macOS asks")
    await asyncio.wait_for(client.read_gatt_char(RX, use_cached=False), 65)
    await asyncio.wait_for(client.start_notify(TX, replies.receive), 15)
    for _ in range(3):
        await send_bytes(client, PROBE)
        try:
            await asyncio.wait_for(replies.ready.wait(), 2)
            break
        except TimeoutError:
            if disconnected.is_set():
                raise ConnectionError("The Flipper disconnected during setup.")
    else:
        raise ConnectionError("The Flipper did not answer. Select Bluetooth in Codex Quotas BLE.")
    connected()
    last_quota = None
    task_frames = TaskFrames()
    quota_stale = False
    last_tick = time.time()
    while not disconnected.is_set():
        wall = time.time()
        if wall - last_tick > 8:
            raise ConnectionError("Mac woke from sleep. Reconnecting.")
        last_tick = wall
        now = time.monotonic()
        quota = updates.quota
        if quota is not None and quota is not last_quota:
            last_quota = quota
            sampled, windows = quota
            if windows is None or now - sampled > 45:
                await send_bytes(client, ERROR_FRAME)
                status("Stale · quota data unavailable")
                quota_stale = True
            else:
                age = max(0, int(now - sampled))
                latest = tuple((used, max(0, reset - age) if reset >= 0 else -1)
                               for used, reset in windows)
                await send_bytes(client, format_frame(latest))
                status("Live · authenticated Bluetooth")
                quota_stale = False
        elif quota is not None and not quota_stale and now - quota[0] > 45:
            status("Stale · waiting for fresh quota data")
            quota_stale = True
        frames = task_frames.frames(updates.tasks, now)
        if frames:
            await send_bytes(client, b"".join(frames))
        if event := delivery.event(updates, now):
            await delivery.send(client, replies, event)
        try:
            await asyncio.wait_for(disconnected.wait(), 0.5)
        except TimeoutError:
            pass


async def connect_loop(address, name, status, remember_device=True, share_titles=False):
    from bleak import BleakClient

    lock = relay_lock()
    if lock is None:
        raise RuntimeError("A Codex Quotas relay is already running. Close the USB or Bluetooth relay first.")
    with lock:
        executable = shutil.which("codex")
        if not executable:
            raise RuntimeError("Codex CLI was not found. Install it and sign in before connecting.")
        delivery = Delivery()
        attempt = 0
        with Updates(executable, False, monitor_factory=partial(TaskMonitor, share_titles=share_titles)) as updates:
            use_scan_first = False
            while True:
                disconnected = asyncio.Event()

                def ready():
                    nonlocal attempt
                    attempt = 0
                    updates.start()
                    status("Connected · waiting for quota data")
                    if remember_device:
                        try:
                            remember(address)
                        except OSError:
                            status("Connected · could not save this Flipper for next time.")

                try:
                    device = await resolve_device(address, name, status, use_scan_first)
                    if device is None:
                        raise ConnectionError("Flipper not found. Open Codex Quotas BLE and choose Bluetooth.")
                    async with BleakClient(
                        device, disconnected_callback=lambda _: disconnected.set(), timeout=8
                    ) as client:
                        await dashboard(client, disconnected, updates, delivery, status, ready)
                    raise ConnectionError("Flipper disconnected.")
                except Exception as error:
                    # Alternate sources so a stale cached peripheral cannot starve scanning.
                    use_scan_first = not use_scan_first
                    delay = RETRY_DELAYS[min(attempt, len(RETRY_DELAYS) - 1)]
                    detail = str(error) or "Bluetooth response timed out."
                    status(f"Offline · {detail}\nRetrying in {delay} seconds.")
                    attempt += 1
                    await asyncio.sleep(delay)


def window(share_titles=False):
    import tkinter as tk
    from tkinter import ttk

    root = tk.Tk()
    root.title("Codex Quotas Bluetooth")
    root.minsize(420, 235)
    root.columnconfigure(0, weight=1)
    panel = ttk.Frame(root, padding=20)
    panel.grid(sticky="nsew")
    panel.columnconfigure(0, weight=1)
    status = tk.StringVar(value="Choose Bluetooth in Codex Quotas BLE on your Flipper.")
    device_name = tk.StringVar()
    ttk.Label(panel, text="Flipper Zero").grid(sticky="w", pady=(0, 6))
    picker = ttk.Combobox(panel, textvariable=device_name, state="readonly")
    picker.grid(sticky="ew", pady=(0, 10))
    buttons = ttk.Frame(panel)
    buttons.grid(sticky="w")
    ttk.Label(panel, textvariable=status, wraplength=380, justify="left").grid(sticky="w", pady=(14, 8))
    ttk.Label(
        panel, text="Allow Bluetooth for Terminal or Python in System Settings if prompted.",
        wraplength=380, justify="left",
    ).grid(sticky="w")
    events = queue.SimpleQueue()
    loop = asyncio.new_event_loop()
    worker = Thread(target=loop.run_forever, daemon=True)
    worker.start()
    devices = {}
    job = None
    scanning = False
    finished = object()

    def report(text):
        events.put(text)

    def scan():
        nonlocal scanning
        scanning = True
        report("Scanning for Codex Quotas BLE…")
        states()

        async def scan_once():
            try:
                events.put(await discover())
            except Exception as error:
                events.put([])
                report(f"Bluetooth scan failed · {error}")

        asyncio.run_coroutine_threadsafe(scan_once(), loop)

    def connect():
        nonlocal job
        label = device_name.get()
        address, name = devices[label]

        async def run():
            try:
                await connect_loop(address, name, report, share_titles=share_titles)
            except asyncio.CancelledError:
                report("Disconnected")
            except Exception as error:
                report(str(error))
            finally:
                events.put(finished)

        job = asyncio.run_coroutine_threadsafe(run(), loop)
        states()

    def disconnect():
        if job:
            job.cancel()

    def states():
        connect_button.configure(state="normal" if not scanning and job is None and device_name.get() in devices else "disabled")
        disconnect_button.configure(state="normal" if job is not None else "disabled")
        scan_button.configure(state="normal" if not scanning and job is None else "disabled")
        picker.configure(state="readonly" if job is None else "disabled")

    def set_devices(results):
        current = device_name.get()
        devices.clear()
        for address, name in results:
            devices[f"{name} ({address[:8]})"] = (address, name)
        picker.configure(values=list(devices))
        if current not in devices:
            device_name.set(next(iter(devices), ""))

    def drain():
        nonlocal job, scanning
        while not events.empty():
            event = events.get()
            if isinstance(event, list):
                scanning = False
                set_devices(event)
                status.set("Select a Flipper and click Connect." if event else "No nearby Codex Quotas BLE app found.")
            elif event is finished:
                job = None
            else:
                status.set(event)
        states()
        root.after(150, drain)

    scan_button = ttk.Button(buttons, text="Scan", command=scan)
    connect_button = ttk.Button(buttons, text="Connect", command=connect)
    disconnect_button = ttk.Button(buttons, text="Disconnect", command=disconnect)
    for button in (scan_button, connect_button, disconnect_button):
        button.pack(side="left", padx=(0, 6))
    picker.bind("<<ComboboxSelected>>", lambda _: states())

    def close():
        disconnect()
        if job is not None:
            root.after(150, close)
        else:
            loop.call_soon_threadsafe(loop.stop)
            root.destroy()

    root.protocol("WM_DELETE_WINDOW", close)
    if device := remembered():
        set_devices([device])
        root.after(250, connect)
    else:
        root.after(250, scan)
    drain()
    root.mainloop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--scan", action="store_true", help="List nearby experimental Flippers.")
    mode.add_argument("--connect", metavar="UUID", help="Connect from the terminal for diagnostics.")
    parser.add_argument("--share-task-titles", action="store_true", help="Share saved chat names with the Flipper.")
    args = parser.parse_args()
    try:
        # One lifetime lock covers the whole companion process, including its
        # idle window. flock is released by the kernel after normal or forced exit.
        instance_path = Path(tempfile.gettempdir()) / f"codex-quotas-ble-companion-{os.getuid()}.lock"
        instance = exclusive_lock(instance_path)
        if instance is None:
            parser.exit(1, "Codex Quotas Bluetooth is already running.\n")
        with instance:
            if args.scan:
                for address, name in asyncio.run(discover()):
                    print(address, name)
            elif args.connect:
                address = str(UUID(args.connect)).upper()
                asyncio.run(connect_loop(address, "Flipper", lambda text: print(text, flush=True), False, args.share_task_titles))
            else:
                window(args.share_task_titles)
    except KeyboardInterrupt:
        pass
    except Exception as error:
        parser.exit(1, f"Codex Quotas Bluetooth · {error}\n")


if __name__ == "__main__":
    main()
