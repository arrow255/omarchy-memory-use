import importlib.machinery
import importlib.util
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
HELPER = HERE.parent / "memhogs"

loader = importlib.machinery.SourceFileLoader("memhogs", str(HELPER))
spec = importlib.util.spec_from_loader("memhogs", loader)
mh = importlib.util.module_from_spec(spec)
loader.exec_module(mh)

MB = 1024 * 1024
UID = 1000


class FakeProc:
    """A fake /proc tree for the helper to read."""

    def __init__(self):
        self.root = Path(tempfile.mkdtemp(prefix="memhogs-test-"))

    def cleanup(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def add(self, pid, ppid, comm, exe="", argv=None, uid=UID, pss_mb=0, start=None,
            drm=None, rss_mb=None, smaps=True, cgroup=""):
        d = self.root / str(pid)
        (d / "fd").mkdir(parents=True)
        (d / "fdinfo").mkdir()
        start = start if start is not None else 1000 + pid
        rest = ["S", str(ppid)] + ["0"] * 17 + [str(start)] + ["0"] * 10
        (d / "stat").write_text(f"{pid} ({comm}) " + " ".join(rest) + "\n")
        (d / "comm").write_text(comm + "\n")
        rss = rss_mb if rss_mb is not None else pss_mb
        (d / "status").write_text(
            f"Name:\t{comm}\nUid:\t{uid}\t{uid}\t{uid}\t{uid}\nVmRSS:\t{rss * 1024} kB\n")
        if smaps:
            (d / "smaps_rollup").write_text(
                f"00400000-7fff [rollup]\nRss:  {rss * 1024} kB\nPss:  {pss_mb * 1024} kB\n")
        argv = argv if argv is not None else ([exe] if exe else [comm])
        (d / "cmdline").write_bytes(b"\0".join(a.encode() for a in argv) + b"\0")
        if exe:
            os.symlink(exe, d / "exe")
        (d / "cgroup").write_text(f"0::{cgroup}\n")
        for i, entry in enumerate(drm or []):
            fd = 10 + i
            os.symlink(entry.get("node", "/dev/dri/renderD128"), d / "fd" / str(fd))
            lines = ["pos:\t0", "flags:\t02100002", "drm-driver:\tamdgpu",
                     f"drm-pdev:\t{entry.get('pdev', '0000:03:00.0')}"]
            if "client" in entry:
                lines.append(f"drm-client-id:\t{entry['client']}")
            if "vram" in entry:
                lines.append(f"drm-memory-vram:\t{entry['vram']}")
            (d / "fdinfo" / str(fd)).write_text("\n".join(lines) + "\n")
        # a non-DRM fd that must be ignored
        os.symlink("/dev/null", d / "fd" / "0")
        (d / "fdinfo" / "0").write_text("pos:\t0\nflags:\t0\n")
        return start

    def scan(self, **kw):
        kw.setdefault("drm_root", str(self.root / "drm"))
        return mh.scan(str(self.root), uid=UID, **kw)


def desktop(fp):
    """systemd --user, Hyprland and the shell: the desktop a session has."""
    fp.add(1, 0, "systemd", "/usr/lib/systemd/systemd", uid=0, pss_mb=10)
    fp.add(900, 1, "systemd", "/usr/lib/systemd/systemd", pss_mb=10)
    fp.add(950, 900, "start-hyprland", "/usr/bin/start-hyprland", pss_mb=5)
    fp.add(960, 950, "Hyprland", "/usr/bin/Hyprland", pss_mb=800,
           drm=[{"client": 1, "vram": "900000 KiB"}])
    fp.add(970, 960, "quickshell", "/usr/bin/quickshell", pss_mb=400,
           drm=[{"client": 2, "vram": "400000 KiB"}])


class ScanTests(unittest.TestCase):
    def setUp(self):
        self.fp = FakeProc()
        desktop(self.fp)

    def tearDown(self):
        self.fp.cleanup()

    def test_children_are_summed_into_their_program(self):
        self.fp.add(1000, 900, "brave", "/opt/brave.com/brave/brave", pss_mb=300)
        self.fp.add(1001, 1000, "brave", "/opt/brave.com/brave/brave", pss_mb=200)
        self.fp.add(1002, 1001, "brave", "/opt/brave.com/brave/brave", pss_mb=100)
        out = self.fp.scan()
        self.assertEqual(len(out["ram"]), 1)
        app = out["apps"][out["ram"][0]]
        self.assertEqual(app["name"], "Brave")
        self.assertEqual(app["pid"], 1000)
        self.assertEqual(app["ram"], 600 * MB)
        self.assertEqual(app["nproc"], 3)

    def test_desktop_is_never_listed(self):
        out = self.fp.scan()
        names = [a["name"] for a in out["apps"].values()]
        for protected in ("Hyprland", "quickshell", "systemd", "start-hyprland"):
            self.assertNotIn(protected, names)
        self.assertEqual(out["ram"], [])
        self.assertEqual(out["vram"], [])

    def test_other_users_processes_are_not_listed(self):
        self.fp.add(1100, 1, "postgres", "/usr/bin/postgres", uid=0, pss_mb=2000)
        out = self.fp.scan()
        self.assertEqual(out["ram"], [])

    def test_threshold_and_limit(self):
        for i in range(12):
            self.fp.add(2000 + i, 900, f"app{i}", f"/usr/bin/app{i}", pss_mb=310 + i)
        self.fp.add(2100, 900, "small", "/usr/bin/small", pss_mb=299)
        out = self.fp.scan()
        self.assertEqual(len(out["ram"]), 8)
        rams = [out["apps"][k]["ram"] for k in out["ram"]]
        self.assertEqual(rams, sorted(rams, reverse=True))
        self.assertEqual(out["apps"][out["ram"][0]]["name"], "app11")
        # small ones are still in apps, so a frozen row can follow them
        self.assertTrue(any(a["name"] == "small" for a in out["apps"].values()))

    def test_separate_floors(self):
        self.fp.add(2200, 900, "brave", "/opt/brave/brave", pss_mb=150,
                    drm=[{"client": 9, "vram": "200 MiB"}])
        out = self.fp.scan(threshold=100 * MB, vram_threshold=250 * MB)
        self.assertEqual(len(out["ram"]), 1)
        self.assertEqual(out["vram"], [])
        out = self.fp.scan(threshold=100 * MB, vram_threshold=0)
        self.assertEqual(len(out["vram"]), 1)

    def test_terminal_children_are_their_own_program(self):
        self.fp.add(3000, 900, "ghostty", "/usr/bin/ghostty", pss_mb=150)
        self.fp.add(3001, 3000, "bash", "/usr/bin/bash", pss_mb=5)
        self.fp.add(3002, 3001, "node", "/usr/bin/node", argv=["node", "/home/u/app/server.js"], pss_mb=900)
        out = self.fp.scan()
        top = out["apps"][out["ram"][0]]
        self.assertEqual(top["pid"], 3002)
        self.assertEqual(top["name"], "server.js")
        self.assertEqual(top["ram"], 900 * MB)

    def test_interpreter_flags(self):
        self.fp.add(3100, 900, "python3", "/usr/bin/python3.14", argv=["python3", "-c", "x=1/0"], pss_mb=400)
        self.fp.add(3200, 900, "python3", "/usr/bin/python3", argv=["python3", "-u", "-m", "http.server"], pss_mb=500)
        out = self.fp.scan()
        names = sorted(out["apps"][k]["name"] for k in out["ram"])
        self.assertEqual(names, ["http.server", "python3"])

    def test_script_named_program_keeps_its_children(self):
        # /usr/bin/steam is a shell script: its comm is "steam", its exe is sh
        self.fp.add(4000, 960, "steam", "/usr/bin/bash", argv=["/bin/sh", "/usr/bin/steam"], pss_mb=5)
        self.fp.add(4001, 4000, "steam", "/home/u/.local/share/Steam/ubuntu12_32/steam", pss_mb=250)
        self.fp.add(4002, 4001, "steamwebhelper", "/home/u/.local/share/Steam/steamwebhelper", pss_mb=400)
        out = self.fp.scan()
        app = out["apps"][out["ram"][0]]
        self.assertEqual(app["name"], "Steam")
        self.assertEqual(app["pid"], 4000)
        self.assertEqual(app["ram"], 655 * MB)

    def test_game_under_steam_reaper_is_its_own_program(self):
        self.fp.add(4000, 960, "steam", "/home/u/.local/share/Steam/ubuntu12_32/steam", pss_mb=400)
        self.fp.add(4100, 4000, "reaper", "/home/u/.local/share/Steam/ubuntu12_32/reaper", pss_mb=1)
        self.fp.add(4101, 4100, "steam-launch-wr", "/home/u/.local/share/Steam/ubuntu12_32/steam-launch-wrapper", pss_mb=1)
        self.fp.add(4102, 4101, "Warframe.x64.ex", "/usr/bin/wine64-preloader",
                    argv=["Z:\\games\\Warframe\\Warframe.x64.exe"], pss_mb=3000,
                    drm=[{"client": 50, "vram": "6000 MiB"}])
        out = self.fp.scan()
        names = {out["apps"][k]["name"]: out["apps"][k] for k in out["ram"]}
        self.assertIn("Steam", names)
        self.assertIn("Warframe.x64.exe", names)
        self.assertEqual(names["Steam"]["ram"], 401 * MB)  # reaper stays with Steam
        self.assertEqual(out["apps"][out["vram"][0]]["name"], "Warframe.x64.exe")

    def test_vram_dedup_by_client(self):
        # the same DRM client seen through two fds and two processes counts once
        shared = {"client": 77, "vram": "2097152 KiB"}
        self.fp.add(5000, 900, "EpicGamesLaunch", "/usr/lib/epic-games-launcher/EpicGamesLauncher",
                    pss_mb=400, drm=[shared, shared])
        self.fp.add(5001, 5000, "WebKitWebProces", "/usr/lib/webkit2gtk-4.1/WebKitWebProcess",
                    pss_mb=400, drm=[shared, {"client": 78, "vram": "1048576 KiB"}])
        out = self.fp.scan()
        self.assertTrue(out["gpu"])
        app = out["apps"][out["vram"][0]]
        self.assertEqual(app["name"], "Epic Games")
        self.assertEqual(app["vram"], 3072 * MB)

    def test_vram_units(self):
        self.assertEqual(mh.parse_size("12 KiB"), 12 * 1024)
        self.assertEqual(mh.parse_size("3 MiB"), 3 * MB)
        self.assertEqual(mh.parse_size("2 GiB"), 2048 * MB)
        self.assertEqual(mh.parse_size("512"), 512)
        self.assertIsNone(mh.parse_size("lots"))

    def test_no_gpu_reported(self):
        fp = FakeProc()
        try:
            fp.add(900, 1, "systemd", "/usr/lib/systemd/systemd", pss_mb=10)
            fp.add(1000, 900, "brave", "/opt/brave/brave", pss_mb=500)
            out = fp.scan()
            self.assertFalse(out["gpu"])
            self.assertEqual(out["vram"], [])
        finally:
            fp.cleanup()

    def test_file_backed_pages_are_left_out(self):
        self.fp.add(6100, 900, "llama-server", "/usr/bin/llama-server", pss_mb=11000)
        (self.fp.root / "6100" / "smaps_rollup").write_text(
            "Rss: 11264000 kB\nPss: 11264000 kB\nPss_Anon: 10240000 kB\nPss_File: 1024000 kB\nPss_Shmem: 102400 kB\n")
        out = self.fp.scan()
        self.assertEqual(out["apps"][out["ram"][0]]["ram"], (10240000 + 102400) * 1024)

    def test_status_anon_when_no_rollup_split(self):
        self.fp.add(6200, 900, "firefox", "/usr/lib/firefox/firefox", rss_mb=900, smaps=False)
        (self.fp.root / "6200" / "status").write_text(
            f"Name:\tfirefox\nUid:\t{UID}\t{UID}\t{UID}\t{UID}\nVmRSS:\t{900 * 1024} kB\n"
            f"RssAnon:\t{600 * 1024} kB\nRssFile:\t{300 * 1024} kB\nRssShmem:\t0 kB\n")
        out = self.fp.scan()
        self.assertEqual(out["apps"][out["ram"][0]]["ram"], 600 * MB)

    def test_pss_falls_back_to_rss(self):
        self.fp.add(6000, 900, "firefox", "/usr/lib/firefox/firefox", rss_mb=700, smaps=False)
        out = self.fp.scan()
        self.assertEqual(out["apps"][out["ram"][0]]["ram"], 700 * MB)

    def test_scan_survives_vanishing_process(self):
        self.fp.add(7000, 900, "brave", "/opt/brave/brave", pss_mb=500)
        self.fp.add(7001, 7000, "brave", "/opt/brave/brave", pss_mb=500)
        # half-gone process: stat exists but everything else vanished
        d = self.fp.root / "7002"
        d.mkdir()
        (d / "stat").write_text("7002 (brave) S 7000 " + "0 " * 30 + "\n")
        shutil.rmtree(self.fp.root / "7001" / "fdinfo")
        (self.fp.root / "7001" / "smaps_rollup").unlink()
        (self.fp.root / "7001" / "status").unlink()
        out = self.fp.scan()
        self.assertEqual(out["apps"][out["ram"][0]]["name"], "Brave")

    def test_garbage_stat_is_skipped(self):
        d = self.fp.root / "8000"
        d.mkdir()
        (d / "stat").write_text("garbage")
        (self.fp.root / "notapid").mkdir()
        self.fp.scan()  # must not raise

    def test_name_sanitized(self):
        self.fp.add(9000, 900, "x", "/usr/bin/<b>evil</b>\nname\x07" + "y" * 80, pss_mb=500)
        out = self.fp.scan()
        name = out["apps"][out["ram"][0]]["name"]
        self.assertNotIn("\n", name)
        self.assertNotIn("\x07", name)
        self.assertLessEqual(len(name), 40)
        json.loads(json.dumps(out))

    def test_parent_cycle_does_not_hang(self):
        self.fp.add(9100, 9101, "a", "/usr/bin/a", pss_mb=400)
        self.fp.add(9101, 9100, "b", "/usr/bin/b", pss_mb=400)
        self.fp.scan()  # must terminate

    def test_deep_chain_is_fast(self):
        import time
        self.fp.add(20000, 900, "deep", "/usr/bin/deep", pss_mb=1)
        for i in range(1, 2000):
            self.fp.add(20000 + i, 20000 + i - 1, "deep", "/usr/bin/deep", pss_mb=1)
        t0 = time.time()
        out = self.fp.scan()
        self.assertLess(time.time() - t0, 3)
        self.assertEqual(out["apps"][out["ram"][0]]["nproc"], 2000)

    def test_totals(self):
        (self.fp.root / "meminfo").write_text("MemTotal:       32668940 kB\nMemFree: 1 kB\nMemAvailable:   20000000 kB\n")
        drm = self.fp.root / "drm"
        for card, dev, vram in (("card0", "igpu", 536870912), ("card1", "dgpu", 25753026560),
                                ("renderD129", "dgpu", 25753026560), ("card2", "nogpu", None)):
            d = self.fp.root / "devices" / dev
            d.mkdir(parents=True, exist_ok=True)
            if vram is not None:
                (d / "mem_info_vram_total").write_text(f"{vram}\n")
                (d / "mem_info_vram_used").write_text(f"{vram // 4}\n")
            (drm / card).mkdir(parents=True)
            os.symlink(d, drm / card / "device")
        out = self.fp.scan()
        self.assertEqual(out["ramTotal"], 32668940 * 1024)
        self.assertEqual(out["vramTotal"], 536870912 + 25753026560)
        self.assertEqual(out["ramUsed"], (32668940 - 20000000) * 1024)
        self.assertEqual(out["vramUsed"], (536870912 + 25753026560) // 4)

    def test_totals_unknown(self):
        out = self.fp.scan()
        self.assertEqual(out["ramTotal"], 0)
        self.assertEqual(out["vramTotal"], 0)
        self.assertEqual(out["ramUsed"], 0)
        self.assertEqual(out["vramUsed"], 0)

    def test_key_includes_start_time(self):
        start = self.fp.add(9200, 900, "brave", "/opt/brave/brave", pss_mb=500, start=424242)
        out = self.fp.scan()
        self.assertIn(f"9200:{start}", out["apps"])


class FakeSys:
    def __init__(self, windows=None):
        self.signals = []
        self.closed = []
        self.windows = windows or []

    def kill(self, pid, sig):
        self.signals.append((pid, sig))

    def clients(self):
        return self.windows

    def close_window(self, address):
        self.closed.append(address)

    def stop_unit(self, unit):
        self.closed.append(("stop", unit))

    def kill_unit(self, unit):
        self.closed.append(("killunit", unit))


class ActionTests(unittest.TestCase):
    def setUp(self):
        self.fp = FakeProc()
        desktop(self.fp)
        self.start = self.fp.add(1000, 900, "brave", "/opt/brave/brave", pss_mb=300)
        self.fp.add(1001, 1000, "brave", "/opt/brave/brave", pss_mb=300)
        self.fp.add(1002, 1001, "brave", "/opt/brave/brave", pss_mb=300)

    def tearDown(self):
        self.fp.cleanup()

    def act(self, action, pid, start, sys=None, self_pid=999999):
        sys = sys or FakeSys()
        res = mh.act(action, pid, start, root=str(self.fp.root), uid=UID, sys=sys, self_pid=self_pid,
                     cgroup_root=str(self.fp.root / "cg"))
        return res, sys

    def test_kill_signals_every_process_root_last(self):
        res, sys = self.act("kill", 1000, self.start)
        self.assertTrue(res["ok"])
        self.assertEqual(sorted(p for p, _ in sys.signals), [1000, 1001, 1002])
        self.assertEqual(sys.signals[-1], (1000, 9))
        self.assertTrue(all(s == 9 for _, s in sys.signals))

    def test_close_closes_windows_then_terms_root(self):
        wins = [{"pid": 1001, "address": "0xabc"}, {"pid": 5555, "address": "0xother"}]
        res, sys = self.act("close", 1000, self.start, FakeSys(wins))
        self.assertTrue(res["ok"])
        self.assertEqual(sys.closed, ["0xabc"])
        self.assertEqual(sys.signals, [(1000, 15)])

    def test_close_refuses_on_starttime_mismatch(self):
        res, sys = self.act("close", 1000, self.start + 1)
        self.assertEqual(res, {"ok": False, "error": "gone"})
        self.assertEqual(sys.signals, [])

    def test_gone_process(self):
        res, sys = self.act("kill", 4242, 1)
        self.assertEqual(res["error"], "gone")
        self.assertEqual(sys.signals, [])

    def test_refuses_non_root_member(self):
        # 1001 is a child of Brave, not a program of its own
        start = 1000 + 1001
        res, sys = self.act("kill", 1001, start)
        self.assertEqual(res["error"], "gone")
        self.assertEqual(sys.signals, [])

    def test_refuses_protected(self):
        for pid in (1, 900, 960, 970):
            res, sys = self.act("kill", pid, 1000 + pid if pid != 1 else 1001)
            self.assertFalse(res["ok"], pid)
            self.assertEqual(sys.signals, [], pid)

    def test_refuses_other_user(self):
        start = self.fp.add(1100, 1, "postgres", "/usr/bin/postgres", uid=0, pss_mb=2000)
        res, sys = self.act("kill", 1100, start)
        self.assertFalse(res["ok"])
        self.assertEqual(sys.signals, [])

    def test_refuses_own_ancestors(self):
        # the helper runs under brave here: it must not kill its own parent chain
        self.fp.add(1003, 1002, "python3", "/usr/bin/python3", pss_mb=1)
        res, sys = self.act("kill", 1000, self.start, self_pid=1003)
        self.assertEqual(res["error"], "protected")
        self.assertEqual(sys.signals, [])

    def test_vanishing_during_kill_is_fine(self):
        class Vanishing(FakeSys):
            def kill(self, pid, sig):
                if pid == 1001:
                    raise ProcessLookupError
                super().kill(pid, sig)
        res, sys = self.act("kill", 1000, self.start, Vanishing())
        self.assertTrue(res["ok"])

    def cgroup(self, path, pids):
        d = self.fp.root / "cg" / path.strip("/")
        d.mkdir(parents=True, exist_ok=True)
        (d / "cgroup.procs").write_text("".join(f"{p}\n" for p in pids))

    def test_whole_service_is_stopped_through_systemd(self):
        unit = "/user.slice/user-1000.slice/user@1000.service/app.slice/app-models.slice/omarchy-agent-local-model-inkling.service"
        start = self.fp.add(3000, 900, "conmon", "/usr/bin/conmon",
                            argv=["/usr/bin/conmon", "-c", "abc", "-n", "omarchy-agent-local-model-inkling-2-mini"],
                            pss_mb=2, cgroup=unit)
        self.fp.add(3001, 3000, "llama-server", "/usr/bin/llama-server", pss_mb=900, cgroup=unit + "/runtime",
                    drm=[{"client": 5, "vram": "17 GiB"}])
        # podman's port forwarder lives in the same service as a program of its own
        self.fp.add(3002, 900, "rootlessport", "/usr/lib/podman/rootlessport", pss_mb=10, cgroup=unit + "/runtime")
        self.cgroup(unit + "/runtime", [3000, 3002])
        self.cgroup(unit + "/libpod-payload-abc", [3001])
        out = self.fp.scan()
        self.assertEqual(out["apps"][out["vram"][0]]["name"], "inkling-2-mini")
        res, sys = self.act("close", 3000, start)
        self.assertTrue(res["ok"])
        self.assertEqual(sys.closed, [("stop", "omarchy-agent-local-model-inkling.service")])
        self.assertEqual(sys.signals, [])
        res, sys = self.act("kill", 3000, start)
        self.assertEqual(sys.closed, [("killunit", "omarchy-agent-local-model-inkling.service"),
                                      ("stop", "omarchy-agent-local-model-inkling.service")])

    def test_shared_service_is_never_stopped(self):
        # Steam started from the session's own service: stopping that unit
        # would end the desktop, so only Steam's processes are signalled.
        unit = "/user.slice/user-1000.slice/user@1000.service/session.slice/wayland-wm@hyprland.desktop.service"
        start = self.fp.add(4000, 960, "steam", "/usr/bin/steam", pss_mb=500, cgroup=unit)
        self.cgroup(unit, [950, 960, 970, 4000])
        res, sys = self.act("close", 4000, start)
        self.assertTrue(res["ok"])
        self.assertEqual(sys.closed, [])
        self.assertEqual(sys.signals, [(4000, 15)])

    def test_service_holding_a_shell_or_the_helper_is_not_stopped(self):
        unit = "/user.slice/user-1000.slice/user@1000.service/app.slice/dev.service"
        start = self.fp.add(5000, 900, "node", "/usr/bin/node", argv=["node", "srv.js"], pss_mb=500, cgroup=unit)
        self.fp.add(5001, 900, "bash", "/usr/bin/bash", pss_mb=5, cgroup=unit)
        self.cgroup(unit, [5000, 5001])
        res, sys = self.act("close", 5000, start)
        self.assertEqual(sys.closed, [])
        self.assertEqual(sys.signals, [(5000, 15)])
        self.cgroup(unit, [5000, 5002])
        self.fp.add(5002, 900, "python3", "/usr/bin/python3", pss_mb=5, cgroup=unit)
        res, sys = self.act("close", 5000, start, self_pid=5002)
        self.assertEqual(sys.closed, [])

    def test_permission_error_reported(self):
        class Denied(FakeSys):
            def kill(self, pid, sig):
                raise PermissionError
        res, _ = self.act("close", 1000, self.start, Denied())
        self.assertEqual(res, {"ok": False, "error": "denied"})


class FloorsTests(unittest.TestCase):
    """Floors.js, the settings stepper, run under node when there is one."""

    def run_js(self, expr):
        import subprocess
        node = shutil.which("node")
        if not node:
            self.skipTest("no node")
        src = (HERE.parent / "Floors.js").read_text().replace(".pragma library", "")
        p = subprocess.run([node, "-e", src + "\nconsole.log(JSON.stringify(" + expr + "))"],
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)

    def test_ladder_grows_and_stops_at_the_machine(self):
        steps = self.run_js("ladder(32 * 1024)")
        self.assertEqual(steps[:11], [50, 75, 100, 150, 200, 250, 300, 400, 500, 600, 750])
        self.assertEqual(steps[11:20], [1024, 1280, 1536, 2048, 2560, 3072, 4096, 5120, 6144])
        self.assertEqual(steps[-1], 32 * 1024)
        self.assertEqual(steps, sorted(set(steps)))

    def test_ladder_reaches_terabytes(self):
        steps = self.run_js("ladder(3 * 1024 * 1024)")
        self.assertGreaterEqual(steps[-1], 3 * 1024 * 1024)
        self.assertLess(len(steps), 60)

    def test_click_steps_one(self):
        self.assertEqual(self.run_js("step(300, 1, 1, 32768)"), 400)
        self.assertEqual(self.run_js("step(300, -1, 1, 32768)"), 250)
        self.assertEqual(self.run_js("step(333, 1, 1, 32768)"), 400)
        self.assertEqual(self.run_js("step(333, -1, 1, 32768)"), 300)
        self.assertEqual(self.run_js("step(750, 1, 1, 32768)"), 1024)

    def test_modifiers_multiply(self):
        self.assertEqual(self.run_js("factor(true, false)"), 2)
        self.assertEqual(self.run_js("factor(false, true)"), 10)
        self.assertEqual(self.run_js("factor(true, true)"), 100)
        self.assertEqual(self.run_js("step(300, 1, 2, 32768)"), 600)
        self.assertEqual(self.run_js("step(300, 1, 10, 32768)"), 3072)
        self.assertEqual(self.run_js("step(300, 1, 100, 32768)"), 32768)  # capped at the machine
        self.assertEqual(self.run_js("step(3072, -1, 10, 32768)"), 300)

    def test_edges_hold(self):
        self.assertEqual(self.run_js("step(50, -1, 100, 32768)"), 0)
        self.assertEqual(self.run_js("step(75, -1, 100, 32768)"), 50)
        self.assertEqual(self.run_js("step(32768, 1, 1, 32768)"), 32768)
        self.assertEqual(self.run_js("step(NaN, 1, 1, 0)"), 400)
        self.assertEqual(self.run_js("step(1e12, -1, 1, 1024)"), 1024)

    def test_off_below_the_lowest(self):
        self.assertEqual(self.run_js("step(50, -1, 1, 32768)"), 0)
        self.assertEqual(self.run_js("step(50, -1, 1, 32768, true)"), 50)  # holding doesn't turn it off
        self.assertEqual(self.run_js("step(0, -1, 1, 32768)"), 0)
        self.assertEqual(self.run_js("step(0, 1, 10, 32768)"), 50)

    def test_units(self):
        self.assertEqual(self.run_js("unitOf(300)"), [300, "mb"])
        self.assertEqual(self.run_js("unitOf(1536)"), [1.5, "gb"])
        self.assertEqual(self.run_js("unitOf(2 * 1024 * 1024)"), [2, "tb"])
        self.assertEqual(self.run_js("decimals(1.25)"), 2)
        self.assertEqual(self.run_js("decimals(3)"), 0)


class CliTests(unittest.TestCase):
    def run_cli(self, *args):
        import subprocess
        return subprocess.run(["python3", "-I", str(HELPER), *args], capture_output=True, text=True, timeout=30)

    def test_cli_list_is_json(self):
        p = self.run_cli("list")
        self.assertEqual(p.returncode, 0, p.stderr)
        out = json.loads(p.stdout)
        self.assertIn("ram", out)
        self.assertIn("vram", out)

    def test_cli_thresholds(self):
        p = self.run_cli("list", "--ram-min", "0", "--vram-min", "999999")
        self.assertEqual(p.returncode, 0, p.stderr)
        out = json.loads(p.stdout)
        self.assertEqual(out["vram"], [])
        for args in (["list", "--ram-min"], ["list", "--ram-min", "-5"], ["list", "--ram-min", "1e9"],
                     ["list", "--bogus", "5"], ["list", "--ram-min", "99999999999"]):
            p = self.run_cli(*args)
            self.assertEqual(p.returncode, 2, args)

    def test_cli_rejects_bad_numbers(self):
        for args in (["close", "abc", "1"], ["kill", "-1", "5"], ["kill", "1", "x"],
                     ["kill", "1"], ["kill", "0", "0"], ["explode", "1", "1"], []):
            p = self.run_cli(*args)
            self.assertEqual(p.returncode, 2, args)
            self.assertFalse(json.loads(p.stdout)["ok"], args)

    def test_cli_refuses_pid_1(self):
        p = self.run_cli("kill", "1", "1")
        self.assertEqual(p.returncode, 2)
        self.assertFalse(json.loads(p.stdout)["ok"])


if __name__ == "__main__":
    unittest.main()
