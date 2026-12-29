"""Tests der offenen Sicherung (rsync). Die Läufe mit echtem rsync nur unter Linux."""
import os
os.environ["HORTL_LANG"] = "de"  # Tests prüfen die deutschen Originaltexte
import shutil
import sys
import unittest
from datetime import datetime, timedelta
from unittest import mock

from hortl import backup as bk
from hortl import plain
from hortl.menus import databackup
from hortl.model import BackupJob, Config, Share
from hortl.system import System

from test_backup import FakeSystem, TempCase, done

STATS = """
Number of files: 1,234 (reg: 1,200, dir: 34)
Number of created files: 1,234 (reg: 1,200, dir: 34)
Number of regular files transferred: 7
Total file size: 9,876,543 bytes
Total transferred file size: 1,024 bytes
"""


class RulesTest(unittest.TestCase):
    def test_keep(self):
        day = datetime(2026, 12, 29, 3, 0)
        ids = [(day - timedelta(days=n)).strftime("%Y-%m-%d_%H%M%S") for n in range(100)]
        kept = plain.keep(ids, 7, 4, 3)
        self.assertTrue(set(ids[:7]) <= kept)
        self.assertIn("2026-11-30_030000", kept)
        self.assertIn("2026-10-31_030000", kept)
        self.assertNotIn("2026-09-30_030000", kept)
        self.assertIn("2026-12-20_030000", kept)              # Sonntag der Vorwoche
        self.assertEqual(plain.keep(["2026-12-29_030000", "2026-12-29_120000"], 1, 0, 0), {"2026-12-29_120000"})

    def test_parse_stats(self):
        self.assertEqual(plain.parse_stats(STATS), {"files": 1200, "new": 7, "bytes": 9876543, "new_bytes": 1024})
        self.assertEqual(plain.parse_stats("")["files"], 0)

    def test_cmd_excludes_own_target(self):
        job = BackupJob("p", "usb", "/srv/daten/hortl-sicherung", plain=True)
        self.assertIn("/hortl-sicherung", plain.rsync_cmd(job, "/srv/daten", "/x", None))

    def test_schedule(self):
        job = BackupJob("p", "usb", "/x", time="04:00", weekly=True)
        self.assertEqual(bk.schedule_label(job), "sonntags 04:00")
        self.assertIn("OnCalendar=Sun *-*-* 04:00:00", bk.timer_unit(job))
        self.assertTrue(bk.monthly_due(job, datetime(2027, 1, 3)))
        self.assertFalse(bk.monthly_due(job, datetime(2027, 1, 10)))
        job.weekly = False
        self.assertFalse(bk.monthly_due(job, datetime(2027, 1, 3)))


class PlainMenuTest(TempCase):
    def test_create_plain_job(self):
        class MenuSystem(FakeSystem):
            def mounts(self): return [{"target": "/mnt/usb", "source": "/dev/sda1", "fstype": "ext4", "uuid": "U1"}]
            def in_fstab(self, target, uuid): return True
            def free_space(self, path): return 10 ** 12
        from hortl.app import App
        from hortl.apply import Paths
        from test_menus import ScriptedUI
        t = self.tmp.name
        sys_ = MenuSystem()
        self.cfg.backup_jobs = []
        ui = ScriptedUI([("radio", "usb"), ("input", "lokal"), ("menu", "/mnt/usb"), ("radio", "offen"),
                         ("radio", "alle"), ("yesno", True), ("radio", "taeglich"), ("input", "03:00"), ("yesno", False)])
        app = App(ui, sys_, Paths(config_json=os.path.join(t, "c.json"), smb_conf=os.path.join(t, "s.conf"),
                                  backup_dir=os.path.join(t, "bk")), self.cfg, self.bp)
        databackup.create(app)
        job = Config.load(os.path.join(t, "c.json")).find_job("lokal")
        self.assertEqual((job.plain, job.weekly, job.location), (True, False, "/mnt/usb/hortl-sicherung"))
        self.assertFalse(any(c[0] == "restic" for c in sys_.calls))
        self.assertFalse(os.path.exists(self.bp.key_file("lokal")))
        self.assertIn("unverschlüsselt", databackup.status_text(app, job))


