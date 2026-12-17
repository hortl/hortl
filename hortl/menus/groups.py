# SPDX-License-Identifier: GPL-3.0-or-later
"""Menü 3: Gruppen."""
from __future__ import annotations

from ..i18n import _

from .. import help as HELP
from .. import validate
from ..model import Group

NEW = "+"


def _label(group: Group) -> str:
    kind = "" if group.managed else _("  (Linux-Gruppe)")
    return _("{n} Mitglied(er)").format(n=len(group.members)) + kind


def menu(app) -> None:
    last = None
    while True:
        items = [(g.name, _label(g)) for g in sorted(app.cfg.groups, key=lambda g: g.name)]
        items.append((NEW, _("Neue Gruppe anlegen")))
        choice = app.ui.menu(_("Gruppen fassen Benutzer zusammen. Rechte für eine Gruppe\n"
                             "gelten für alle Mitglieder. Gruppe wählen = bearbeiten."),
                             items, default=last, title=_("Gruppen"), help=HELP.GROUPS)
        if choice is None:
            return
        last = choice
        if choice == NEW:
            create(app)
        else:
            edit(app, choice)


def _ask_members(app, group: Group) -> list | None:
    if not app.cfg.users:
        app.ui.msgbox(_("Es gibt noch keine Samba-Benutzer (Menü 2)."))
        return None
    return app.ui.checklist(
        _("Mitglieder der Gruppe '{name}' (Leertaste = an/aus):").format(name=group.name),
        [(u.name, "", u.name in group.members)
         for u in sorted(app.cfg.users, key=lambda u: u.name)],
        title=_("Mitglieder"))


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
    name = ui.ask_valid(_("Name der neuen Gruppe (Kleinbuchstaben, z. B. familie):"),
                        lambda n: validate.group_name(n, app.cfg), title=_("Neue Gruppe"))
    if name is None:
        return
    if app.system.group_exists(name):
        if not ui.yesno(_("Die Linux-Gruppe '{name}' existiert bereits.\n"
                          "\n"
                          "Diese Gruppe übernehmen? (Sie wird beim Löschen in hortl nicht aus Linux entfernt.)").format(name=name)):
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
            (_("Mitglieder"), ", ".join(group.members) or _("(keine)")),
            (_("Löschen"), _("Gruppe entfernen")),
        ]
        choice = ui.menu(_("Gruppe '{name}'{value}\n"
                           "Mitglieder verwalten oder Gruppe löschen.").format(name=name, value='' if group.managed else _(' (Linux-Gruppe)')),
                         items, default=last, title=_("Gruppe bearbeiten"), help=HELP.GROUP_EDIT)
        if choice is None:
            return
        last = choice
        if choice == _("Mitglieder"):
            wanted = _ask_members(app, group)
            if wanted is not None:
                _set_members(app, group, wanted)
                app.commit()
        elif choice == _("Löschen"):
            text = (_("Gruppe '{name}' wirklich löschen?\n"
                      "\n"
                      "Alle Share-Rechte dieser Gruppe werden entfernt; die Mitglieder verlieren den Zugriff, der nur über diese Gruppe bestand.").format(name=name))
            if not group.managed:
                text += _("\n\nDie Linux-Gruppe selbst bleibt bestehen.")
            if not ui.yesno(text, default_no=True):
                continue
            if group.managed and not app.run_cmd(app.system.delete_group, name):
                continue
            app.cfg.remove_group(name)
            app.commit()
            return
