import os
os.environ["HORTL_LANG"] = "de"  # Tests prüfen die deutschen Originaltexte
import os
import tempfile
import unittest

from hortl.apply import ApplyError, Paths, apply, list_snapshots, save_original
from hortl.model import READ, Config, Share, User


class FakeSystem:
    """Ersetzt System: keine echten Befehle, nur Protokoll."""

    def __init__(self, testparm_ok=True):
        self.testparm_ok = testparm_ok
        self.calls = []
        self.groups = {}  # user -> [gruppen]
        self.dry_run = False

    def testparm(self, path):
        self.calls.append(("testparm", os.path.basename(path)))
        return self.testparm_ok, "" if self.testparm_ok else "ERROR: kaputt"

    def ensure_group(self, name):
        self.calls.append(("ensure_group", name))

    def user_exists(self, name):
        return name != "geist"

    def user_groups(self, name):
        return self.groups.get(name, [])

    def add_to_group(self, user, group):
        self.calls.append(("add_to_group", user, group))

    def reload_samba(self, restart_nmbd=False, restart=False):
        self.calls.append(("reload", restart_nmbd) if not restart else ("restart",))


class ApplyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = self.tmp.name
        self.paths = Paths(
            config_json=os.path.join(base, "etc", "config.json"),
            smb_conf=os.path.join(base, "samba", "smb.conf"),
            smb_conf_source=os.path.join(base, "samba", "smb.conf"),
            local_include=os.path.join(base, "samba", "local.conf"),
            backup_dir=os.path.join(base, "backup"),
        )
        self.cfg = Config(shares=[Share("a", "/srv/a", access={"anna": READ})],
                          users=[User("anna"), User("ben"), User("geist")])

    def tearDown(self):
        self.tmp.cleanup()

    def test_apply_writes_and_reloads(self):
        system = FakeSystem()
        system.groups["ben"] = ["smbdata"]
        apply(self.cfg, self.paths, system, restart_nmbd=True)
        with open(self.paths.smb_conf, encoding="utf-8") as fh:
            self.assertIn("[a]", fh.read())
        self.assertTrue(os.path.exists(self.paths.config_json))
        self.assertIn(("add_to_group", "anna", "smbdata"), system.calls)
        self.assertNotIn(("add_to_group", "ben", "smbdata"), system.calls)
        self.assertNotIn(("add_to_group", "geist", "smbdata"), system.calls)
        self.assertEqual(system.calls[-1], ("reload", True))
        self.assertEqual(list_snapshots(self.paths), [])  # beim ersten Mal nichts zu sichern

    def test_failed_testparm_changes_nothing(self):
        apply(self.cfg, self.paths, FakeSystem())
        with open(self.paths.smb_conf, encoding="utf-8") as fh:
            before = fh.read()
        self.cfg.shares.append(Share("b", "/srv/b", access={"anna": READ}))
        system = FakeSystem(testparm_ok=False)
        with self.assertRaises(ApplyError):
            apply(self.cfg, self.paths, system)
        with open(self.paths.smb_conf, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), before)
        self.assertEqual(Config.load(self.paths.config_json).find_share("b"), None)
        self.assertFalse(any(c[0] == "reload" for c in system.calls))
        self.assertEqual(os.listdir(os.path.dirname(self.paths.smb_conf)), ["smb.conf"])

    def test_snapshots_are_pruned(self):
        for i in range(13):
            self.cfg.globals.server_string = f"v{i}"
            apply(self.cfg, self.paths, FakeSystem())
        snaps = list_snapshots(self.paths)
        self.assertEqual(len(snaps), 10)
        newest = os.path.join(self.paths.backup_dir, snaps[0])
        self.assertEqual(sorted(os.listdir(newest)), ["config.json", "smb.conf"])
        # Neueste Sicherung = Stand vor der letzten Änderung
        self.assertEqual(Config.load(os.path.join(newest, "config.json")).globals.server_string,
                         "v11")

    def test_local_include_only_if_present(self):
        apply(self.cfg, self.paths, FakeSystem())
        with open(self.paths.smb_conf, encoding="utf-8") as fh:
            self.assertNotIn("include", fh.read())
        open(self.paths.local_include, "w").close()
        apply(self.cfg, self.paths, FakeSystem())
        with open(self.paths.smb_conf, encoding="utf-8") as fh:
            self.assertIn("include = " + self.paths.local_include, fh.read())

    def test_save_original_only_once(self):
        os.makedirs(os.path.dirname(self.paths.smb_conf))
        with open(self.paths.smb_conf, "w") as fh:
            fh.write("original")
        save_original(self.paths)
        with open(self.paths.smb_conf, "w") as fh:
            fh.write("neu")
        save_original(self.paths)
        with open(self.paths.original_backup) as fh:
            self.assertEqual(fh.read(), "original")


if __name__ == "__main__":
    unittest.main()
