# SPDX-License-Identifier: GPL-3.0-or-later
"""Menü 2: Benutzer."""
from __future__ import annotations

from ..i18n import _

from .. import help as HELP
from .. import validate
from ..model import SMBDATA, User

NEW = "+"
ENABLE_LINUX = "L"
SERVICES = "D"


def _label(user: User) -> str:
    kind = _("Samba-Benutzer") if user.managed else _("Linux-Benutzer")
    state = "" if user.enabled else _("  [gesperrt]")
    return kind + state


def menu(app) -> None:
    last = None
    while True:
        items = [(u.name, _label(u)) for u in sorted(app.cfg.users, key=lambda u: u.name)]
        items += [(NEW, _("Neuen Benutzer anlegen")),
                  (ENABLE_LINUX, _("Vorhandenen Linux-Benutzer für Samba freischalten")),
                  (SERVICES, _("Dienstkonten: Programmen (z. B. Paperless) Dateizugriff geben"))]
        choice = app.ui.menu(_("Benutzer melden sich unter Windows mit Name und Samba-Passwort\n"
                             "an. Benutzer wählen = bearbeiten."),
                             items, default=last, title=_("Benutzer"), help=HELP.USERS)
        if choice is None:
            return
        last = choice
        if choice == NEW:
            create(app)
        elif choice == ENABLE_LINUX:
            enable_linux_user(app)
        elif choice == SERVICES:
            from . import services
            services.menu(app)
        else:
            edit(app, choice)


def _ask_groups(app, user: str, current: list) -> list | None:
    if not app.cfg.groups:
        return []
    return app.ui.checklist(
        _("Gruppen für '{user}' (Leertaste = an/aus):").format(user=user),
        [(g.name, _("{n} Mitglied(er)").format(n=len(g.members)), g.name in current)
         for g in sorted(app.cfg.groups, key=lambda g: g.name)],
        title=_("Gruppen"))


def _set_groups(app, user: str, wanted: list) -> None:
    current = app.cfg.groups_of(user)
    for gname in wanted:
        if gname not in current and app.run_cmd(app.system.add_to_group, user, gname):
            app.cfg.find_group(gname).members.append(user)
    for gname in current:
        if gname not in wanted and app.run_cmd(app.system.remove_from_group, user, gname):
            app.cfg.find_group(gname).members.remove(user)


def _hint_rights(app, name: str) -> None:
    app.ui.msgbox(_("Benutzer '{name}' ist eingerichtet.\n"
                    "\n"
                    "Zugriff auf Shares vergibst du unter\n"
                    "  1 Shares -> <Share> -> Rechte\n"
                    "(direkt oder über eine Gruppe).\n"
                    "\n"
                    "Unter Windows meldet sich der Benutzer mit diesem Namen und dem Samba-Passwort an.").format(name=name))


def create(app) -> None:
    ui = app.ui
    name = ui.ask_valid(_("Benutzername (Kleinbuchstaben, z. B. anna):"),
                        lambda n: validate.user_name(n, app.cfg), title=_("Neuer Benutzer"))
    if name is None:
        return
    if app.system.user_exists(name):
        if ui.yesno(_("Ein Linux-Benutzer '{name}' existiert bereits.\n"
                      "\n"
                      "Diesen Benutzer für Samba freischalten?").format(name=name)):
            enable_linux_user(app, name)
        return
    password = ui.ask_password(name, validate.password)
    if password is None:
        return
    groups = _ask_groups(app, name, [])
    if groups is None:
        return
    if not app.run_cmd(app.system.ensure_group, SMBDATA):
        return
    if not app.run_cmd(app.system.add_user, name, [SMBDATA] + groups):
        return
    if not app.run_cmd(app.system.set_samba_password, name, password):
        app.run_cmd(app.system.delete_user, name)  # halb angelegtes Konto entfernen
        return
    app.cfg.users.append(User(name=name, managed=True))
    for gname in groups:
        app.cfg.find_group(gname).members.append(name)
    if app.commit():
        _hint_rights(app, name)


