"""Menü 7: Backup / Rollback."""
from __future__ import annotations

import os
from datetime import datetime

from .. import help as HELP
from ..apply import list_snapshots
from ..backup import sync_units
from ..model import Config


def _label(name: str) -> str:
    try:
        stamp = datetime.strptime(name[:15], "%Y%m%d-%H%M%S")
        return "Stand vor Änderung am " + stamp.strftime("%d.%m.%Y %H:%M:%S")
    except ValueError:
        return name


def menu(app) -> None:
    from . import databackup

    last = None
    while True:
        choice = app.ui.menu("Backup: Daten der Shares sichern und frühere\n"
                             "Einstellungen von smb-config zurückholen.", [
            ("Datensicherung", "Shares automatisch sichern (USB-Platte, pCloud)"),
            ("Konfiguration", "Frühere smb-config-Einstellungen zurückholen"),
        ], default=last, title="Backup", help=HELP.BACKUP)
        if choice is None:
            return
        last = choice
        if choice == "Datensicherung":
            databackup.menu(app)
        else:
            config_menu(app)


def config_menu(app) -> None:
    ui = app.ui
    while True:
        snaps = [s for s in list_snapshots(app.paths)
                 if os.path.exists(os.path.join(app.paths.backup_dir, s, "config.json"))]
        if not snaps:
            ui.msgbox("Noch keine Sicherungen vorhanden.\n\n"
                      "Vor jeder Änderung wird der vorherige Stand automatisch gesichert "
                      f"(die letzten 10, in {app.paths.backup_dir}).", title="Backup")
            return
        choice = ui.menu("Gesicherte smb-config-Einstellungen (neueste zuerst).\n"
                         "Enthält Shares, Rechte, globale Einstellungen und Sicherungsjobs.",
                         [(s, _label(s)) for s in snaps], title="Backup",
                         help=HELP.CONFIG_BACKUP)
        if choice is None:
            return
        folder = os.path.join(app.paths.backup_dir, choice)
        action = ui.menu(_label(choice) + "\nAnsehen oder wieder aktivieren.", [
            ("Anzeigen", "smb.conf dieses Stands anzeigen"),
            ("Wiederherstellen", "Diesen Stand wieder aktivieren"),
        ], title="Backup", help=HELP.CONFIG_BACKUP)
        if action == "Anzeigen":
            conf = os.path.join(folder, "smb.conf")
            text = open(conf, encoding="utf-8").read() if os.path.exists(conf) else ""
            ui.textbox(text, title=choice)
        elif action == "Wiederherstellen":
            if not ui.yesno(f"{_label(choice)} wiederherstellen?\n\n"
                            "Der aktuelle Stand wird vorher ebenfalls gesichert.\n\n"
                            "Hinweis: Benutzerkonten und Passwörter werden dabei nicht "
                            "verändert, nur Shares, Rechte und Einstellungen.",
                            default_no=True):
                continue
            app.cfg = Config.load(os.path.join(folder, "config.json"))
            if app.commit(restart_nmbd=True):
                # Sicherungsjobs gehören zur Konfiguration: Timer angleichen
                app.run_cmd(sync_units, app.cfg, app.bpaths, app.system)
                ui.msgbox("Wiederhergestellt.")
            return