class ShareTest(TempCase):
    """Die Sicherung selbst als Share: nur lesen, Rechte unberührt, nicht mitsichern."""

    def make(self, answers):
        from hortl.app import App
        from hortl.apply import Paths
        from hortl.model import User
        from test_menus import RecordingSystem, ScriptedUI
        t = self.tmp.name
        self.job = BackupJob("lokal", "usb", os.path.join(t, "platte", "hortl-sicherung").replace(os.sep, "/"), plain=True)
        os.makedirs(self.job.location)
        self.cfg.backup_jobs = [self.job]
        self.cfg.users = [User("anna"), User("bernd")]
        self.conf = os.path.join(t, "smb.conf")
        self.cfg.globals.netbios_name = "SERVER"
        return App(ScriptedUI(answers), RecordingSystem(),
                   Paths(config_json=os.path.join(t, "c.json"), smb_conf=self.conf, backup_dir=os.path.join(t, "bk"),
                         local_include=os.path.join(t, "fehlt")), self.cfg, self.bp)

    def section(self):
        with open(self.conf, encoding="utf-8") as fh:
            return (fh.read().split("[Sicherung]") + [""])[1].split("\n[")[0]

    def test_share_is_read_only_and_can_be_removed(self):
        app = self.make([("checklist", ["bernd"]), ("input", "Sicherung"), ("checklist", [])])
        databackup.share_menu(app, self.job)
        text = self.section()
        self.assertIn("valid users = bernd", text)
        self.assertIn("read only = yes", text)
        self.assertNotIn("write list", text)
        self.assertFalse(any(c[0] == "prepare_dir" for c in app.system.calls))
        self.assertIn("\\\\SERVER\\Sicherung", app.ui.messages[-1])
        databackup.share_menu(app, self.job)
        self.assertEqual(self.section(), "")

    def test_never_writable_never_touched_never_backed_up(self):
        from hortl.menus import shares, status
        app = self.make([("yesno", True)])
        share = Share("Sicherung", self.job.location + "/", guest=True, guest_write=True, access={"bernd": "write"})
        app.cfg.shares.append(share)
        self.assertTrue(app.commit())
        self.assertIn("read only = yes", self.section())
        self.assertNotIn("write list", self.section())
        shares.prepare_dir(app, share)
        status.repair_dirs(app)
        touched = [c[1] for c in app.system.calls if c[0] == "prepare_dir"]
        self.assertEqual(touched, [self.share_dir])
        self.assertNotIn(share.path, bk.backup_sources(app.cfg, self.job)[0])
        self.assertNotIn(share.path, bk.backup_sources(app.cfg, BackupJob("c", "cloud", "x", remote="pc"))[0])
        self.assertNotIn(share.path, plain._share_dirs(app.cfg, self.job)[0])
        self.assertFalse(app.cfg.in_backup(self.job.location + "-anders"))


