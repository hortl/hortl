# SPDX-License-Identifier: GPL-3.0-or-later
"""Dünner Wrapper um whiptail (wie raspi-config).

whiptail zeichnet auf das Terminal und gibt die Auswahl auf stderr aus.
Rückgabe None bedeutet: Abbrechen/Zurück/ESC.
"""
from __future__ import annotations

from .i18n import _

import os
import shutil
import subprocess
import tempfile


# Menü-Kennung des Hilfe-Eintrags. "?" ist in Share-, Benutzer-, Gruppen- und
# Sicherungsnamen nicht erlaubt und kann daher nie mit einem Eintrag kollidieren.
HELP_TAG = "?"


def safe_text(text: str) -> str:
    r"""whiptail macht aus der Zeichenfolge '\n' einen Zeilenumbruch. Damit Pfade wie
    \\pi\nas korrekt erscheinen, wird zwischen '\' und 'n' ein unsichtbares
    Leerzeichen (U+200B) eingefügt. Echte Zeilenumbrüche bleiben unberührt."""
    return text.replace("\\n", "\\\u200bn")


class UI:
    def __init__(self, title: str = "hortl", backtitle: str = ""):
        self.title = title
        self.backtitle = backtitle

    # ---- Größen -------------------------------------------------------
    @staticmethod
    def _size(extra_lines: int = 0, text_width: int = 0):
        cols, rows = shutil.get_terminal_size((80, 24))
        # Lange/breite Texte (z. B. Titelgrafik) bekommen mehr Platz, sofern das Terminal reicht.
        height = max(10, min(rows - 2, 24 + max(0, extra_lines - 2)))
        width = max(50, min(cols - 4, max(78, text_width + 6)))
        list_height = max(3, height - 8 - extra_lines)
        return str(height), str(width), str(list_height)

    @staticmethod
    def _box_size(text: str, buttons: int = 7):
        """Höhe/Breite für msgbox/yesno, passend zum Text (inkl. Zeilenumbruch)."""
        cols, rows = shutil.get_terminal_size((80, 24))
        text_width = max(len(line) for line in text.split("\n"))
        width = max(50, min(cols - 4, max(78, text_width + 6)))
        inner = width - 4
        lines = sum(1 + len(line) // inner for line in text.split("\n"))
        height = max(8, min(rows - 2, lines + buttons))
        return str(height), str(width)

    def _run(self, args, title: str | None = None):
        cmd = ["whiptail", "--title", title or self.title]
        if self.backtitle:
            cmd += ["--backtitle", self.backtitle]
        proc = subprocess.run(cmd + [safe_text(a) for a in args], stderr=subprocess.PIPE,
                              text=True)
        return proc.returncode, proc.stderr

    # ---- Dialoge ------------------------------------------------------
    def menu(self, text, items, default=None, ok=_("Auswählen"), cancel=_("Zurück"), title=None,
             help=None):
        """items: [(tag, beschreibung)] -> tag | None

        Mit `help` erscheint als letzter Eintrag "? Hilfe"; die Auswahl zeigt
        den Hilfetext und kehrt danach in dasselbe Menü zurück.
        """
        items = list(items)
        if help:
            items.append((HELP_TAG, _("Hilfe - Erklärung dieses Menüs")))
        text_width = max(len(line) for line in text.split("\n"))
        while True:
            h, w, lh = self._size(text.count("\n"), text_width)
            args = ["--ok-button", ok, "--cancel-button", cancel]
            if default:
                args += ["--default-item", default]
            args += ["--menu", text, h, w, lh]
            for tag, desc in items:
                args += [tag, desc]
            rc, out = self._run(args, title)
            if rc != 0:
                return None
            if help and out == HELP_TAG:
                self.textbox(help.strip("\n"), title=_("Hilfe - ") + (title or self.title))
                default = HELP_TAG
                continue
            return out

    def inputbox(self, text, init="", title=None):
        # Höhe wächst mit dem Text: Rahmen + Eingabefeld + Buttons brauchen ~9 Zeilen
        h, w = self._box_size(text, buttons=9)
        rc, out = self._run(["--ok-button", "OK", "--cancel-button", _("Abbrechen"),
                             "--inputbox", text, h, w, init], title)
        return out.strip() if rc == 0 else None

    def passwordbox(self, text, title=None):
        h, w = self._box_size(text, buttons=9)
        rc, out = self._run(["--ok-button", "OK", "--cancel-button", _("Abbrechen"),
                             "--passwordbox", text, h, w], title)
        return out if rc == 0 else None

    def yesno(self, text, yes=_("Ja"), no=_("Nein"), default_no=False, title=None) -> bool:
        h, w = self._box_size(text)
        args = ["--yes-button", yes, "--no-button", no]
        if default_no:
            args.append("--defaultno")
        rc, _x = self._run(args + ["--yesno", text, h, w], title)
        return rc == 0

    def msgbox(self, text, title=None):
        h, w = self._box_size(text)
        self._run(["--ok-button", "OK", "--msgbox", text, h, w], title)

    def infobox(self, text, title=None):
        """Hinweis ohne Warten (z. B. 'Bitte warten …' vor längeren Aktionen)."""
        h, w = self._box_size(text, buttons=4)
        self._run(["--infobox", text, h, w], title)

    def checklist(self, text, items, title=None):
        """items: [(tag, beschreibung, an)] -> [tags] | None"""
        h, w, lh = self._size(text.count("\n"))
        args = ["--ok-button", "OK", "--cancel-button", _("Abbrechen"),
                "--separate-output", "--checklist", text, h, w, lh]
        for tag, desc, on in items:
            args += [tag, desc, "ON" if on else "OFF"]
        rc, out = self._run(args, title)
        return [line for line in out.splitlines() if line] if rc == 0 else None

    def radiolist(self, text, items, title=None):
        """items: [(tag, beschreibung, an)] -> tag | None"""
        h, w, lh = self._size(text.count("\n"))
        args = ["--ok-button", "OK", "--cancel-button", _("Abbrechen"),
                "--radiolist", text, h, w, lh]
        for tag, desc, on in items:
            args += [tag, desc, "ON" if on else "OFF"]
        rc, out = self._run(args, title)
        return out if rc == 0 and out else None

    def textbox(self, content, title=None):
        h, w, _x = self._size()
        fd, path = tempfile.mkstemp(prefix="hortl-", suffix=".txt")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(content if content.strip() else _("(keine Ausgabe)"))
            self._run(["--ok-button", "OK", "--scrolltext", "--textbox", path, h, w], title)
        finally:
            os.remove(path)

    # ---- Hilfen -------------------------------------------------------
    def paste(self, text, title=None):
        """Mehrzeiligen Text im Terminal einfügen lassen (whiptail kann das nicht).

        Ende = leere Zeile nach dem Text. Liefert None, wenn nichts kam.
        """
        print("\033[2J\033[H", end="")
        if title:
            print(f"== {title} ==\n")
        print(text)
        print(_("\nEinfügen, danach Enter auf einer leeren Zeile "
              "(nichts eingeben + Enter = abbrechen):\n"))
        lines = []
        while True:
            try:
                line = input()
            except EOFError:
                break
            if not line.strip():
                if lines:
                    break
                return None
            lines.append(line)
        return "\n".join(lines) or None

    def ask_valid(self, text, validator, init="", title=None):
        """Fragt so lange, bis der Validator None liefert. None = abgebrochen."""
        value = init
        while True:
            value = self.inputbox(text, value, title)
            if value is None:
                return None
            error = validator(value)
            if error is None:
                return value
            self.msgbox(error, title=_("Ungültige Eingabe"))

    def ask_password(self, who: str, validator):
        while True:
            first = self.passwordbox(_("Samba-Passwort für '{who}':\n"
                                       "(mind. 8 Zeichen)").format(who=who))
            if first is None:
                return None
            second = self.passwordbox(_("Samba-Passwort für '{who}' wiederholen:").format(who=who))
            if second is None:
                return None
            error = validator(first, second)
            if error is None:
                return first
            self.msgbox(error, title=_("Passwort"))
