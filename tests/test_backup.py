"""Tests der Datensicherung (restic/rclone) ohne echte Programme."""
import os
os.environ["HORTL_LANG"] = "de"  # Tests prüfen die deutschen Originaltexte
import base64
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime
from types import SimpleNamespace
from unittest import mock

from hortl import backup as bk
from hortl.__main__ import backup_cli
from hortl.app import App
from hortl.apply import Paths
from hortl.menus import databackup
from hortl.model import BackupJob, Config, Share

from test_menus import ScriptedUI


def done(rc=0, out="", err=""):
    return subprocess.CompletedProcess([], rc, out, err)


class FakeSystem:
    """Nimmt Befehle entgegen; Antworten für restic kommen aus `responses`."""

    dry_run = False

    def __init__(self, responses=None, uuid="U1"):
        self.responses = responses or {}
        self.calls = []
        self.uuid = uuid
        self.files = {}

    def which(self, name):
        return "/usr/bin/" + name

    def run(self, cmd, env=None, mutating=True):
        self.calls.append(list(cmd))
        key = " ".join(cmd[:2])
        if cmd[0] == "mkdir":
            os.makedirs(cmd[-1], exist_ok=True)
        elif cmd[0] == "mv":
            shutil.move(cmd[1], cmd[2])
        elif cmd[0] == "rm":
            shutil.rmtree(cmd[-1], ignore_errors=True)
        resp = self.responses.get(key, done())
        return resp(cmd) if callable(resp) else resp

    def run_input(self, cmd, text):
        self.calls.append(list(cmd))
        self.stdin = text
        return done(0, "OBSCURED\n")

    def fs_uuid(self, path):
        return self.uuid

    def write_file(self, path, content, mode=0o644):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(content)
        self.files[path] = content

    def remove_file(self, path):
        self.calls.append(["remove", path])
        if os.path.exists(path):
            os.remove(path)

    def __getattr__(self, name):  # systemd-Aufrufe usw. protokollieren
        def record(*args, **kw):
            self.calls.append([name, *args])
        return record


class TempCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        b = self.tmp.name
        self.bp = bk.BackupPaths(key_dir=os.path.join(b, "keys"), state_dir=os.path.join(b, "state"),
                                 rclone_conf=os.path.join(b, "rclone.conf"),
                                 unit_dir=os.path.join(b, "units"), binary="/usr/local/sbin/hortl")
        self.share_dir = os.path.join(b, "srv", "daten")
        os.makedirs(self.share_dir)
        self.cfg = Config(shares=[Share("daten", self.share_dir), Share("fotos", "/srv/fotos")])
        self.usb = BackupJob("usb", "usb", "/mnt/backup/hortl-backup", disk_uuid="U1")
        self.cloud = BackupJob("pcloud", "cloud", "Backups/pi", remote="pc", upload_limit=500)
        self.cfg.backup_jobs = [self.usb, self.cloud]

    def tearDown(self):
        self.tmp.cleanup()

    def write_key(self, job):
        os.makedirs(self.bp.key_dir, exist_ok=True)
        with open(self.bp.key_file(job.name), "w") as fh:
            fh.write("geheim\n")


