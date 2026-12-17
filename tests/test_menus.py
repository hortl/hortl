"""Durchlauf-Tests der Menüs mit simulierten whiptail-Eingaben."""
import os
os.environ["HORTL_LANG"] = "de"  # Tests prüfen die deutschen Originaltexte
import os
import tempfile
import unittest

from hortl.app import App
from hortl.apply import Paths
from hortl.menus import groups, shares, users
from hortl.model import WRITE, Config


class ScriptedUI:
    """Liefert vorgegebene Antworten in Reihenfolge; prüft den Dialogtyp."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.messages = []

    def _next(self, kind):
        expected, value = self.answers.pop(0)
        assert expected == kind, f"Dialog {kind} erwartet {expected}"
        return value

    def menu(self, text, items, **kw): return self._next("menu")
    def inputbox(self, text, init="", title=None): return self._next("input")
    def passwordbox(self, text, title=None): return self._next("password")
    def paste(self, text, title=None): return self._next("paste")
    def yesno(self, text, **kw): return self._next("yesno")
    def checklist(self, text, items, title=None): return self._next("checklist")
    def radiolist(self, text, items, title=None): return self._next("radio")
    def msgbox(self, text, title=None): self.messages.append(text)
    def infobox(self, text, title=None): self.messages.append(text)
    def textbox(self, content, title=None): self.messages.append(content)

    from hortl.ui import UI as _UI
    ask_valid = _UI.ask_valid
    ask_password = _UI.ask_password


class RecordingSystem:
    dry_run = False

    def __init__(self):
        self.calls = []

    def user_exists(self, name): return False
    def group_exists(self, name): return False
    def user_groups(self, name): return []
    def testparm(self, path): return True, ""
    def root_device(self): return -1

    def __getattr__(self, name):
        def record(*args, **kw):
            self.calls.append((name,) + args)
        return record


class MenuFlowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        b = self.tmp.name
        self.paths = Paths(config_json=os.path.join(b, "c.json"), smb_conf=os.path.join(b, "smb.conf"),
                           smb_conf_source=os.path.join(b, "smb.conf"),
                           local_include=os.path.join(b, "l.conf"), backup_dir=os.path.join(b, "bk"))
        self.system = RecordingSystem()

    def tearDown(self):
        self.tmp.cleanup()

    def app(self, answers):
        return App(ScriptedUI(answers), self.system, self.paths, self.cfg)

    def test_user_group_share_flow(self):
        self.cfg = Config()
        app = self.app([("input", "BadName"), ("input", "anna"),
                        ("password", "geheim123"), ("password", "geheim123")])
        users.create(app)
        self.assertIn(("add_user", "anna", ["smbdata"]), self.system.calls)
        self.assertIn(("set_samba_password", "anna", "geheim123"), self.system.calls)
        self.assertEqual([u.name for u in app.cfg.users], ["anna"])

        app.ui = ScriptedUI([("input", "familie"), ("checklist", ["anna"])])
        groups.create(app)
        self.assertIn(("add_to_group", "anna", "familie"), self.system.calls)
        self.assertEqual(app.cfg.find_group("familie").members, ["anna"])

        app.ui = ScriptedUI([
            ("input", "daten"), ("input", "/srv/daten"), ("input", "Familie"),
            ("radio", "privat"),
            ("menu", "@familie"), ("radio", WRITE), ("menu", "OK"),
            ("yesno", True),  # Ordner anlegen
        ])
        shares.create(app)
        self.assertIn(("prepare_dir", "/srv/daten", False), self.system.calls)
        with open(self.paths.smb_conf, encoding="utf-8") as fh:
            conf = fh.read()
        self.assertIn("valid users = @familie", conf)
        self.assertIn("write list = @familie", conf)

        # Benutzer löschen entfernt ihn aus Gruppen und Rechten
        app.ui = ScriptedUI([("menu", "Löschen"), ("yesno", True)])
        users.edit(app, "anna")
        self.assertIn(("delete_user", "anna"), self.system.calls)
        self.assertEqual(app.cfg.users, [])
        self.assertEqual(app.cfg.find_group("familie").members, [])

        # Gruppe löschen -> Share hat keine Berechtigten mehr -> deaktiviert
        app.ui = ScriptedUI([("menu", "Löschen"), ("yesno", True)])
        groups.edit(app, "familie")
        with open(self.paths.smb_conf, encoding="utf-8") as fh:
            self.assertIn("available = no", fh.read())

    def test_apply_cli_regenerates_conf(self):
        from hortl.__main__ import apply_cli
        from hortl.backup import BackupPaths
        from hortl.model import Share
        b = self.tmp.name
        bpaths = BackupPaths(key_dir=os.path.join(b, "keys"), state_dir=os.path.join(b, "state"),
                             rclone_conf=os.path.join(b, "r.conf"), unit_dir=os.path.join(b, "u"))
        self.assertEqual(apply_cli(self.paths, bpaths, self.system), 1)  # noch keine config.json
        Config(shares=[Share(name="daten", path="/srv/daten")]).save(self.paths.config_json)
        self.assertEqual(apply_cli(self.paths, bpaths, self.system), 0)
        with open(self.paths.smb_conf, encoding="utf-8") as fh:
            self.assertIn("[daten]", fh.read())

    def test_failed_testparm_rolls_back(self):
        self.cfg = Config()
        app = self.app([("input", "x"), ("input", "/srv/x"), ("input", ""),
                        ("radio", "oeffentlich")])
        app.commit()  # gültiger Ausgangsstand
        self.system.testparm = lambda path: (False, "ERROR")
        shares.create(app)
        self.assertEqual(app.cfg.shares, [])
        self.assertTrue(any("NICHT übernommen" in m for m in app.ui.messages))


if __name__ == "__main__":
    unittest.main()
