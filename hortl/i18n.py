# SPDX-License-Identifier: GPL-3.0-or-later
"""Sprachen: Deutsch ist die Originalsprache im Code, Übersetzungen liegen in
hortl/locale/<sprache>.po (gettext-Format, msgid = deutscher Text).

Die Sprache wird beim Import festgelegt, damit auch Texte auf Modulebene
übersetzt werden:  HORTL_LANG  >  LC_ALL / LC_MESSAGES / LANG / LANGUAGE.
Ein Wechsel zur Laufzeit startet hortl neu (restart_in).
"""
from __future__ import annotations

import ast
import os
import sys

DEFAULT = "en"
# Sprachkennung -> Name in der eigenen Sprache
NAMES = {"de": "Deutsch", "en": "English"}
LOCALE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "locale")


def available() -> list:
    langs = {"de"}
    if os.path.isdir(LOCALE_DIR):
        langs |= {f[:-3] for f in os.listdir(LOCALE_DIR) if f.endswith(".po")}
    return sorted(langs)


def normalize(value: str | None) -> str | None:
    """'de_DE.UTF-8' -> 'de'. None, wenn nichts Brauchbares drinsteht."""
    if not value:
        return None
    code = value.split(":")[0].split(".")[0].split("_")[0].split("-")[0].lower()
    if code in ("", "c", "posix"):
        return None
    return code


def from_environment() -> str:
    explicit = normalize(os.environ.get("HORTL_LANG"))
    if explicit in available():
        return explicit
    for var in ("LC_ALL", "LC_MESSAGES", "LANG", "LANGUAGE"):
        code = normalize(os.environ.get(var))
        if code:
            return code if code in available() else DEFAULT
    return DEFAULT


def parse_po(text: str) -> dict:
    """Minimaler .po-Leser: msgid/msgstr mit Folgezeilen; fuzzy und leere Einträge
    werden ignoriert (dann erscheint der deutsche Text)."""
    catalog = {}
    entry = {"msgid": None, "msgstr": None, "fuzzy": False}
    pending_fuzzy = False
    target = None

    def flush():
        if entry["msgid"] and entry["msgstr"] and not entry["fuzzy"]:
            catalog[entry["msgid"]] = entry["msgstr"]

    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("#,") and "fuzzy" in line:
            pending_fuzzy = True
        elif line.startswith("msgid "):
            flush()
            entry = {"msgid": ast.literal_eval(line[6:]), "msgstr": None,
                     "fuzzy": pending_fuzzy}
            pending_fuzzy, target = False, "msgid"
        elif line.startswith("msgstr "):
            entry["msgstr"], target = ast.literal_eval(line[7:]), "msgstr"
        elif line.startswith('"') and target:
            entry[target] += ast.literal_eval(line)
    flush()
    return catalog


_language = "de"
_catalog: dict = {}


def set_language(code: str) -> str:
    global _language, _catalog
    langs = available()
    if code not in langs:
        code = DEFAULT if DEFAULT in langs else "de"
    _catalog = {}
    if code != "de":
        try:
            with open(os.path.join(LOCALE_DIR, code + ".po"), encoding="utf-8") as fh:
                _catalog = parse_po(fh.read())
        except (OSError, ValueError, SyntaxError):
            code = "de"  # defekte Sprachdatei: lieber deutsch als gar nicht starten
    _language = code
    return code


def language() -> str:
    return _language


def _(text: str) -> str:
    """Übersetzt einen deutschen Originaltext in die aktive Sprache."""
    return _catalog.get(text, text)


def restart_in(code: str) -> None:
    """hortl in einer anderen Sprache neu starten (Modultexte neu aufbauen)."""
    os.environ["HORTL_LANG"] = code
    sys.stdout.flush()
    os.execv(sys.executable, [sys.executable, "-m", "hortl"] + sys.argv[1:])


set_language(from_environment())