class CommandTest(TempCase):
    def test_repository_and_env(self):
        self.assertEqual(bk.repository(self.usb), "/mnt/backup/hortl-backup")
        self.assertEqual(bk.repository(self.cloud), "rclone:pc:Backups/pi")
        env = bk.restic_env(self.cloud, self.bp)
        self.assertEqual(env["RESTIC_PASSWORD_FILE"], self.bp.key_file("pcloud"))
        self.assertEqual(env["RCLONE_CONFIG"], self.bp.rclone_conf)

    def test_backup_cmd(self):
        cmd = bk.backup_cmd(self.usb, ["/srv/a"])
        self.assertEqual(cmd[:2], ["restic", "backup"])
        self.assertIn("/mnt/backup/hortl-backup", cmd)       # Repo ausgeschlossen
        self.assertIn(".recycle", cmd)
        self.assertNotIn("--limit-upload", cmd)
        self.assertEqual(cmd[-1], "/srv/a")
        cloud = bk.backup_cmd(self.cloud, ["/srv/a"])
        self.assertEqual(cloud[cloud.index("--limit-upload") + 1], "500")

    def test_forget_cmd(self):
        cmd = bk.forget_cmd(self.usb, prune=False)
        self.assertNotIn("--prune", cmd)
        self.assertEqual(cmd[cmd.index("--keep-monthly") + 1], "12")
        self.assertIn("--prune", bk.forget_cmd(self.usb, prune=True))

    def test_sources(self):
        sources, warnings = bk.backup_sources(self.cfg, self.usb)
        self.assertEqual(sources[:2], [self.share_dir, "/srv/fotos"])
        self.assertIn("/var/lib/samba/private", sources)
        job = BackupJob("x", "usb", "/m", shares=["fotos", "weg"], include_config=False)
        sources, warnings = bk.backup_sources(self.cfg, job)
        self.assertEqual(sources, ["/srv/fotos"])
        self.assertEqual(len(warnings), 1)

    def test_parse_summary(self):
        out = ('{"message_type":"status","percent_done":0.5}\n'
               '{"message_type":"summary","files_new":3,"files_changed":1,'
               '"data_added":1048576,"total_files_processed":10,"total_bytes_processed":5000}\n')
        summary = bk.parse_summary(out)
        self.assertEqual(summary["files_new"], 3)
        self.assertIn("+1.0 MB", bk.summary_text(summary))
        self.assertEqual(bk.parse_summary("kaputt"), {})

    def test_units(self):
        self.assertIn("OnCalendar=*-*-* 03:00:00", bk.timer_unit(self.usb))
        self.assertIn("Persistent=true", bk.timer_unit(self.usb))
        self.assertIn("ExecStart=/usr/local/sbin/hortl backup run %i", bk.service_unit(self.bp))


class TokenTest(unittest.TestCase):
    TOKEN = '{"access_token":"abc","token_type":"bearer","expiry":"0001-01-01T00:00:00Z"}'

    def test_plain_json_with_arrows(self):
        text = f"Paste the following into your remote machine --->\n{self.TOKEN}\n<---End paste"
        token, host = bk.parse_token(text)
        self.assertEqual(json.loads(token)["access_token"], "abc")
        self.assertIsNone(host)

    def test_base64_block_with_hostname(self):
        blob = json.dumps({"token": self.TOKEN, "hostname": "eapi.pcloud.com"})
        text = base64.urlsafe_b64encode(blob.encode()).decode().rstrip("=")
        token, host = bk.parse_token(text)
        self.assertEqual(host, "eapi.pcloud.com")
        self.assertEqual(json.loads(token)["access_token"], "abc")

    def test_invalid(self):
        for bad in ("", "@@@", '{"foo": 1}', base64.b64encode(b"keinjson").decode()):
            with self.assertRaises(ValueError, msg=bad):
                bk.parse_token(bad)


class RemoteTest(TempCase):
    def test_add_and_list_pcloud_remote(self):
        with open(self.bp.rclone_conf, "w") as fh:
            fh.write("[gdrive]\ntype = drive\n")
        sys_ = FakeSystem()
        bk.add_pcloud_remote(self.bp, sys_, "pc", TokenTest.TOKEN, "eapi.pcloud.com")
        self.assertEqual(bk.pcloud_remotes(self.bp), ["pc"])
        with open(self.bp.rclone_conf) as fh:
            content = fh.read()
        self.assertIn("[gdrive]", content)
        self.assertIn("hostname = eapi.pcloud.com", content)


