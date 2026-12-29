# SPDX-License-Identifier: GPL-3.0-or-later
"""Gemeinsame Hilfen für die Menüs."""
from __future__ import annotations

from ..i18n import _

import os

from ..model import ALL_USERS, READ, WRITE

LEVEL_LABEL = {None: _("–  kein Zugriff"), READ: _("lesen"), WRITE: _("lesen + schreiben")}
ALL_TAG = "*"


def principal_tag(principal: str) -> str:
    return ALL_TAG if principal == ALL_USERS else principal


def tag_principal(tag: str) -> str:
    return ALL_USERS if tag == ALL_TAG else tag


def principal_label(principal: str) -> str:
    if principal == ALL_USERS:
        return _("Alle Samba-Benutzer")
    if principal.startswith("@"):
        return _("Gruppe {principal}").format(principal=principal[1:])
    return _("Benutzer {principal}").format(principal=principal)


def share_summary(share) -> str:
    if share.guest:
        kind = _("öffentlich, Gäste ") + (_("schreiben") if share.guest_write else _("lesen"))
    else:
        kind = _("privat")
    n = len(share.access)
    return _("{path}  ({kind}, {n} Berechtigte)").format(path=share.path, kind=kind, n=n)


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
        items += [(add, _("Option hinzufügen")), (save, _(">> Speichern"))]
        choice = ui.menu(_("{title}: zusätzliche smb.conf-Zeilen (option = wert).\n"
                           "Werden beim Speichern mit testparm geprüft.").format(title=title),
                         items, default=last, cancel=_("Abbrechen"), title=title,
                         help=HELP.OPTIONS)
        if choice is None:
            return None
        if choice == save:
            return opts
        last = choice
        if choice == add:
            line = ui.ask_valid(_("Neue Option im Format  option = wert\n"
                                "z. B.  disable netbios = yes"), validate.option_line)
            if line is None:
                continue
            key, value = validate.parse_option_line(line)
            if key in managed_keys and not ui.yesno(
                    _("'{key}' wird bereits von hortl gesetzt.\n"
                      "\n"
                      "Dein Wert überschreibt diese Einstellung. Trotzdem hinzufügen?").format(key=key),
                    default_no=True):
                continue
            opts[key] = value
            last = key
        else:
            action = ui.menu(_("{choice} = {opts}\n"
                               "Wert ändern oder Option entfernen.").format(choice=choice, opts=opts[choice]),
                             [(_("Ändern"), _("Wert ändern")), (_("Löschen"), _("Option entfernen"))],
                             title=title, help=HELP.OPTIONS)
            if action == _("Ändern"):
                value = ui.inputbox(_("Neuer Wert für '{choice}':").format(choice=choice), opts[choice])
                if value is not None and value.isprintable():
                    opts[choice] = value.strip()
            elif action == _("Löschen"):
                del opts[choice]
                last = None


def on_root_fs(app, path: str) -> bool:
    """Liegt der Pfad (bzw. sein nächster vorhandener Elternordner) auf der Systemplatte?"""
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
