# Memory Hogs: design

## Why

When a local AI model, a game, or anything big won't start for lack of memory,
you want to see at a glance which programs hold RAM and GPU memory, and close
them with a click. Full system monitors (Omatop, OmaControl, btop) show far too
much. This plugin shows only the big programs, and does nothing else.

## Goals

- A bar icon that opens a small card with two lists: **RAM** and **GPU memory** (VRAM).
- One row per **program** (Brave, Claude, Epic, Steam), its child processes added together.
- Only big programs: at least 300 MB, at most 8 rows per list.
- Each row has **Close** (asks the program to quit: closes its windows, then SIGTERM)
  and **Kill** (SIGKILL to every process of the program).
- Rows never jump: the order is frozen when the card opens. Numbers update in
  place every 2 s. A closed program's row dims and stays where it was.
- A **Refresh** button re-reads and re-sorts.
- Works on AMD, Intel and NVIDIA through the kernel's DRM fdinfo (`drm-memory-vram`);
  if no GPU reports memory, the GPU list says so.

## Non-goals

CPU, history, graphs, services, per-process view, settings pages, notifications.

## Anti-goals

- Killing the desktop itself: Hyprland, the Omarchy shell, Xwayland, systemd,
  the user's login session, or other users' processes are never listed.
- Closing the wrong program because a PID was reused between listing and the click.
- Anything that makes rows move under the mouse.

## Approach

A small Python helper (`memhogs`, Python ships with Omarchy) reads `/proc`
and prints JSON; the QML widget only draws it and calls the helper for actions.
Chosen over doing it in QML/JS (no /proc access to walk thousands of files cheaply,
hard to test) and over a Rust sampler like Omatop (needs a build step at install).

## How a program is grouped

Walk each of the user's processes up its parent chain. The group root is the
highest ancestor whose parent is a *container*: PID 1, `systemd`, Hyprland,
`start-hyprland`, `uwsm`, the Omarchy shell, a terminal emulator, or a shell
(bash, zsh, fish, sh). So `npm run dev` started in a terminal is its own program,
and the terminal is another. The name is the root's executable name
(`/usr/lib/epic-games-launcher/EpicGamesLauncher` → `EpicGamesLauncher`),
tidied by a small table for well-known ones.

RAM is PSS from `/proc/PID/smaps_rollup` (shared pages split fairly, so a
browser's 30 processes don't add up to more than the machine has).
VRAM is `drm-memory-vram` from `/proc/PID/fdinfo/*`, each DRM client
(`drm-pdev` + `drm-client-id`) counted once.

## Actions

The helper gets the root PID and its start time (from `/proc/PID/stat`).
If the start time no longer matches, it refuses ("program has already closed").
Close: `hyprctl dispatch closewindow pid:<pid>` for each window the group owns,
then SIGTERM to the root. Kill: SIGKILL to every process in the group.
Protected processes are refused even if asked.

## Settings

In the same card (a gear in the header), which keeps its size: ask before Close
(off), ask before Kill (on), RAM floor and GPU floor. Floors step through a ladder
of round numbers that grows with the size and ends at what the machine has
(`Floors.js`); Shift ×2, Ctrl ×10, both ×100, hold to repeat (accelerating), wheel too.
Saved to shell.json with `omarchy bar set`, debounced while stepping.

## Left to the builder

Glyphs, exact layout, the tidy-name table, error wording.