class CloudRemoteTest(TempCase):
    def test_migrates_pcloud_jobs_from_1x(self):
        data = Config(backup_jobs=[BackupJob("alt", "usb", "/mnt/b")]).to_dict()
        data["backup_jobs"].append({"name": "pc", "kind": "pcloud", "location": "B", "remote": "pc"})
        cfg = Config.from_dict(data)
        self.assertEqual(cfg.find_job("pc").kind, "cloud")
        self.assertTrue(bk.is_cloud(cfg.find_job("pc")))
        self.assertFalse(bk.is_cloud(cfg.find_job("alt")))

    def test_remotes_and_labels(self):
        sys_ = FakeSystem()
        bk.add_remote(self.bp, sys_, "gdrive", bk.token_remote_options("drive", TokenTest.TOKEN))
        bk.add_remote(self.bp, sys_, "box", {"type": "sftp", "host": "h", "user": "u", "pass": "x"})
        self.assertEqual(bk.remotes(self.bp), [("gdrive", "drive"), ("box", "sftp")])
        job = BackupJob("g", "cloud", "Backups/pi", remote="gdrive")
        self.assertEqual(bk.job_label(job, self.bp), "Google Drive")
        self.assertEqual(bk.job_label(self.usb, self.bp), "USB-Platte")
        self.assertEqual(bk.repository(job), "rclone:gdrive:Backups/pi")
        self.assertEqual(bk.provider_name("unbekannt"), "unbekannt")
        with open(self.bp.rclone_conf) as fh:
            content = fh.read()
        self.assertIn("scope = drive", content)
        with self.assertRaises(ValueError):
            bk.add_remote(self.bp, sys_, "gdrive", {"type": "drive"})
        bk.remove_remote(self.bp, sys_, "gdrive")
        self.assertEqual(bk.remotes(self.bp), [("box", "sftp")])

    def test_token_options(self):
        self.assertEqual(bk.token_remote_options("pcloud", "T", None)["hostname"],
                         bk.PCLOUD_HOSTS["eu"])
        self.assertEqual(bk.token_remote_options("dropbox", "T"), {"type": "dropbox", "token": "T"})

    def test_parse_remote_block(self):
        name, opts = bk.parse_remote_block(
            "[onedrive]\ntype = onedrive\ntoken = {\"a\":1}\ndrive_id = ABC\ndrive_type = personal\n")
        self.assertEqual(name, "onedrive")
        self.assertEqual(opts["drive_type"], "personal")
        self.assertEqual(opts["token"], '{"a":1}')
        for bad in ("type = s3", "[a]\nfoo = 1", "[a]\ntype = s3\n[b]\ntype = b2", "[a"):
            with self.assertRaises(ValueError, msg=bad):
                bk.parse_remote_block(bad)

    def test_obscure_uses_stdin(self):
        sys_ = FakeSystem()
        self.assertEqual(bk.obscure(sys_, "geheim"), "OBSCURED")
        self.assertEqual(sys_.calls[-1], ["rclone", "obscure", "-"])
        self.assertEqual(sys_.stdin, "geheim")


class SyncUnitsTest(TempCase):
    def test_writes_enables_and_removes_stale(self):
        os.makedirs(self.bp.unit_dir)
        stale = os.path.join(self.bp.unit_dir, bk.timer_name("alt"))
        open(stale, "w").close()
        self.cloud.enabled = False
        sys_ = FakeSystem()
        bk.sync_units(self.cfg, self.bp, sys_)
        self.assertTrue(os.path.exists(os.path.join(self.bp.unit_dir, bk.SERVICE_TEMPLATE)))
        self.assertTrue(os.path.exists(os.path.join(self.bp.unit_dir, bk.timer_name("usb"))))
        self.assertFalse(os.path.exists(stale))
        self.assertIn(["enable_service", bk.timer_name("usb")], sys_.calls)
        self.assertIn(["disable_service", bk.timer_name("pcloud")], sys_.calls)
        self.assertIn(["disable_service", bk.timer_name("alt")], sys_.calls)


