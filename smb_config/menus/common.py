"""Gemeinsame Hilfen für die Menüs."""
from __future__ import annotations

import os

from ..model import ALL_USERS, READ, WRITE

LEVEL_LABEL = {None: "–  kein Zugriff", READ: "lesen", WRITE: "lesen + schreiben"}
ALL_TAG = "*"


def principal_tag(principal: str) -> str:
    return ALL_TAG if principal == ALL_USERS else principal


def tag_principal(tag: str) -> str:
    return ALL_USERS if tag == ALL_TAG else tag


def principal_label(principal: str) -> str:
    if principal == ALL_USERS:
        return "Alle Samba-Benutzer"
    if principal.startswith("@"):
        return f"Gruppe {principal[1:]}"
    return f"Benutzer {principal}"


def share_summary(share) -> str:
    if share.guest:
        kind = "öffentlich, Gäste " + ("schreiben" if share.guest_write else "lesen")
    else:
        kind = "privat"
    n = len(share.access)
    return f"{share.path}  ({kind}, {n} Berechtigte)"


def edit_options(app, options: dict, title: str, managed_keys=()) -> dict | None:
    """Editor für freie 'option = wert'-Paare. Liefert das neue Dict oder None."""
    from .. import help as HELP
    from .. import validate

    ui = app.ui
    opts = dict(options)
    add, save = "+", "OK"
    last = None
    while True:
        items = [(k, v) for k, v in opts.items()]
        items += [(add, "Option hinzufügen"), (save, ">> Speichern")]
        choice = ui.menu(f"{title}: zusätzliche smb.conf-Zeilen (option = wert).\n"
                         "Werden beim Speichern mit testparm geprüft.",
                         items, default=last, cancel="Abbrechen", title=title,
                         help=HELP.OPTIONS)
        if choice is None:
            return None
        if choice == save:
            return opts
        last = choice
        if choice == add:
            line = ui.ask_valid("Neue Option im Format  option = wert\n"
                                "z. B.  disable netbios = yes", validate.option_line)
            if line is None:
                continue
            key, value = validate.parse_option_line(line)
            if key in managed_keys and not ui.yesno(
                    f"'{key}' wird bereits von smb-config gesetzt.\n\n"
                    "Dein Wert überschreibt diese Einstellung. Trotzdem hinzufügen?",
                    default_no=True):
                continue
            opts[key] = value
            last = key
        else:
            action = ui.menu(f"{choice} = {opts[choice]}\nWert ändern oder Option entfernen.",
                             [("Ändern", "Wert ändern"), ("Löschen", "Option entfernen")],
                             title=title, help=HELP.OPTIONS)
            if action == "Ändern":
                value = ui.inputbox(f"Neuer Wert für '{choice}':", opts[choice])
                if value is not None and value.isprintable():
                    opts[choice] = value.strip()
            elif action == "Löschen":
                del opts[choice]
                last = None


def on_root_fs(app, path: str) -> bool:
    """Liegt der Pfad (bzw. sein nächster vorhandener Elternordner) auf der SD-Karte?"""
    probe = path
    while probe and not os.path.exists(probe):
        parent = os.path.dirname(probe)
        if parent == probe:
            break
        probe = parent
    try:
        return os.stat(probe).st_dev == app.system.root_device()
    except OSError:
        return False
