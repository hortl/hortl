import os
os.environ["HORTL_LANG"] = "de"  # Tests prüfen die deutschen Originaltexte
import os
import tempfile
import unittest

from hortl import validate as v
from hortl.model import READ, WRITE, Config, Group, Share, User


class ValidateTest(unittest.TestCase):
    def setUp(self):
        self.cfg = Config(shares=[Share("Daten", "/srv/daten")],
                          users=[User("anna")], groups=[Group("familie")])

    def test_share_name(self):
        self.assertIsNone(v.share_name("Fotos 2024", self.cfg))
        self.assertIsNotNone(v.share_name("daten", self.cfg))           # doppelt (Groß/klein)
        self.assertIsNone(v.share_name("daten", self.cfg, current="Daten"))
        for bad in ("", " x", "homes", "a/b", "a:b", "-x", "x" * 81, "a%b"):
            self.assertIsNotNone(v.share_name(bad, self.cfg), bad)

    def test_share_path(self):
        self.assertIsNone(v.share_path("/srv/daten"))
        self.assertIsNone(v.share_path("/mnt/usb/Fotos"))
        self.assertIsNone(v.share_path("/home/pi/share"))
        for bad in ("", "relativ", "/", "/etc", "/etc/samba", "/boot/x", "//srv"):
            self.assertIsNotNone(v.share_path(bad), bad)
        self.assertEqual(v.normalize_path(" /srv/a/../b/ "), "/srv/b")

    def test_user_and_group_names(self):
        self.assertIsNone(v.user_name("ben", self.cfg))
        self.assertIsNotNone(v.user_name("anna", self.cfg))
        self.assertIsNotNone(v.user_name("Ben", self.cfg))
        self.assertIsNotNone(v.user_name("1ben", self.cfg))
        self.assertIsNone(v.group_name("kinder", self.cfg))
        self.assertIsNotNone(v.group_name("familie", self.cfg))
        self.assertIsNotNone(v.group_name("smbdata", self.cfg))

    def test_password(self):
        self.assertIsNone(v.password("geheim123", "geheim123"))
        self.assertIsNotNone(v.password("kurz", "kurz"))
        self.assertIsNotNone(v.password("geheim123", "geheim124"))

    def test_netbios(self):
        self.assertIsNone(v.workgroup("WORKGROUP"))
        self.assertIsNone(v.netbios_name(""))
        self.assertIsNotNone(v.workgroup("ZU-LANGER-NAME-XX"))
        self.assertIsNotNone(v.workgroup("mit leer"))


class ModelTest(unittest.TestCase):
    def test_save_load_roundtrip(self):
        cfg = Config(shares=[Share("a", "/srv/a", access={"anna": WRITE, "@g": READ},
                                   extra={"x": "y"})],
                     users=[User("anna", managed=False)],
                     groups=[Group("g", members=["anna"])])
        cfg.globals.workgroup = "HEIM"
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "sub", "config.json")
            cfg.save(path)
            self.assertEqual(Config.load(path).to_dict(), cfg.to_dict())

    def test_remove_user_and_group(self):
        cfg = Config(shares=[Share("a", "/srv/a", access={"anna": WRITE, "@g": READ})],
                     users=[User("anna")], groups=[Group("g", members=["anna"])])
        cfg.remove_user("anna")
        self.assertEqual(cfg.shares[0].access, {"@g": READ})
        self.assertEqual(cfg.groups[0].members, [])
        cfg.remove_group("g")
        self.assertEqual(cfg.shares[0].access, {})
        self.assertEqual(cfg.groups, [])

    def test_unknown_keys_ignored(self):
        cfg = Config.from_dict({"shares": [{"name": "a", "path": "/a", "neu": 1}]})
        self.assertEqual(cfg.shares[0].name, "a")


if __name__ == "__main__":
    unittest.main()