class RunJobTest(TempCase):
    SUMMARY = '{"message_type":"summary","files_new":2,"data_added":10}\n'
    MONDAY = datetime(2026, 12, 14, 3, 0)

    def run_job(self, job, sys_, now=None):
        with mock.patch.object(bk, "mount_root", return_value="/mnt/backup"):
            return bk.run_job(self.cfg, job, self.bp, sys_, now=now or self.MONDAY, log=lambda m: None)

    def test_success_writes_status(self):
        self.write_key(self.usb)
        sys_ = FakeSystem({"restic backup": done(0, self.SUMMARY)})
        ok, msg = self.run_job(self.usb, sys_)
        self.assertTrue(ok, msg)
        self.assertIn("2 neue", msg)
        status = bk.load_status(self.bp, "usb")
        self.assertTrue(status["ok"])
        forget = next(c for c in sys_.calls if c[:2] == ["restic", "forget"])
        self.assertNotIn("--prune", forget)                         # Montag: kein prune
        self.assertFalse(any(c[:2] == ["restic", "check"] for c in sys_.calls))
        self.assertEqual(bk.failed_jobs(self.cfg, self.bp), [])

    def test_unlock_before_backup(self):
        self.write_key(self.usb)
        sys_ = FakeSystem()
        self.run_job(self.usb, sys_)
        restic = [c[1] for c in sys_.calls if c[0] == "restic"]
        self.assertEqual(restic[:2], ["unlock", "backup"])
        self.assertIn(["restic", "unlock"], sys_.calls)   # nie --remove-all

    def test_unlock_failure_does_not_stop_backup(self):
        self.write_key(self.usb)
        ok, msg = self.run_job(self.usb, FakeSystem({
            "restic unlock": done(1, "", "x"), "restic backup": done(0, self.SUMMARY)}))
        self.assertTrue(ok, msg)

    def test_progress_messages_are_limited(self):
        fps = float(bk.restic_env(self.cloud, self.bp)["RESTIC_PROGRESS_FPS"])
        self.assertTrue(0 < fps <= 0.1)   # sonst läuft bei langen Uploads der Speicher voll

    def test_sunday_prune_and_monthly_check(self):
        self.write_key(self.usb)
        sys_ = FakeSystem()
        self.run_job(self.usb, sys_, now=datetime(2026, 11, 1, 3, 0))  # Sonntag, der 1.
        forget = next(c for c in sys_.calls if c[:2] == ["restic", "forget"])
        self.assertIn("--prune", forget)
        self.assertTrue(any(c[:2] == ["restic", "check"] for c in sys_.calls))
        self.assertTrue(any(c[:2] == ["restic", "snapshots"] for c in sys_.calls))  # Stichprobe

    def test_usb_not_mounted(self):
        self.write_key(self.usb)
        sys_ = FakeSystem()
        with mock.patch.object(bk, "mount_root", return_value="/"):
            ok, msg = bk.run_job(self.cfg, self.usb, self.bp, sys_, log=lambda m: None)
        self.assertFalse(ok)
        self.assertIn("nicht eingehängt", msg)
        self.assertFalse(any(c[0] == "restic" for c in sys_.calls))
        self.assertEqual(bk.failed_jobs(self.cfg, self.bp), ["usb"])

    def test_wrong_disk(self):
        self.write_key(self.usb)
        ok, msg = self.run_job(self.usb, FakeSystem(uuid="ANDERE"))
        self.assertFalse(ok)
        self.assertIn("andere Platte", msg)

    def test_missing_key(self):
        ok, msg = self.run_job(self.usb, FakeSystem())
        self.assertFalse(ok)
        self.assertIn("Schlüsseldatei", msg)

    def test_partial_and_failure(self):
        self.write_key(self.cloud)
        ok, msg = self.run_job(self.cloud, FakeSystem({"restic backup": done(3, self.SUMMARY)}))
        self.assertTrue(ok)
        self.assertIn("nicht gelesen", msg)
        ok, msg = self.run_job(self.cloud, FakeSystem({"restic backup": done(1, "", "Fatal: kaputt")}))
        self.assertFalse(ok)
        self.assertIn("Fatal: kaputt", msg)


