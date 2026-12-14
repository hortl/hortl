"""Tests für die erweiterten globalen Einstellungen, Netz-Hilfen und den Titel."""
import os
import tempfile
import unittest

from smb_config import validate as v
from smb_config.apply import Paths
from smb_config.app import App
from smb_config.banner import BANNER, banner, subtitle
from smb_config.importer import import_config, parse_smbconf
from smb_config.menus import settings
from smb_config.menus.common import edit_options
from smb_config.model import Config, Share
from smb_config.net import home_networks, interface_names
from smb_config.render import MACOS_OPTIONS, render
from smb_config.system import _shorten_auth

from test_menus import RecordingSystem, ScriptedUI


def global_opts(cfg):
    return dict(parse_smbconf(render(cfg)))["global"]


class RenderGlobalsTest(unittest.TestCase):
    def test_defaults_unchanged(self):
        o = global_opts(Config())
        self.assertEqual(o["server min protocol"], "SMB2")
        for key in ("disable netbios", "interfaces", "hosts allow", "server smb encrypt",
                    "server signing", "vfs objects", "veto files", "log level"):
            self.assertNotIn(key, o)

    def test_all_options(self):
        cfg = Config()
        g = cfg.globals
        g.disable_netbios = True
        g.interfaces = ["eth0"]
        g.hosts_allow = ["192.168.178.0/24", "127.0.0.1"]
        g.min_protocol = "SMB3"
        g.encryption = "required"
        g.signing = "mandatory"
        g.macos = True
        g.veto_junk = True
        g.log_level = 1
        g.auth_log = True
        g.extra = {"socket options": "TCP_NODELAY"}
        o = global_opts(cfg)
        self.assertEqual(o["disable netbios"], "yes")
        self.assertEqual(o["smb ports"], "445")
        self.assertEqual(o["interfaces"], "lo eth0")
        self.assertEqual(o["bind interfaces only"], "yes")
        self.assertEqual(o["hosts allow"], "127.0.0.1 ::1 192.168.178.0/24")
        self.assertEqual(o["hosts deny"], "ALL")
        self.assertEqual(o["server min protocol"], "SMB3")
        self.assertEqual(o["server smb encrypt"], "required")
        self.assertEqual(o["server signing"], "mandatory")
        self.assertEqual(o["vfs objects"], "fruit streams_xattr")
        self.assertEqual(o["veto files"], "/._*/.DS_Store/Thumbs.db/")
        self.assertEqual(o["log level"], "1 auth_audit:3")
        self.assertEqual(o["socket options"], "TCP_NODELAY")

    def test_extra_comes_after_managed_and_before_include(self):
        cfg = Config()
        cfg.globals.extra = {"server min protocol": "SMB3_11"}
        text = render(cfg, "/etc/samba/local.conf")
        self.assertLess(text.index("server min protocol = SMB2"),
                        text.index("server min protocol = SMB3_11"))
        self.assertLess(text.index("SMB3_11"), text.index("include ="))

    def test_roundtrip_with_all_options(self):
        cfg = Config(shares=[Share("a", "/srv/a", access={"anna": "read"})])
        g = cfg.globals
        g.disable_netbios, g.interfaces, g.hosts_allow = True, ["eth0", "wlan0"], ["10.0.0.0/8"]
        g.min_protocol, g.encryption, g.signing = "SMB3_11", "desired", "mandatory"
        g.macos, g.veto_junk, g.log_level, g.auth_log = True, True, 2, True
        g.extra = {"server multi channel support": "yes"}
        text = render(cfg)
        again, _ = import_config(text, ["anna"])
        self.assertEqual(again.globals, cfg.globals)
        self.assertEqual(render(again), text)


class ImportGlobalsTest(unittest.TestCase):
    def test_debian_defaults_are_not_imported(self):
        conf = """[global]
            workgroup = WORKGROUP
            server role = standalone server
            obey pam restrictions = Yes
            unix password sync = Yes
            passwd program = /usr/bin/passwd %u
            pam password change = Yes
            map to guest = Bad User
            usershare allow guests = Yes
            panic action = /usr/share/samba/panic-action %d
            idmap config * : backend = tdb
            server min protocol = NT1
            smb encrypt = mandatory
            log level = 3 passdb:5
            wins support = yes
        """
        cfg, report = import_config(conf, [])
        g = cfg.globals
        self.assertEqual(g.extra, {"wins support": "yes"})
        self.assertEqual(g.min_protocol, "SMB2")
        self.assertEqual(g.encryption, "required")
        self.assertEqual(g.log_level, 3)
        self.assertFalse(g.auth_log)
        self.assertTrue(any("NT1" in r for r in report))

    def test_partial_macos_block_stays_extra(self):
        cfg, _ = import_config("[global]\n vfs objects = fruit streams_xattr\n", [])
        self.assertFalse(cfg.globals.macos)
        self.assertEqual(cfg.globals.extra, {"vfs objects": "fruit streams_xattr"})
        self.assertIn("vfs objects", MACOS_OPTIONS)


