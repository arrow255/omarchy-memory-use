# Memory Use

A minimal [Omarchy](https://omarchy.org) bar widget: the programs holding the most
RAM and GPU memory, each with **Close** and **Kill**. Nothing else.

When a local model, a game or a big build won't start for lack of memory, click the
chip in the bar, see what's holding it, and close it.

![Memory Use](preview.png)

- One row per **program**: Brave, Claude, Steam, a game or a local model, its child processes added together.
- Two lists: **RAM** the program holds itself (anonymous and shared memory as PSS, so nothing is counted twice; mapped files the kernel can drop and re-read are left out) and **GPU** (the VRAM each program holds, from the kernel's DRM fdinfo, so AMD, Intel and NVIDIA all work).
- Only the big ones: 300 MB and up by default, at most 8 rows per list.
- **Rows never jump.** The order is frozen when the card opens; numbers update in place every 2 s, a closed program dims where it was, and **Refresh** re-sorts.
- **Close** closes the program's windows and asks it to quit (SIGTERM). **Kill** stops it at once (SIGKILL).
  A program that is a whole systemd user service, such as an Omarchy local model, is stopped through systemd instead, so it isn't restarted.
- Settings in the same card, which keeps its size: ask before Close, ask before Kill (on by default), and the RAM and GPU floors.
- The floors step through round numbers whose steps grow with the size (50 MB … 750 MB, 1 GB, 1.25 GB, 1.5 GB, 2 GB … up to what the machine has, in TB if it has that much).
  Below the lowest floor a list turns **Off** and hides; **+** brings it back. The GPU list hides by itself where no GPU reports memory per program.
  **Shift** ×2, **Ctrl** ×10, both ×100; hold a button to keep stepping, faster the longer you hold; the mouse wheel works too.

The desktop itself (Hyprland, the Omarchy shell, Xwayland, systemd, other users' processes) is never listed and can't be closed.
A row remembers its program's start time, so a PID the kernel has since given to something else is never touched.

## Install

```bash
omarchy plugin add https://github.com/arrow255/omarchy-memory-use --enable
omarchy bar put io.github.arrow255.memory-use --section right
```

Needs nothing beyond Omarchy: the helper is Python 3 standard library, and it reads `/proc`, `/sys/class/drm` and the cgroup tree, and runs `hyprctl` and `systemctl --user` to close programs. Its settings live in this widget's entry in `~/.config/omarchy/shell.json`, written only when you change them in the card.

## Remove

```bash
omarchy plugin remove io.github.arrow255.memory-use
```

## The helper

`memhogs` does the reading and the closing, and works on its own too:

```bash
memhogs list [--ram-min MB] [--vram-min MB]   # JSON
memhogs close PID START [--dry-run]
memhogs kill PID START [--dry-run]
```

`--dry-run` prints what it would signal or stop, and touches nothing.

## Translations

English and Finnish ship with it, and Omarchy picks the one matching your language. To add yours, copy `i18n/en.json` to `i18n/<code>.json` (an [Omarchy language code](https://omarchy.org)), translate the values, and open a pull request.

## Tests

```bash
python3 -m unittest discover -s tests
```

The tests run against a fake `/proc`; nothing on the machine is signalled.

## License

MIT