class RepositoryTest(TempCase):
    def test_init_states(self):
        exists = FakeSystem({"restic cat": done(0)})
        self.assertEqual(bk.init_repository(self.usb, self.bp, exists)[0], "exists")
        wrong = FakeSystem({"restic cat": done(1, "", "Fatal: wrong password or no key found")})
        self.assertEqual(bk.init_repository(self.usb, self.bp, wrong)[0], "wrong_key")
        new = FakeSystem({"restic cat": done(1, "", "Is there a repository at the following location?")})
        self.assertEqual(bk.init_repository(self.usb, self.bp, new)[0], "created")
        self.assertIn(["restic", "init"], new.calls)
        err = FakeSystem({"restic cat": done(1), "restic init": done(1, "", "permission denied")})
        self.assertEqual(bk.init_repository(self.usb, self.bp, err), ("error", "permission denied"))

    def test_ensure_key_only_once(self):
        sys_ = FakeSystem()
        self.assertTrue(bk.ensure_key(self.usb, self.bp, sys_))
        key = bk.read_key(self.usb, self.bp)
        self.assertGreaterEqual(len(key), 40)
        self.assertFalse(bk.ensure_key(self.usb, self.bp, sys_))
        self.assertEqual(bk.read_key(self.usb, self.bp), key)

    def test_snapshots_sorted(self):
        snaps = [{"short_id": "a", "time": "2026-12-01T03:00:00Z"},
                 {"short_id": "b", "time": "2026-12-13T03:00:00Z"}]
        sys_ = FakeSystem({"restic snapshots": done(0, json.dumps(snaps))})
        result = bk.list_snapshots(self.usb, self.bp, sys_)
        self.assertEqual([s["short_id"] for s in result], ["b", "a"])
        self.assertEqual(bk.snapshot_label(result[0]), "13.12.2026 03:00")

    def test_restore_moves_into_new_folder(self):
        include = "/srv/daten/Fotos"

        def fake_restore(cmd):
            target = cmd[cmd.index("--target") + 1]
            os.makedirs(target + include)
            with open(os.path.join(target + include, "bild.jpg"), "w") as fh:
                fh.write("x")
            return done()

        sys_ = FakeSystem({"restic restore": fake_restore})
        final = os.path.join(self.share_dir, "Wiederhergestellt_x")
        ok, result = bk.restore(self.usb, self.bp, sys_, "abc", include, self.share_dir, final)
        self.assertTrue(ok, result)
        self.assertTrue(os.path.exists(os.path.join(final, "Fotos", "bild.jpg")))
        self.assertEqual([n for n in os.listdir(self.share_dir) if n.startswith(".hortl")], [])

    def test_restore_missing_path(self):
        sys_ = FakeSystem({"restic restore": done()})
        ok, msg = bk.restore(self.usb, self.bp, sys_, "abc", "/srv/daten/fehlt",
                             self.share_dir, os.path.join(self.share_dir, "W"))
        self.assertFalse(ok)
        self.assertIn("nicht enthalten", msg)


POSIX_ONLY = unittest.skipIf(os.name == "nt", "restic-Pfade (Ziel + absoluter Pfad) nur unter POSIX")


