# SPDX-License-Identifier: GPL-3.0-or-later
"""Menü 7: Backup / Rollback."""
from __future__ import annotations

from ..i18n import _

import os
from datetime import datetime

from .. import help as HELP
from ..apply import list_snapshots
from ..backup import sync_units
from ..model import Config


def _label(name: str) -> str:
    try:
        stamp = datetime.strptime(name[:15], "%Y%m%d-%H%M%S")
        return _("Stand vor Änderung am ") + stamp.strftime("%d.%m.%Y %H:%M:%S")
    except ValueError:
        return name


def menu(app) -> None:
    from . import databackup

    last = None
    while True:
        choice = app.ui.menu(_("Backup: Daten der Shares sichern und frühere\n"
                             "Einstellungen von hortl zurückholen."), [
            (_("Datensicherung"), _("Shares automatisch sichern (USB-Platte, Cloud)")),
            (_("Konfiguration"), _("Frühere hortl-Einstellungen zurückholen")),
        ], default=last, title="Backup", help=HELP.BACKUP)
        if choice is None:
            return
        last = choice
        if choice == _("Datensicherung"):
            databackup.menu(app)
        else:
            config_menu(app)


def config_menu(app) -> None:
    ui = app.ui
    while True:
        snaps = [s for s in list_snapshots(app.paths)
                 if os.path.exists(os.path.join(app.paths.backup_dir, s, "config.json"))]
        if not snaps:
            ui.msgbox(_("Noch keine Sicherungen vorhanden.\n"
                        "\n"
                        "Vor jeder Änderung wird der vorherige Stand automatisch gesichert (die letzten 10, in {backup_dir}).").format(backup_dir=app.paths.backup_dir), title="Backup")
            return
        choice = ui.menu(_("Gesicherte hortl-Einstellungen (neueste zuerst).\n"
                         "Enthält Shares, Rechte, globale Einstellungen und Sicherungsjobs."),
                         [(s, _label(s)) for s in snaps], title="Backup",
                         help=HELP.CONFIG_BACKUP)
        if choice is None:
            return
        folder = os.path.join(app.paths.backup_dir, choice)
        action = ui.menu(_label(choice) + _("\nAnsehen oder wieder aktivieren."), [
            (_("Anzeigen"), _("smb.conf dieses Stands anzeigen")),
            (_("Wiederherstellen"), _("Diesen Stand wieder aktivieren")),
        ], title="Backup", help=HELP.CONFIG_BACKUP)
        if action == _("Anzeigen"):
            conf = os.path.join(folder, "smb.conf")
            text = open(conf, encoding="utf-8").read() if os.path.exists(conf) else ""
            ui.textbox(text, title=choice)
        elif action == _("Wiederherstellen"):
            if not ui.yesno(_("{label} wiederherstellen?\n"
                              "\n"
                              "Der aktuelle Stand wird vorher ebenfalls gesichert.\n"
                              "\n"
                              "Hinweis: Benutzerkonten und Passwörter werden dabei nicht verändert, nur Shares, Rechte und Einstellungen.").format(label=_label(choice)),
                            default_no=True):
                continue
            app.cfg = Config.load(os.path.join(folder, "config.json"))
            if app.commit(restart_nmbd=True):
                # Sicherungsjobs gehören zur Konfiguration: Timer angleichen
                app.run_cmd(sync_units, app.cfg, app.bpaths, app.system)
                ui.msgbox(_("Wiederhergestellt."))
            return
