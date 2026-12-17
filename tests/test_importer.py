import os
os.environ["HORTL_LANG"] = "de"  # Tests prüfen die deutschen Originaltexte
import unittest

from hortl.importer import import_config, norm_principal, parse_smbconf, split_list
from hortl.model import ALL_USERS, READ, WRITE
from hortl.render import render

SAMPLE = """
# Kommentar
[global]
	workgroup = HEIM
	server string = Mein Pi
	map to guest = Bad User

[homes]
	browseable = No

[daten]
	path = /srv/daten
	comment = Alles
	valid users = @familie, ben
	write list = +familie
	force group = users
	create mask = 0640
	veto files = /._*/

[offen]
	path = /srv/offen
	guest ok = Yes
	read only = No

[jeder]
	path = /srv/jeder
	writeable = yes
	read list = gast

[kaputt]
	comment = ohne Pfad
"""


class ParserTest(unittest.TestCase):
    def test_sections_and_keys(self):
        sections = dict(parse_smbconf(SAMPLE))
        self.assertEqual(sections["global"]["workgroup"], "HEIM")
        self.assertEqual(sections["daten"]["valid users"], "@familie, ben")

    def test_continuation_line(self):
        sections = dict(parse_smbconf("[x]\n path = /a \\\n/b\n"))
        self.assertIn("/a", sections["x"]["path"])

    def test_split_list(self):
        self.assertEqual(split_list('anna, "max muster" @g'), ["anna", "max muster", "@g"])

    def test_norm_principal(self):
        self.assertEqual(norm_principal("+&grp"), "@grp")
        self.assertEqual(norm_principal("anna"), "anna")


class ImportTest(unittest.TestCase):
    def setUp(self):
        self.cfg, self.report = import_config(
            SAMPLE, ["anna", "ben"], lambda g: ["anna"] if g == "familie" else None)

    def test_globals(self):
        self.assertEqual(self.cfg.globals.workgroup, "HEIM")
        self.assertEqual(self.cfg.globals.server_string, "Mein Pi")

    def test_shares_imported(self):
        self.assertEqual([s.name for s in self.cfg.shares], ["daten", "offen", "jeder"])
        self.assertTrue(any("[homes]" in r and "[kaputt]" in r for r in self.report))

    def test_private_share_rights(self):
        s = self.cfg.find_share("daten")
        self.assertEqual(s.access, {"@familie": WRITE, "ben": READ})
        self.assertEqual(s.extra, {"veto files": "/._*/"})
        self.assertTrue(any("force group" in r for r in self.report))

    def test_guest_share(self):
        s = self.cfg.find_share("offen")
        self.assertTrue(s.guest and s.guest_write)

    def test_share_without_valid_users(self):
        s = self.cfg.find_share("jeder")
        self.assertEqual(s.access, {ALL_USERS: WRITE})

    def test_users_and_groups(self):
        self.assertEqual([u.name for u in self.cfg.users], ["anna", "ben"])
        self.assertFalse(any(u.managed for u in self.cfg.users))
        g = self.cfg.find_group("familie")
        self.assertEqual(g.members, ["anna"])
        self.assertFalse(g.managed)

    def test_roundtrip_is_stable(self):
        text = render(self.cfg)
        again, _ = import_config(text, ["anna", "ben"])
        self.assertEqual(render(again), text)


if __name__ == "__main__":
    unittest.main()