class VerifyTest(TempCase):
    FUTURE = "2099-01-01T03:00:00.123456789+01:00"   # Stand jünger als alle Dateien
    PAST = "2000-01-01T03:00:00Z"

    def setUp(self):
        super().setUp()
        self.share_dir = self.share_dir.replace(os.sep, "/")
        self.cfg.shares[0].path = self.share_dir
        self.files = {}
        for rel, data in {"a.txt": b"hallo", "Fotos/b.jpg": b"x" * 2000,
                          "Fotos/leer.txt": b"", "Fotos/[muster].txt": b"glob"}.items():
            path = os.path.join(self.share_dir, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as fh:
                fh.write(data)
            self.files[path.replace(os.sep, "/")] = data
        self.write_key(self.usb)

    def ls_output(self):
        lines = [json.dumps({"struct_type": "snapshot", "id": "s1"}),
                 json.dumps({"type": "dir", "path": self.share_dir.replace(os.sep, "/")})]
        lines += [json.dumps({"type": "file", "path": p, "size": len(d)})
                  for p, d in self.files.items()]
        return "\n".join(lines) + "\n"

    def system(self, time=FUTURE, corrupt=False, restore_rc=0):
        snaps = [{"id": "s1", "short_id": "s1", "time": time,
                  "paths": [self.share_dir.replace(os.sep, "/")]}]

        def fake_restore(cmd):
            target = cmd[cmd.index("--target") + 1]
            includes = [cmd[i + 1] for i, c in enumerate(cmd) if c == "--include"]
            self.restored = includes
            for inc in includes:
                dest = target + inc
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                data = self.files[inc]
                with open(dest, "wb") as fh:
                    fh.write(b"y" * len(data) if corrupt else data)
            return done(restore_rc, "", "Fatal: kaputt" if restore_rc else "")

        return FakeSystem({"restic snapshots": done(0, json.dumps(snaps)),
                           "restic ls": done(0, self.ls_output()),
                           "restic restore": fake_restore})

    def leftovers(self):
        return [n for n in os.listdir(self.bp.state_dir) if n.startswith("verify-") and
                not n.endswith(".json")]

    def test_parse_ls(self):
        files = bk.parse_ls(self.ls_output())
        self.assertEqual(len(files), 4)
        self.assertTrue(all("path" in f and "size" in f for f in files))

    def test_pick_sample_filters(self):
        files = bk.parse_ls(self.ls_output()) + [
            {"path": "/anderswo/x", "size": 1},
            {"path": self.share_dir + "/riesig.iso", "size": bk.VERIFY_MAX_FILE + 1}]
        sample = bk.pick_sample(files, [self.share_dir], 10, bk.random.Random(1))
        self.assertEqual(sorted(os.path.basename(f["path"]) for f in sample), ["a.txt", "b.jpg"])  # nicht leer, kein Muster

    @POSIX_ONLY
    def test_ok_and_compared(self):
        ok, msg = bk.verify_sample(self.cfg, self.usb, self.bp, self.system())
        self.assertTrue(ok, msg)
        self.assertIn("2 davon bitgenau", msg)
        self.assertEqual(self.leftovers(), [])
        vf = bk.load_verify(self.bp, "usb")
        self.assertTrue(vf["ok"])
        self.assertEqual(vf["compared"], 2)

    @POSIX_ONLY
    def test_detects_corruption(self):
        ok, msg = bk.verify_sample(self.cfg, self.usb, self.bp, self.system(corrupt=True))
        self.assertFalse(ok)
        self.assertIn("weicht vom Original ab", msg)
        self.assertFalse(bk.load_verify(self.bp, "usb")["ok"])
        self.assertEqual(self.leftovers(), [])

    @POSIX_ONLY
    def test_changed_originals_are_only_read(self):
        ok, msg = bk.verify_sample(self.cfg, self.usb, self.bp,
                                   self.system(time=self.PAST, corrupt=True))
        self.assertTrue(ok, msg)            # Original neuer als der Stand: kein Vergleich
        self.assertIn("0 davon bitgenau", msg)

    @POSIX_ONLY
    def test_restore_failure(self):
        ok, msg = bk.verify_sample(self.cfg, self.usb, self.bp, self.system(restore_rc=1))
        self.assertFalse(ok)
        self.assertIn("kaputt", msg)
        self.assertEqual(self.leftovers(), [])

    def test_no_snapshots(self):
        sys_ = FakeSystem({"restic snapshots": done(0, "[]")})
        ok, msg = bk.verify_sample(self.cfg, self.usb, self.bp, sys_)
        self.assertFalse(ok)
        self.assertIn("noch keinen Sicherungsstand", msg)

    @POSIX_ONLY
    def test_monthly_run_verifies(self):
        sys_ = self.system(corrupt=True)
        with mock.patch.object(bk, "mount_root", return_value="/mnt/backup"):
            ok, msg = bk.run_job(self.cfg, self.usb, self.bp, sys_,
                                 now=datetime(2026, 12, 1, 3, 0), log=lambda m: None)
        self.assertFalse(ok)
        self.assertIn("Probe-Wiederherstellung fehlgeschlagen", msg)

    @POSIX_ONLY
    def test_cli_verify(self):
        paths = Paths(config_json=os.path.join(self.tmp.name, "c.json"))
        self.cfg.save(paths.config_json)
        with redirect_stdout(io.StringIO()) as out:
            rc = backup_cli(SimpleNamespace(action="verify", job="usb"), paths, self.bp, self.system())
        self.assertEqual(rc, 0, out.getvalue())
        with redirect_stdout(io.StringIO()) as out:
            backup_cli(SimpleNamespace(action="status"), paths, self.bp)
        self.assertIn("Letzter Test", out.getvalue())


class CliAndModelTest(TempCase):
    def test_config_roundtrip_with_jobs(self):
        path = os.path.join(self.tmp.name, "c.json")
        self.cfg.save(path)
        again = Config.load(path)
        self.assertEqual(again.find_job("pcloud").upload_limit, 500)
        self.assertEqual(again.to_dict(), self.cfg.to_dict())

    def test_cli_status_and_run(self):
        paths = Paths(config_json=os.path.join(self.tmp.name, "c.json"))
        self.cfg.save(paths.config_json)
        out = io.StringIO()
        with redirect_stdout(out):
            rc = backup_cli(SimpleNamespace(action="status"), paths, self.bp)
        self.assertEqual(rc, 0)
        self.assertIn("noch nie gelaufen", out.getvalue())

        self.write_key(self.cloud)
        with redirect_stdout(io.StringIO()):
            rc = backup_cli(SimpleNamespace(action="run", job="pcloud"), paths, self.bp, FakeSystem())
        self.assertEqual(rc, 0)
        with redirect_stdout(io.StringIO()):
            rc = backup_cli(SimpleNamespace(action="run", job="gibtsnicht"), paths, self.bp, FakeSystem())
        self.assertEqual(rc, 1)


class MenuFlowTest(TempCase):
    def test_create_usb_job(self):
        class MenuSystem(FakeSystem):
            def mounts(self):
                return [{"target": "/mnt/backup", "source": "/dev/sda1", "fstype": "ext4", "uuid": "U1"}]

            def in_fstab(self, target, uuid):
                return False

            def free_space(self, path):
                return 10 ** 12

        sys_ = MenuSystem({"restic cat": done(1, "", "no repository")})
        paths = Paths(config_json=os.path.join(self.tmp.name, "c.json"),
                      smb_conf=os.path.join(self.tmp.name, "smb.conf"),
                      backup_dir=os.path.join(self.tmp.name, "bk"))
        self.cfg.backup_jobs = []
        ui = ScriptedUI([
            ("radio", "usb"), ("input", "usb"),
            ("menu", "/mnt/backup"), ("radio", "verschluesselt"), ("yesno", True),  # fstab-Eintrag
            ("radio", "auswahl"), ("checklist", ["daten"]), ("yesno", True),
            ("radio", "taeglich"),
            ("input", "25:00"), ("input", "02:30"),          # ungültig, dann gültig
            ("yesno", False),                                 # nicht sofort starten
        ])
        app = App(ui, sys_, paths, self.cfg, self.bp)
        databackup.create(app)
        job = app.cfg.find_job("usb")
        self.assertIsNotNone(job)
        self.assertEqual((job.location, job.disk_uuid, job.shares, job.time),
                         ("/mnt/backup/hortl-backup", "U1", ["daten"], "02:30"))
        self.assertIn(["add_fstab", "/mnt/backup", "U1", "ext4"], sys_.calls)
        self.assertIn(["restic", "init"], sys_.calls)
        self.assertTrue(os.path.exists(self.bp.key_file("usb")))
        self.assertIn(["enable_service", bk.timer_name("usb")], sys_.calls)
        self.assertTrue(any("WICHTIG" in m and bk.read_key(job, self.bp) in m for m in ui.messages))
        self.assertEqual(Config.load(paths.config_json).find_job("usb").time, "02:30")


    def _app(self, answers, sys_=None):
        sys_ = sys_ or FakeSystem({"restic cat": done(1, "", "no repository")})
        paths = Paths(config_json=os.path.join(self.tmp.name, "c.json"),
                      smb_conf=os.path.join(self.tmp.name, "smb.conf"),
                      backup_dir=os.path.join(self.tmp.name, "bk"))
        self.cfg.backup_jobs = []
        sys_.hostname = lambda: "pi"
        return App(ScriptedUI(answers), sys_, paths, self.cfg, self.bp), sys_

    def test_create_google_drive_job(self):
        app, sys_ = self._app([
            ("radio", "cloud"), ("input", "cloud"),
            ("menu", "drive"), ("radio", "rclone"),              # Dienst, Anmeldeweg
            ("input", "gdrive"),                                 # Name der Verbindung
            ("paste", "kaputt"),                                 # ungültig ...
            ("paste", f"--->\n{TokenTest.TOKEN}\n<---End paste"),  # ... dann gültig
            ("input", "Backups/pi"),
            ("radio", "alle"), ("yesno", True), ("radio", "woechentlich"), ("input", "04:00"),
            ("input", "2000"), ("yesno", False),
        ])
        databackup.create(app)
        job = app.cfg.find_job("cloud")
        self.assertEqual(job.upload_limit, 2000)
        self.assertEqual((job.kind, job.remote, job.location), ("cloud", "gdrive", "Backups/pi"))
        self.assertTrue(job.weekly)
        self.assertIn("OnCalendar=Sun *-*-* 04:00:00", sys_.files[os.path.join(self.bp.unit_dir, bk.timer_name("cloud"))])
        self.assertEqual(bk.remotes(self.bp), [("gdrive", "drive")])
        self.assertIn(["rclone", "--config", self.bp.rclone_conf, "lsd", "gdrive:"], sys_.calls)
        self.assertIn(["restic", "init"], sys_.calls)

    def test_sign_in_with_link(self):
        out = f"Paste the following into your remote machine --->\n{TokenTest.TOKEN}\n<---End paste\n"
        answers = [("menu", "pcloud"), ("radio", "link"), ("yesno", True), ("input", "pcloud")]
        app, sys_ = self._app(answers + [("radio", "eu")])
        sys_.rclone_authorize = lambda kind: out if kind == "pcloud" else ""
        with redirect_stdout(io.StringIO()) as shown:
            self.assertEqual(databackup.add_remote(app), "pcloud")
        self.assertNotIn("access_token", shown.getvalue())
        self.assertEqual(bk.remotes(self.bp), [("pcloud", "pcloud")])
        os.remove(self.bp.rclone_conf)
        app, sys_ = self._app(answers)                          # abgebrochen: nichts gespeichert
        sys_.rclone_authorize = lambda kind: ""
        with redirect_stdout(io.StringIO()):
            self.assertIsNone(databackup.add_remote(app))
        self.assertEqual(bk.remotes(self.bp), [])

    def test_webdav_password_is_obscured(self):
        app, sys_ = self._app([
            ("menu", "webdav"), ("radio", "nextcloud"),
            ("input", "https://cloud.example.de/remote.php/dav/files/anna/"),
            ("input", "anna"), ("password", "app-passwort"), ("input", "nextcloud"),
        ])
        self.assertEqual(databackup.add_remote(app), "nextcloud")
        with open(self.bp.rclone_conf) as fh:
            content = fh.read()
        self.assertIn("pass = OBSCURED", content)
        self.assertNotIn("app-passwort", content)
        self.assertIn("vendor = nextcloud", content)

    def test_paste_remote_from_pc(self):
        block = "[od]\ntype = onedrive\ntoken = {}\ndrive_id = X\ndrive_type = personal"
        app, sys_ = self._app([("menu", "onedrive"), ("menu", "PC"), ("paste", block)])
        self.assertEqual(databackup.add_remote(app), "od")
        self.assertEqual(bk.remotes(self.bp), [("od", "onedrive")])

    def test_remote_in_use_is_not_removed(self):
        sys_ = FakeSystem()
        bk.add_remote(self.bp, sys_, "gdrive", {"type": "drive", "token": "{}"})
        app, sys_ = self._app([("menu", "gdrive"), ("menu", "Entfernen"), ("menu", None)], sys_)
        app.cfg.backup_jobs = [BackupJob("g", "cloud", "B", remote="gdrive")]
        databackup.remotes_menu(app)
        self.assertEqual(bk.remotes(self.bp), [("gdrive", "drive")])
        self.assertTrue(any("noch von diesen Sicherungen" in m for m in app.ui.messages))


if __name__ == "__main__":
    unittest.main()