@unittest.skipUnless(sys.platform == "linux" and shutil.which("rsync"), "braucht Linux mit rsync")
class RealRsyncTest(TempCase):
    def setUp(self):
        super().setUp()
        t = self.tmp.name
        self.other = os.path.join(t, "srv", "anna")
        os.makedirs(os.path.join(self.share_dir, "Fotos", "Urlaub ä"))
        os.makedirs(os.path.join(self.share_dir, "innen"))
        os.makedirs(self.other)
        self.put("Fotos/Urlaub ä/a[1].jpg", b"A" * 5000)
        self.put("b.txt", b"b1")
        self.put("innen/x.txt", b"x")
        self.put(".recycle/weg.txt", b"weg")
        os.symlink("b.txt", os.path.join(self.share_dir, "link"))
        with open(os.path.join(self.other, "h.txt"), "w") as fh:
            fh.write("anna")
        self.conf = os.path.join(t, "etc")
        os.makedirs(self.conf)
        with open(os.path.join(self.conf, "geheim"), "w") as fh:
            fh.write("k")
        self.cfg = Config(shares=[Share("Familie", self.share_dir), Share("anna", self.other),
                                  Share("innen", os.path.join(self.share_dir, "innen"))])
        self.job = BackupJob("lokal", "usb", os.path.join(t, "platte", "hortl-sicherung"), plain=True)
        self.sys = System()
        for target, value in ((mock.patch.object(bk, "check_usb", lambda *a: None), 0),
                              (mock.patch.object(bk, "CONFIG_SOURCES", (self.conf,)), 0)):
            target.start()
            self.addCleanup(target.stop)
        self.t0 = datetime.now().replace(day=10, hour=3, minute=0, second=0, microsecond=0)

    def put(self, name, data):
        path = os.path.join(self.share_dir, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".neu", "wb") as fh:
            fh.write(data)
        os.replace(path + ".neu", path)

    def go(self, days=0, now=None):
        return bk.run_job(self.cfg, self.job, self.bp, self.sys, now=now or self.t0 + timedelta(days=days), log=lambda *_: None)

    def snap(self, n=0):
        return os.path.join(self.job.location, plain.snapshots(self.job)[n]["id"])

    def test_two_runs_share_unchanged_files(self):
        ok, msg = self.go()
        self.assertTrue(ok, msg)
        self.put("b.txt", b"b2-neu")
        os.remove(os.path.join(self.share_dir, "innen", "x.txt"))
        ok, msg = self.go(1)
        self.assertTrue(ok, msg)
        self.assertTrue(msg.startswith("1 neue oder geänderte"), msg)
        new, old = self.snap(0), self.snap(1)
        inode = lambda s, f: os.stat(os.path.join(s, "Familie", f)).st_ino
        self.assertEqual(inode(new, "Fotos/Urlaub ä/a[1].jpg"), inode(old, "Fotos/Urlaub ä/a[1].jpg"))
        self.assertNotEqual(inode(new, "b.txt"), inode(old, "b.txt"))
        with open(os.path.join(old, "Familie", "b.txt")) as fh:
            self.assertEqual(fh.read(), "b1")                 # früherer Stand unverändert
        self.assertTrue(os.path.exists(os.path.join(old, "Familie", "innen", "x.txt")))
        self.assertFalse(os.path.exists(os.path.join(new, "Familie", "innen", "x.txt")))
        self.assertFalse(os.path.exists(os.path.join(new, "Familie", ".recycle")))
        self.assertTrue(os.path.islink(os.path.join(new, "Familie", "link")))
        self.assertFalse(os.path.exists(os.path.join(new, "innen")))   # nicht doppelt
        self.assertEqual(os.stat(os.path.join(new, plain.CONFIG_DIR)).st_mode & 0o777, 0o700)
        self.assertTrue(os.path.exists(os.path.join(new, plain.CONFIG_DIR) + self.conf + "/geheim"))
        self.assertFalse(os.path.exists(os.path.join(self.job.location, plain.PARTIAL)))

    def test_first_run_resumes_and_later_runs_start_clean(self):
        work = os.path.join(self.job.location, plain.PARTIAL)
        os.makedirs(os.path.join(work, "Familie"))
        with open(os.path.join(work, "Familie", "alt.txt"), "w") as fh:
            fh.write("gibt es nicht mehr")
        self.assertEqual(plain.snapshots(self.job), [])
        self.assertTrue(self.go()[0])
        self.assertFalse(os.path.exists(os.path.join(self.snap(), "Familie", "alt.txt")))
        os.makedirs(work)
        with open(os.path.join(work, "rest"), "w"):
            pass
        self.assertTrue(self.go(1)[0])
        self.assertFalse(os.path.exists(os.path.join(self.snap(), "rest")))

    def test_failed_rsync_leaves_no_snapshot(self):
        self.assertTrue(self.go()[0])
        real = self.sys.run
        self.sys.run = lambda cmd, **kw: done(11, "", "No space left on device") if cmd[0] == "rsync" else real(cmd, **kw)
        ok, msg = self.go(1)
        self.assertFalse(ok)
        self.assertIn("No space left", msg)
        self.assertEqual(len(plain.snapshots(self.job)), 1)
        self.assertFalse(bk.load_status(self.bp, "lokal")["ok"])

    def test_retention_removes_only_own_snapshots(self):
        self.job.keep_daily, self.job.keep_weekly, self.job.keep_monthly = 2, 0, 0
        os.makedirs(os.path.join(self.job.location, "2020-01-01_000000"))      # fremder Ordner ohne Angaben
        for n in range(4):
            self.assertTrue(self.go(n)[0])
        self.assertEqual(len(plain.snapshots(self.job)), 2)
        self.assertTrue(os.path.isdir(os.path.join(self.job.location, "2020-01-01_000000")))
        with open(os.path.join(self.snap(), "Familie", "b.txt")) as fh:
            self.assertEqual(fh.read(), "b1")

    def test_restore_whole_share_folder_file_and_nested_share(self):
        self.go()
        snaps = bk.list_snapshots(self.job, self.bp, self.sys)
        self.assertEqual(sorted(snaps[0]["paths"]), sorted(s.path for s in self.cfg.shares))
        self.assertEqual(bk.snapshot_label(snaps[0]), self.t0.strftime("%d.%m.%Y %H:%M"))
        inner = os.path.join(self.share_dir, "innen")
        for n, (path, check) in enumerate([(self.share_dir, "daten/b.txt"), (self.share_dir + "/Fotos/Urlaub ä", "Urlaub ä/a[1].jpg"),
                                           (self.share_dir + "/b.txt", "b.txt"), (inner, "innen/x.txt")]):
            final = os.path.join(self.share_dir, f"Wiederhergestellt_{n}")
            ok, target = bk.restore(self.job, self.bp, self.sys, snaps[0]["id"], path, self.share_dir, final)
            self.assertTrue(ok, target)
            self.assertTrue(os.path.exists(os.path.join(final, check)), check)
        copy = os.path.join(self.share_dir, "Wiederhergestellt_2", "b.txt")
        self.assertNotEqual(os.stat(copy).st_ino, os.stat(os.path.join(self.snap(), "Familie", "b.txt")).st_ino)
        final = os.path.join(self.share_dir, "nix")
        self.assertFalse(bk.restore(self.job, self.bp, self.sys, snaps[0]["id"], self.share_dir + "/fehlt", self.share_dir, final)[0])
        self.assertFalse(os.path.exists(final))

    def test_verify_finds_damage(self):
        self.go()
        ok, msg = bk.verify_sample(self.cfg, self.job, self.bp, self.sys)
        self.assertTrue(ok, msg)
        victim = os.path.join(self.snap(), "Familie", "b.txt")
        stat = os.stat(victim)
        with open(victim, "wb") as fh:
            fh.write(b"XX")
        os.utime(victim, (stat.st_atime, stat.st_mtime))
        ok, msg = bk.verify_sample(self.cfg, self.job, self.bp, self.sys)
        self.assertFalse(ok)
        self.assertIn("weicht vom Original ab", msg)
        os.remove(victim)
        self.assertIn("fehlen Dateien", bk.verify_sample(self.cfg, self.job, self.bp, self.sys)[1])

    def test_monthly_run_verifies(self):
        self.assertTrue(self.go(now=self.t0.replace(day=1))[0])
        self.assertTrue(bk.load_verify(self.bp, "lokal")["ok"])

    def test_second_run_at_same_time_is_refused(self):
        import fcntl
        os.makedirs(self.job.location)
        with open(os.path.join(self.job.location, ".sperre"), "w") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            ok, msg = self.go()
        self.assertFalse(ok)
        self.assertIn("läuft gerade", msg)


if __name__ == "__main__":
    unittest.main()