class ValidateGlobalsTest(unittest.TestCase):
    def test_hosts(self):
        self.assertIsNone(v.hosts_list("192.168.178.0/24 10.0.0.5, fe80::/10 192.168.1."))
        self.assertIsNotNone(v.hosts_list(""))
        self.assertIsNotNone(v.hosts_list("192.168.178.0/24 irgendwas"))
        self.assertIsNotNone(v.hosts_list("300.1.1.1"))

    def test_option_line(self):
        self.assertIsNone(v.option_line("disable netbios = yes"))
        self.assertEqual(v.parse_option_line("  Disable   NetBIOS =  yes "),
                         ("disable netbios", "yes"))
        self.assertIsNotNone(v.option_line("ohne gleichheitszeichen"))
        self.assertIsNotNone(v.option_line("= wert"))
        self.assertIsNotNone(v.option_line("[share] = x"))


class NetTest(unittest.TestCase):
    ADDRS = [("eth0", "192.168.178.20/24"), ("eth0", "fe80::1234/64"),
             ("eth0", "2a02:810:1::5/64"), ("wlan0", "192.168.178.21/24"),
             ("wg0", "10.8.0.1/24"), ("eth0", "fd00::5/64")]

    def test_home_networks(self):
        self.assertEqual(home_networks(self.ADDRS),
                         ["192.168.178.0/24", "fe80::/10", "10.8.0.0/24", "fd00::/64"])

    def test_interface_names(self):
        self.assertEqual(interface_names(self.ADDRS), ["eth0", "wlan0", "wg0"])


class AuthLogTest(unittest.TestCase):
    def test_shorten(self):
        line = ("Auth: [SMB2,(null)] user [WORKGROUP]\\[anna] at [Sat, 12 Dec 2026 10:00:00] "
                "with [NTLMv2] status [NT_STATUS_WRONG_PASSWORD] workstation [PC] "
                "remote host [ipv4:192.168.178.30:51234] mapped to [WORKGROUP]\\[anna].")
        short = _shorten_auth(line)
        self.assertIn("WRONG_PASSWORD", short)
        self.assertIn("anna", short)
        self.assertTrue(short.endswith("von 192.168.178.30"))
        self.assertEqual(_shorten_auth("irgendwas"), "irgendwas")


class BannerTest(unittest.TestCase):
    def test_banner_shape(self):
        self.assertEqual(len(BANNER), 6)
        self.assertLessEqual(max(map(len, BANNER)), 80)
        self.assertNotIn("||", "\n".join(BANNER))  # sauber verschmolzen

    def test_subtitle(self):
        text = banner(subtitle("9.8.7"))
        lines = text.split("\n")
        self.assertIn("Samba einfach konfigurieren", lines[-3])
        self.assertEqual(lines[-2].strip(), "Version 9.8.7")
        self.assertEqual(lines[-1].strip(),
                         'Concept by Ralph Schnackenberg and Design by "claude"')


class GlobalMenuFlowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        b = self.tmp.name
        self.paths = Paths(config_json=os.path.join(b, "c.json"), smb_conf=os.path.join(b, "smb.conf"),
                           smb_conf_source=os.path.join(b, "smb.conf"),
                           local_include=os.path.join(b, "l.conf"), backup_dir=os.path.join(b, "bk"))
        self.system = RecordingSystem()
        self.system.package_installed = lambda pkg: False

    def tearDown(self):
        self.tmp.cleanup()

    def test_disable_netbios_restarts_and_stops_nmbd(self):
        app = App(ScriptedUI([("radio", "True"), ("yesno", True)]), self.system, self.paths, Config())
        settings.netbios(app)
        self.assertTrue(app.cfg.globals.disable_netbios)
        self.assertIn(("reload_samba",), [c[:1] for c in self.system.calls])
        self.assertIn(("disable_service", "nmbd"), self.system.calls)
        self.assertTrue(any("wsdd" in m for m in app.ui.messages))

    def test_hosts_allow_home_network(self):
        self.system.network_addresses = lambda: [("eth0", "192.168.1.5/24")]
        app = App(ScriptedUI([("radio", "heimnetz")]), self.system, self.paths, Config())
        settings.hosts_allow(app)
        self.assertEqual(app.cfg.globals.hosts_allow, ["192.168.1.0/24"])
        with open(self.paths.smb_conf, encoding="utf-8") as fh:
            self.assertIn("hosts allow = 127.0.0.1 ::1 192.168.1.0/24", fh.read())

    def test_edit_options(self):
        ui = ScriptedUI([
            ("menu", "+"), ("input", "kein format"), ("input", "Disable NetBIOS = yes"),
            ("menu", "+"), ("input", "workgroup = X"), ("yesno", False),   # verwaltet -> abgelehnt
            ("menu", "disable netbios"), ("menu", "Ändern"), ("input", "no"),
            ("menu", "OK"),
        ])
        app = App(ui, self.system, self.paths, Config())
        result = edit_options(app, {}, "Test", managed_keys={"workgroup"})
        self.assertEqual(result, {"disable netbios": "no"})


if __name__ == "__main__":
    unittest.main()
