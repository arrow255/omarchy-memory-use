# Memory Use

An [Omarchy](https://omarchy.org) bar widget: the programs holding the most RAM and GPU memory, with **Close** and **Kill**.

![Memory Use](preview.png)

- Used and total RAM and GPU memory beside each list.
- One row per program, its child processes added together.
- Rows keep their order while open; **Refresh** re-sorts.
- **Close** asks the program to quit. **Kill** stops it at once.
- Settings: ask before Close, ask before Kill, and the minimum size to list. Press **−** at 50 MB to hide a list.
- The desktop itself and other users' processes are never listed.

## Install

```bash
omarchy plugin add https://github.com/arrow255/omarchy-memory-use --enable
omarchy bar put io.github.arrow255.memory-use --section right
```

Needs only Omarchy. Reads `/proc` and `/sys/class/drm`; closes programs with `hyprctl` and `systemctl --user`. Settings are saved in `~/.config/omarchy/shell.json`.

## Remove

```bash
omarchy plugin remove io.github.arrow255.memory-use
```

## Translations

English and Finnish. To add a language, copy `i18n/en.json` to `i18n/<code>.json`, translate it, and open a pull request.

## Tests

```bash
python3 -m unittest discover -s tests
```

## License

MIT