def enable_linux_user(app, name: str | None = None) -> None:
    ui = app.ui
    if name is None:
        candidates = [u for u in app.system.linux_users() if not app.cfg.find_user(u)]
        if not candidates:
            ui.msgbox(_("Es gibt keine weiteren Linux-Benutzer (UID ab 1000), die "
                      "freigeschaltet werden könnten."))
            return
        name = ui.menu(_("Welchen Linux-Benutzer für Samba freischalten?\n"
                       "Er erhält zusätzlich ein Samba-Passwort."),
                       [(u, _("Linux-Benutzer")) for u in candidates], title=_("Freischalten"),
                       help=HELP.USERS)
        if name is None:
            return
    password = ui.ask_password(name, validate.password)
    if password is None:
        return
    if not (app.run_cmd(app.system.ensure_group, SMBDATA)
            and app.run_cmd(app.system.add_to_group, name, SMBDATA)
            and app.run_cmd(app.system.set_samba_password, name, password)):
        return
    app.cfg.users.append(User(name=name, managed=False))
    if app.commit():
        _hint_rights(app, name)


def edit(app, name: str) -> None:
    ui = app.ui
    last = None
    while True:
        user = app.cfg.find_user(name)
        if user is None:
            return
        groups = app.cfg.groups_of(name)
        items = [
            (_("Passwort"), _("Samba-Passwort ändern")),
            (_("Gruppen"), ", ".join(groups) or _("(keine)")),
            (_("Sperren") if user.enabled else _("Entsperren"),
             _("Anmeldung vorübergehend verhindern") if user.enabled else _("Anmeldung wieder erlauben")),
            (_("Löschen"), _("Benutzer entfernen (Dateien bleiben erhalten)")),
        ]
        choice = ui.menu(_("Benutzer '{name}' ({label})\n"
                           "Passwort, Gruppen und Sperre verwalten.").format(name=name, label=_label(user)), items, default=last,
                         title=_("Benutzer bearbeiten"), help=HELP.USER_EDIT)
        if choice is None:
            return
        last = choice

        if choice == _("Passwort"):
            password = ui.ask_password(name, validate.password)
            if password is not None and app.run_cmd(app.system.set_samba_password, name, password):
                ui.msgbox(_("Passwort geändert."))
        elif choice == _("Gruppen"):
            wanted = _ask_groups(app, name, groups)
            if wanted is None:
                continue
            if not app.cfg.groups:
                ui.msgbox(_("Es gibt noch keine Gruppen (Menü 3)."))
                continue
            _set_groups(app, name, wanted)
            app.commit()
        elif choice in (_("Sperren"), _("Entsperren")):
            enable = choice == _("Entsperren")
            if app.run_cmd(app.system.samba_enable, name, enable):
                user.enabled = enable
                app.commit()
        elif choice == _("Löschen"):
            text = _("Benutzer '{name}' wirklich löschen?\n"
                     "\n"
                     "Er verliert alle Share-Rechte. ").format(name=name)
            if user.managed:
                text += _("Das Linux-Konto wird ebenfalls entfernt. ")
            else:
                text += _("Das Linux-Konto bleibt bestehen, nur der Samba-Zugang wird entfernt. ")
            text += _("Dateien auf den Shares bleiben erhalten.")
            if not ui.yesno(text, default_no=True):
                continue
            app.run_cmd(app.system.samba_delete, name)
            if user.managed:
                app.run_cmd(app.system.delete_user, name)
            else:
                # Nur aus Gruppen austragen, die hortl selbst verwaltet.
                managed = [g for g in groups if app.cfg.find_group(g).managed]
                for gname in managed + [SMBDATA]:
                    app.run_cmd(app.system.remove_from_group, name, gname)
            app.cfg.remove_user(name)
            app.commit()
            return
