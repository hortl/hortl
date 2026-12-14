"""Menü 3: Gruppen."""
from __future__ import annotations

from .. import help as HELP
from .. import validate
from ..model import Group

NEW = "+"


def _label(group: Group) -> str:
    kind = "" if group.managed else "  (Linux-Gruppe)"
    return f"{len(group.members)} Mitglied(er){kind}"


def menu(app) -> None:
    last = None
    while True:
        items = [(g.name, _label(g)) for g in sorted(app.cfg.groups, key=lambda g: g.name)]
        items.append((NEW, "Neue Gruppe anlegen"))
        choice = app.ui.menu("Gruppen fassen Benutzer zusammen. Rechte für eine Gruppe\n"
                             "gelten für alle Mitglieder. Gruppe wählen = bearbeiten.",
                             items, default=last, title="Gruppen", help=HELP.GROUPS)
        if choice is None:
            return
        last = choice
        if choice == NEW:
            create(app)
        else:
            edit(app, choice)


def _ask_members(app, group: Group) -> list | None:
    if not app.cfg.users:
        app.ui.msgbox("Es gibt noch keine Samba-Benutzer (Menü 2).")
        return None
    return app.ui.checklist(
        f"Mitglieder der Gruppe '{group.name}' (Leertaste = an/aus):",
        [(u.name, "", u.name in group.members)
         for u in sorted(app.cfg.users, key=lambda u: u.name)],
        title="Mitglieder")


def _set_members(app, group: Group, wanted: list) -> None:
    for user in wanted:
        if user not in group.members and app.run_cmd(app.system.add_to_group, user, group.name):
            group.members.append(user)
    for user in list(group.members):
        if user not in wanted and app.cfg.find_user(user) \
                and app.run_cmd(app.system.remove_from_group, user, group.name):
            group.members.remove(user)


def create(app) -> None:
    ui = app.ui
    name = ui.ask_valid("Name der neuen Gruppe (Kleinbuchstaben, z. B. familie):",
                        lambda n: validate.group_name(n, app.cfg), title="Neue Gruppe")
    if name is None:
        return
    if app.system.group_exists(name):
        if not ui.yesno(f"Die Linux-Gruppe '{name}' existiert bereits.\n\n"
                        "Diese Gruppe übernehmen? (Sie wird beim Löschen in smb-config "
                        "nicht aus Linux entfernt.)"):
            return
        group = Group(name=name, managed=False,
                      members=list(app.system.group_members(name) or []))
    else:
        if not app.run_cmd(app.system.add_group, name):
            return
        group = Group(name=name, managed=True)
    app.cfg.groups.append(group)
    if app.cfg.users:
        wanted = _ask_members(app, group)
        if wanted is not None:
            _set_members(app, group, wanted)
    app.commit()


def edit(app, name: str) -> None:
    ui = app.ui
    last = None
    while True:
        group = app.cfg.find_group(name)
        if group is None:
            return
        items = [
            ("Mitglieder", ", ".join(group.members) or "(keine)"),
            ("Löschen", "Gruppe entfernen"),
        ]
        choice = ui.menu(f"Gruppe '{name}'{'' if group.managed else ' (Linux-Gruppe)'}\n"
                         "Mitglieder verwalten oder Gruppe löschen.",
                         items, default=last, title="Gruppe bearbeiten", help=HELP.GROUP_EDIT)
        if choice is None:
            return
        last = choice
        if choice == "Mitglieder":
            wanted = _ask_members(app, group)
            if wanted is not None:
                _set_members(app, group, wanted)
                app.commit()
        elif choice == "Löschen":
            text = (f"Gruppe '{name}' wirklich löschen?\n\n"
                    "Alle Share-Rechte dieser Gruppe werden entfernt; die Mitglieder "
                    "verlieren den Zugriff, der nur über diese Gruppe bestand.")
            if not group.managed:
                text += "\n\nDie Linux-Gruppe selbst bleibt bestehen."
            if not ui.yesno(text, default_no=True):
                continue
            if group.managed and not app.run_cmd(app.system.delete_group, name):
                continue
            app.cfg.remove_group(name)
            app.commit()
            return
