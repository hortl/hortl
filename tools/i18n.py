#!/usr/bin/env python3
"""Übersetzungen pflegen / Maintain translations.

    python tools/i18n.py check            prüft alle .po-Dateien gegen den Code
    python tools/i18n.py update           ergänzt neue Texte in allen .po-Dateien
    python tools/i18n.py new fr           legt hortl/locale/fr.po an

Die Originaltexte (msgid) sind deutsch und stehen im Code als _("...").
Eine Übersetzung ist fertig, wenn msgstr gefüllt ist; leere oder als
"fuzzy" markierte Einträge zeigen den deutschen Text.

The source texts (msgid) are German, marked in the code as _("...").
Fill in msgstr; empty or "fuzzy" entries fall back to German.
Help texts are separate modules: hortl/help.py (German) and hortl/help_<lang>.py.
"""
import ast
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PKG = os.path.join(ROOT, "hortl")
LOCALE = os.path.join(PKG, "locale")
sys.path.insert(0, ROOT)

from hortl.i18n import parse_po  # noqa: E402


def extract() -> dict:
    """msgid -> [Fundstellen] aus allen _("...")-Aufrufen."""
    found = {}
    for folder, _dirs, files in os.walk(PKG):
        for name in sorted(files):
            if not name.endswith(".py"):
                continue
            path = os.path.join(folder, name)
            with open(path, encoding="utf-8") as fh:
                tree = ast.parse(fh.read())
            rel = os.path.relpath(path, ROOT).replace(os.sep, "/")
            for node in ast.walk(tree):
                if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                        and node.func.id == "_" and node.args
                        and isinstance(node.args[0], ast.Constant)
                        and isinstance(node.args[0].value, str)):
                    found.setdefault(node.args[0].value, []).append(f"{rel}:{node.lineno}")
    return found


def po_quote(text: str) -> str:
    """Mehrzeilige Texte wie üblich als "" + eine Zeile pro Zeilenumbruch."""
    def q(s):
        return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") \
            .replace("\t", "\\t") + '"'
    parts = re.split(r"(?<=\n)", text)
    parts = [p for p in parts if p]
    if len(parts) <= 1:
        return q(text)
    return '""\n' + "\n".join(q(p) for p in parts)


def write_po(path: str, lang: str, found: dict, catalog: dict) -> None:
    lines = [
        "# hortl - " + lang,
        "# SPDX-License-Identifier: GPL-3.0-or-later",
        'msgid ""',
        'msgstr ""',
        '"Content-Type: text/plain; charset=UTF-8\\n"',
        f'"Language: {lang}\\n"',
        "",
    ]
    for msgid, where in found.items():
        lines.append("#: " + " ".join(where[:3]))
        lines.append("msgid " + po_quote(msgid))
        lines.append("msgstr " + po_quote(catalog.get(msgid, "")))
        lines.append("")
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines))


def placeholders(text: str) -> list:
    return sorted(re.findall(r"\{[^{}]*\}", text))


def check() -> int:
    found = extract()
    problems = 0
    for name in sorted(os.listdir(LOCALE)):
        if not name.endswith(".po"):
            continue
        with open(os.path.join(LOCALE, name), encoding="utf-8") as fh:
            catalog = parse_po(fh.read())
        missing = [m for m in found if m not in catalog]
        stale = [m for m in catalog if m not in found]
        bad = [m for m, t in catalog.items() if placeholders(m) != placeholders(t)]
        print(f"{name}: {len(found) - len(missing)}/{len(found)} übersetzt, "
              f"{len(stale)} veraltet, {len(bad)} mit falschen Platzhaltern")
        for m in bad:
            print("   Platzhalter:", repr(m[:60]))
        problems += len(missing) + len(bad)
    return 1 if problems else 0


def update(langs=None) -> None:
    found = extract()
    for name in sorted(os.listdir(LOCALE)):
        lang = name[:-3]
        if not name.endswith(".po") or (langs and lang not in langs):
            continue
        path = os.path.join(LOCALE, name)
        with open(path, encoding="utf-8") as fh:
            catalog = parse_po(fh.read())
        write_po(path, lang, found, catalog)
        print("aktualisiert:", path)


def main(argv) -> int:
    if not argv or argv[0] not in ("check", "update", "new"):
        print(__doc__)
        return 2
    if argv[0] == "check":
        return check()
    if argv[0] == "new":
        lang = argv[1]
        path = os.path.join(LOCALE, lang + ".po")
        if os.path.exists(path):
            print("existiert bereits:", path)
            return 1
        os.makedirs(LOCALE, exist_ok=True)
        write_po(path, lang, extract(), {})
        print("angelegt:", path)
        return 0
    update(argv[1:])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
