# Memory Hogs Implementation Plan

**Goal:** A minimal Omarchy bar plugin listing the biggest programs by RAM and by VRAM, each with Close and Kill.

**Architecture:** `memhogs` (Python 3, stdlib only) reads `/proc` and prints JSON (`list`) or acts (`close`/`kill`). `BarWidget.qml` runs it with Quickshell `Process`, keeps a frozen row order, and draws a `PopupCard`.

**Tech Stack:** Python 3 stdlib, `unittest`; QML on the Omarchy shell kit (`qs.Ui`, `qs.Commons`).

**Spec:** `docs/design.md`

## Global Constraints

- Threshold 300 MB (314572800 bytes), at most 8 rows per list.
- Live update every 2000 ms only while the card is open; nothing runs while closed.
- All displayed text `Text.PlainText`. Strings in `i18n/en.json` and `i18n/fi.json`.
- Never list or act on: PID 1, PIDs not owned by the user, Hyprland, quickshell/omarchy-shell, Xwayland, systemd, uwsm, start-hyprland, the helper itself.

## Review Focus

1. PID reused between list and click → action refused (test: `test_close_refuses_on_starttime_mismatch`).
2. Process vanishes mid-scan (FileNotFoundError/ProcessLookupError) → scan still succeeds (test: `test_scan_survives_vanishing_process`).
3. Program name with markup or newlines → shown literally, JSON stays valid (test: `test_name_sanitized`).
4. Bad CLI input (`close abc`, `kill -1`, `kill 1`) → nonzero exit, nothing signalled (tests: `test_cli_rejects_*`).
5. Browser's shared DRM fd in several processes → VRAM counted once (test: `test_vram_dedup_by_client`).

### Task 1: helper scan (`memhogs list`)
Files: `memhogs`, `tests/test_memhogs.py`. The helper reads from a `root` directory parameter (default `/proc`) so tests build fake `/proc` trees.
Produces JSON: `{"ram":[App], "vram":[App], "gpu": bool}`; `App = {"key": "<rootpid>:<starttime>", "pid": int, "start": int, "name": str, "ram": int, "vram": int, "nproc": int}` sorted descending, filtered ≥ threshold, ≤ 8.

### Task 2: helper actions (`memhogs close|kill <pid> <start>`)
Exit 0 and print `{"ok":true}`; on refusal exit 2 with `{"ok":false,"error":"gone|protected|bad-args"}`. Signals and `hyprctl` go through injectable functions for tests.

### Task 3: widget
`manifest.json`, `BarWidget.qml`, `i18n/*.json`. Frozen order: on open/refresh, `ramOrder`/`vramOrder` = list of keys from the fresh scan; live ticks only update a `byKey` map; rows missing from a tick are drawn dimmed as "closed". Check with `omarchy plugin validate` and `omarchy agent look plugin`.

### Task 4: tests and fixes, then adversarial tests, then README, LICENSE, git and GitHub.
