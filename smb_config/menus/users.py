"""Menü 2: Benutzer."""
from __future__ import annotations

from .. import help as HELP
from .. import validate
from ..model import SMBDATA, User

NEW = "+"
ENABLE_LINUX = "L"
SERVICES = "D"


def _label(user: User) -> str:
    kind = "Samba-Benutzer" if user.managed else "Linux-Benutzer"
    state = "" if user.enabled else "  [gesperrt]"
    return kind + state


def menu(app) -> None:
    last = None
    while True:
        items = [(u.name, _label(u)) for u in sorted(app.cfg.users, key=lambda u: u.name)]
        items += [(NEW, "Neuen Benutzer anlegen"),
                  (ENABLE_LINUX, "Vorhandenen Linux-Benutzer für Samba freischalten"),
                  (SERVICES, "Dienstkonten: Programmen (z. B. Paperless) Dateizugriff geben")]
        choice = app.ui.menu("Benutzer melden sich unter Windows mit Name und Samba-Passwort\n"
                             "an. Benutzer wählen = bearbeiten.",
                             items, default=last, title="Benutzer", help=HELP.USERS)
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
        f"Gruppen für '{user}' (Leertaste = an/aus):",
        [(g.name, f"{len(g.members)} Mitglied(er)", g.name in current)
         for g in sorted(app.cfg.groups, key=lambda g: g.name)],
        title="Gruppen")


def _set_groups(app, user: str, wanted: list) -> None:
    current = app.cfg.groups_of(user)
    for gname in wanted:
        if gname not in current and app.run_cmd(app.system.add_to_group, user, gname):
            app.cfg.find_group(gname).members.append(user)
    for gname in current:
        if gname not in wanted and app.run_cmd(app.system.remove_from_group, user, gname):
            app.cfg.find_group(gname).members.remove(user)


def _hint_rights(app, name: str) -> None:
    app.ui.msgbox(f"Benutzer '{name}' ist eingerichtet.\n\n"
                  "Zugriff auf Shares vergibst du unter\n"
                  "  1 Shares -> <Share> -> Rechte\n"
                  "(direkt oder über eine Gruppe).\n\n"
                  "Unter Windows meldet sich der Benutzer mit diesem Namen und "
                  "dem Samba-Passwort an.")


def create(app) -> None:
    ui = app.ui
    name = ui.ask_valid("Benutzername (Kleinbuchstaben, z. B. anna):",
                        lambda n: validate.user_name(n, app.cfg), title="Neuer Benutzer")
    if name is None:
        return
    if app.system.user_exists(name):
        if ui.yesno(f"Ein Linux-Benutzer '{name}' existiert bereits.\n\n"
                    "Diesen Benutzer für Samba freischalten?"):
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
            ui.msgbox("Es gibt keine weiteren Linux-Benutzer (UID ab 1000), die "
                      "freigeschaltet werden könnten.")
            return
        name = ui.menu("Welchen Linux-Benutzer für Samba freischalten?\n"
                       "Er erhält zusätzlich ein Samba-Passwort.",
                       [(u, "Linux-Benutzer") for u in candidates], title="Freischalten",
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
            ("Passwort", "Samba-Passwort ändern"),
            ("Gruppen", ", ".join(groups) or "(keine)"),
            ("Sperren" if user.enabled else "Entsperren",
             "Anmeldung vorübergehend verhindern" if user.enabled else "Anmeldung wieder erlauben"),
            ("Löschen", "Benutzer entfernen (Dateien bleiben erhalten)"),
        ]
        choice = ui.menu(f"Benutzer '{name}' ({_label(user)})\n"
                         "Passwort, Gruppen und Sperre verwalten.", items, default=last,
                         title="Benutzer bearbeiten", help=HELP.USER_EDIT)
        if choice is None:
            return
        last = choice

        if choice == "Passwort":
            password = ui.ask_password(name, validate.password)
            if password is not None and app.run_cmd(app.system.set_samba_password, name, password):
                ui.msgbox("Passwort geändert.")
        elif choice == "Gruppen":
            wanted = _ask_groups(app, name, groups)
            if wanted is None:
                continue
            if not app.cfg.groups:
                ui.msgbox("Es gibt noch keine Gruppen (Menü 3).")
                continue
            _set_groups(app, name, wanted)
            app.commit()
        elif choice in ("Sperren", "Entsperren"):
            enable = choice == "Entsperren"
            if app.run_cmd(app.system.samba_enable, name, enable):
                user.enabled = enable
                app.commit()
        elif choice == "Löschen":
            text = f"Benutzer '{name}' wirklich löschen?\n\nEr verliert alle Share-Rechte. "
            if user.managed:
                text += "Das Linux-Konto wird ebenfalls entfernt. "
            else:
                text += "Das Linux-Konto bleibt bestehen, nur der Samba-Zugang wird entfernt. "
            text += "Dateien auf den Shares bleiben erhalten."
            if not ui.yesno(text, default_no=True):
                continue
            app.run_cmd(app.system.samba_delete, name)
            if user.managed:
                app.run_cmd(app.system.delete_user, name)
            else:
                # Nur aus Gruppen austragen, die smb-config selbst verwaltet.
                managed = [g for g in groups if app.cfg.find_group(g).managed]
                for gname in managed + [SMBDATA]:
                    app.run_cmd(app.system.remove_from_group, name, gname)
            app.cfg.remove_user(name)
            app.commit()
            return
