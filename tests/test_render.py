import os
os.environ["HORTL_LANG"] = "de"  # Tests prüfen die deutschen Originaltexte
import unittest

from hortl.model import ALL_USERS, READ, WRITE, Config, Share
from hortl.render import render, render_share
from hortl.importer import parse_smbconf


def opts(lines):
    return {k.strip(): v.strip() for k, v in
            (l.split("=", 1) for l in lines[1:] if "=" in l and not l.strip().startswith("#"))}


class RenderShareTest(unittest.TestCase):
    def test_private_share_read_and_write(self):
        s = Share("daten", "/srv/daten", comment="Familie",
                  access={"@familie": WRITE, "ben": READ})
        o = opts(render_share(s))
        self.assertEqual(o["valid users"], "@familie ben")
        self.assertEqual(o["write list"], "@familie")
        self.assertEqual(o["read only"], "yes")
        self.assertEqual(o["force group"], "smbdata")
        self.assertEqual(o["directory mask"], "2770")
        self.assertEqual(o["comment"], "Familie")
        self.assertNotIn("guest ok", o)

    def test_private_share_without_access_is_disabled(self):
        o = opts(render_share(Share("leer", "/srv/leer")))
        self.assertEqual(o["available"], "no")
        self.assertNotIn("valid users", o)

    def test_all_users_principal(self):
        o = opts(render_share(Share("x", "/srv/x", access={ALL_USERS: READ})))
        self.assertEqual(o["valid users"], "@smbdata")
        self.assertNotIn("write list", o)

    def test_guest_read_only_with_writer(self):
        s = Share("medien", "/srv/medien", guest=True, access={"anna": WRITE})
        o = opts(render_share(s))
        self.assertEqual(o["guest ok"], "yes")
        self.assertEqual(o["read only"], "yes")
        self.assertEqual(o["write list"], "anna")
        self.assertNotIn("valid users", o)
        self.assertEqual(o["directory mask"], "2775")

    def test_guest_writable(self):
        o = opts(render_share(Share("tausch", "/srv/t", guest=True, guest_write=True,
                                    access={"anna": WRITE})))
        self.assertEqual(o["read only"], "no")
        self.assertNotIn("write list", o)

    def test_extra_options_and_hidden(self):
        s = Share("x", "/srv/x", browseable=False, access={"a": READ},
                  extra={"veto files": "/._*/"})
        o = opts(render_share(s))
        self.assertEqual(o["browseable"], "no")
        self.assertEqual(o["veto files"], "/._*/")

    def test_principal_order_all_groups_users(self):
        s = Share("x", "/srv/x", access={"zoe": READ, "@b": READ, ALL_USERS: READ, "@a": READ})
        self.assertEqual(opts(render_share(s))["valid users"], "@smbdata @a @b zoe")


class RenderConfigTest(unittest.TestCase):
    def test_globals_and_guest_mapping(self):
        cfg = Config(shares=[Share("b", "/srv/b", access={"a": READ})])
        text = render(cfg)
        self.assertIn("map to guest = Never", text)
        self.assertIn("server min protocol = SMB2", text)
        self.assertNotIn("netbios name", text)
        self.assertNotIn("include", text)

        cfg.shares.append(Share("a", "/srv/a", guest=True))
        cfg.globals.netbios_name = "NAS"
        text = render(cfg, "/etc/samba/hortl.local.conf")
        self.assertIn("map to guest = Bad User", text)
        self.assertIn("netbios name = NAS", text)
        self.assertIn("include = /etc/samba/hortl.local.conf", text)

    def test_shares_sorted_and_parseable(self):
        cfg = Config(shares=[Share("Zeta", "/srv/z", access={"a": READ}),
                             Share("alpha", "/srv/a", access={"a": READ})])
        sections = [name for name, _ in parse_smbconf(render(cfg))]
        self.assertEqual(sections, ["global", "alpha", "Zeta"])


if __name__ == "__main__":
    unittest.main()
