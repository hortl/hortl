"""Tests für die Übersetzungen (Sprachdateien und englische Hilfe)."""
import os
os.environ["HORTL_LANG"] = "de"  # Tests prüfen die deutschen Originaltexte
import pathlib
import re
import sys
import unittest

from hortl import help as HELP
from hortl import help_en, i18n

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import i18n as tool  # noqa: E402  (tools/i18n.py)


def placeholders(text):
    return sorted(re.findall(r"\{[^{}]*\}", text))


class CatalogTest(unittest.TestCase):
    def setUp(self):
        self.found = tool.extract()
        self.langs = [lang for lang in i18n.available() if lang != "de"]

    def test_english_exists(self):
        self.assertIn("en", self.langs)

    def test_every_text_translated_with_same_placeholders(self):
        for lang in self.langs:
            text = (ROOT / "hortl" / "locale" / f"{lang}.po").read_text(encoding="utf-8")
            catalog = i18n.parse_po(text)
            missing = [m for m in self.found if m not in catalog]
            self.assertEqual(missing, [], f"{lang}.po: nicht übersetzt")
            for msgid, msgstr in catalog.items():
                self.assertEqual(placeholders(msgid), placeholders(msgstr),
                                 f"{lang}.po: Platzhalter in {msgid[:50]!r}")
                # führende/abschließende Leerzeichen und Umbrüche bestimmen das Layout
                self.assertEqual(re.match(r"\s*", msgid).group(),
                                 re.match(r"\s*", msgstr).group(), msgid[:50])

    def test_po_roundtrip(self):
        catalog = {"Zeile 1\nZeile \"2\"\n": "Line 1\nLine \"2\"\n", "a\\b": "c\\d"}
        lines = []
        for msgid, msgstr in catalog.items():
            lines += ["msgid " + tool.po_quote(msgid), "msgstr " + tool.po_quote(msgstr), ""]
        lines += ["#, fuzzy", 'msgid "unsicher"', 'msgstr "unsure"', ""]
        self.assertEqual(i18n.parse_po("\n".join(lines)), catalog)

    def test_normalize(self):
        self.assertEqual(i18n.normalize("de_DE.UTF-8"), "de")
        self.assertEqual(i18n.normalize("en_GB.UTF-8"), "en")
        self.assertIsNone(i18n.normalize("C.UTF-8"))
        self.assertIsNone(i18n.normalize(""))


class EnglishRunTest(unittest.TestCase):
    """In einem eigenen Prozess, weil die Sprache beim Import festgelegt wird."""

    def run_en(self, code):
        import subprocess
        env = dict(os.environ, HORTL_LANG="en", PYTHONIOENCODING="utf-8")
        out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env,
                             capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(out.returncode, 0, out.stderr)
        return out.stdout

    def test_modules_load_in_english(self):
        out = self.run_en(
            "from hortl import about, help, i18n\n"
            "from hortl.menus import backup, common, databackup, disks, groups, services, "
            "settings, shares, status, users\n"
            "print(i18n.language())\n"
            "print(common.LEVEL_LABEL['write'])\n"
            "print(help.MAIN.splitlines()[3])\n"
            "print(about.terms_text().splitlines()[0])\n")
        self.assertEqual(out.split("\n")[:4],
                         ["en", "read + write",
                          "hortl sets up Samba shares on a Debian server (e.g. a Raspberry Pi)",
                          "Disclaimer"])


class LanguageMenuTest(unittest.TestCase):
    def test_switch_saves_and_restarts(self):
        import tempfile
        from unittest import mock

        from hortl.app import App
        from hortl.apply import Paths
        from hortl.model import Config

        class UI:
            def radiolist(self, text, items, title=None):
                self.items = items
                return "en"

        with tempfile.TemporaryDirectory() as tmp:
            paths = Paths.for_dry_run(tmp)
            app = App(UI(), None, paths, Config())
            with mock.patch("hortl.i18n.restart_in") as restart, \
                    mock.patch("os.system"):
                app.language_menu()
            restart.assert_called_once_with("en")
            self.assertEqual(Config.load(paths.config_json).language, "en")
            self.assertIn(("de", "Deutsch", True), app.ui.items)

    def test_old_config_stays_german(self):
        from hortl.model import Config
        self.assertEqual(Config.from_dict({"shares": []}).language, "de")
        self.assertEqual(Config.from_dict({"language": "en"}).language, "en")


class EnglishHelpTest(unittest.TestCase):
    def test_same_names_as_german(self):
        german = {n for n, v in vars(HELP).items() if n.isupper() and isinstance(v, str)}
        english = {n for n, v in vars(help_en).items() if n.isupper() and isinstance(v, str)}
        self.assertEqual(german, english)

    def test_lines_fit_whiptail(self):
        for name, text in vars(help_en).items():
            if name.isupper() and isinstance(text, str):
                for line in text.splitlines():
                    self.assertLessEqual(len(line), 72, f"{name}: {line!r}")


if __name__ == "__main__":
    unittest.main()
