"""Tests für die Hilfetexte und den Hilfe-Eintrag in Menüs."""
import os
os.environ["HORTL_LANG"] = "de"  # Tests prüfen die deutschen Originaltexte
import pathlib
import unittest

from hortl import help as HELP
from hortl.ui import HELP_TAG, UI, safe_text

TEXTS = {name: value for name, value in vars(HELP).items()
         if name.isupper() and isinstance(value, str)}
SOURCE = pathlib.Path(__file__).resolve().parent.parent / "hortl"


class HelpTextTest(unittest.TestCase):
    def test_lines_fit_whiptail(self):
        for name, text in TEXTS.items():
            for line in text.splitlines():
                self.assertLessEqual(len(line), 72, f"{name}: {line!r}")

    def test_safe_text_defuses_backslash_n(self):
        # whiptail deutet die Zeichen "\n" im Text als Zeilenumbruch
        shown = safe_text("Pfad: \\\\pi\\nas\nzweite Zeile")
        self.assertNotIn("\\n", shown)
        self.assertIn("\n", shown)                       # echter Umbruch bleibt
        self.assertEqual(shown.replace("​", ""), "Pfad: \\\\pi\\nas\nzweite Zeile")

    def test_every_text_is_used(self):
        code = "\n".join(p.read_text(encoding="utf-8") for p in SOURCE.rglob("*.py")
                         if p.name != "help.py")
        for name in TEXTS:
            self.assertIn(f"HELP.{name}", code, f"Hilfetext {name} wird nirgends verwendet")

    def test_every_menu_has_help(self):
        for path in SOURCE.rglob("*.py"):
            code = path.read_text(encoding="utf-8")
            start = 0
            while (pos := code.find(".menu(", start)) != -1:
                start = pos + 1
                call = code[pos:code.find(")\n", pos)]
                if "ui.menu(" not in code[pos - 10:pos + 6]:
                    continue  # z. B. shares.menu(app) - Aufruf eines Untermenüs
                self.assertIn("help=", call, f"{path.name}: Menü ohne Hilfe:\n{call[:120]}")


class FakeWhiptailUI(UI):
    """Simuliert whiptail-Rückgaben und merkt sich angezeigte Textboxen."""

    def __init__(self, outputs):
        super().__init__()
        self.outputs = list(outputs)
        self.calls = []
        self.shown = []

    def _run(self, args, title=None):
        self.calls.append(args)
        return self.outputs.pop(0)

    def textbox(self, content, title=None):
        self.shown.append((title, content))


class MenuHelpTest(unittest.TestCase):
    def test_help_entry_shows_text_and_returns_to_menu(self):
        ui = FakeWhiptailUI([(0, HELP_TAG), (0, "b")])
        result = ui.menu("Text", [("a", "A"), ("b", "B")], title="Test", help="\nHilfetext\n")
        self.assertEqual(result, "b")
        self.assertEqual(ui.shown, [("Hilfe - Test", "Hilfetext")])
        first = ui.calls[0]
        self.assertEqual(first[-2:], [HELP_TAG, "Hilfe - Erklärung dieses Menüs"])
        second = ui.calls[1]
        self.assertEqual(second[second.index("--default-item") + 1], HELP_TAG)

    def test_without_help_no_entry(self):
        ui = FakeWhiptailUI([(0, "a")])
        self.assertEqual(ui.menu("Text", [("a", "A")]), "a")
        self.assertNotIn(HELP_TAG, ui.calls[0])

    def test_inputbox_grows_with_text(self):
        ui = FakeWhiptailUI([(0, "x"), (0, "y")])
        ui.inputbox("kurz")
        ui.inputbox("\n".join(f"Zeile {i}" for i in range(12)))
        short = int(ui.calls[0][ui.calls[0].index("--inputbox") + 2])
        long = int(ui.calls[1][ui.calls[1].index("--inputbox") + 2])
        self.assertGreaterEqual(short, 10)
        self.assertGreater(long, short)   # 12 Textzeilen passen hinein (sofern Terminal groß genug)

    def test_cancel(self):
        ui = FakeWhiptailUI([(1, "")])
        self.assertIsNone(ui.menu("Text", [("a", "A")], help="x"))


if __name__ == "__main__":
    unittest.main()
