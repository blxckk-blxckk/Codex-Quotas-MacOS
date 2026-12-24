# Changelog

## v1.6.0-rc.4

- Distinguish an authenticated Bluetooth connection from live, stale, or unavailable quota data.
- Keep fresh task completions queued through earlier animations and avoid replaying old events after long disconnects.
- Detect short-lived tasks, clear stale task rows on reconnect, and keep quota updates independent of task tracking.
- Report incomplete or failed Mac setup clearly and require Tk only for Bluetooth.
- Rebuild all six firmware-specific apps and add automated companion, firmware parser, and packaging checks.

## USB 1.6 and Bluetooth 0.2 — December 2026 release candidate

- Added the macOS setup flow and independent USB and Bluetooth launchers.
- Added generic task labels by default and optional sharing of saved chat names.
- Added local active-task monitoring and completion animations for done, stopped and failed turns.
- Fixed firmware parser bounds and Bluetooth discovery and reconnect handling.
- Built separate FAPs for Momentum mntm-012 and official firmware 1.4.3 and 1.5.1. The README records the verification status for each.
- Based on MrOlim7's GPL-3.0 Codex Quotas. See the third-party notices and build instructions for source and asset provenance.
