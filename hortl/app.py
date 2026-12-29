# SPDX-License-Identifier: GPL-3.0-or-later
"""Anwendungszustand und Hauptmenü."""
from __future__ import annotations

from .i18n import _

import os
import shutil

from . import __version__
from . import about, i18n
from . import help as HELP
from .banner import APP_NAME, BANNER_WIDTH, banner, subtitle
from .apply import ApplyError, Paths, apply, snapshot
from .backup import BackupPaths, failed_jobs, sync_units
from .model import Config
from .system import CommandError, System
from .ui import UI


class App:
    def __init__(self, ui: UI, system: System, paths: Paths, cfg: Config,
                 bpaths: BackupPaths | None = None):
        self.ui = ui
        self.system = system
        self.paths = paths
        self.cfg = cfg
        self.bpaths = bpaths or BackupPaths()

    def save_backup_config(self) -> bool:
        """Speichert Sicherungsjobs (ohne smb.conf/Samba anzufassen) und setzt die Timer."""
        try:
            snapshot(self.paths)
            self.cfg.save(self.paths.config_json)  # im Probelauf: Temp-Ordner
            sync_units(self.cfg, self.bpaths, self.system)
            return True
        except (CommandError, OSError) as exc:
            self.ui.msgbox(_("Speichern der Sicherungseinstellungen fehlgeschlagen:\n"
                             "\n"
                             "{exc}").format(exc=exc),
                           title=_("Fehler"))
            return False

    def save_config(self) -> bool:
        """Speichert Einstellungen, die smb.conf nicht betreffen (z. B. Dienstkonten)."""
        try:
            snapshot(self.paths)
            self.cfg.save(self.paths.config_json)
            return True
        except OSError as exc:
            self.ui.msgbox(_("Speichern fehlgeschlagen:\n"
                             "\n"
                             "{exc}").format(exc=exc), title=_("Fehler"))
            return False

    # ---- Änderungen übernehmen ------------------------------------------
    def commit(self, restart_nmbd: bool = False, restart: bool = False) -> bool:
        """Schreibt die aktuelle Konfiguration und lädt Samba neu.

        restart=True startet smbd neu (nötig für Netzwerk-Optionen; trennt
        verbundene Rechner kurz). Schlägt die Prüfung fehl, wird nichts
        übernommen und der zuletzt gültige Stand wieder geladen.
        """
        try:
            warnings = apply(self.cfg, self.paths, self.system,
                             restart_nmbd=restart_nmbd, restart=restart)
        except ApplyError as exc:
            self.ui.msgbox(_("Die Änderung wurde NICHT übernommen, weil Samba die neue Konfiguration ablehnt:\n"
                             "\n"
                             "{exc}").format(exc=exc), title=_("Fehler"))
            self.reload()
            return False
        except CommandError as exc:
            self.ui.msgbox(_("Die Konfiguration wurde geschrieben, aber ein Systembefehl ist fehlgeschlagen:\n"
                             "\n"
                             "{exc}").format(exc=exc), title=_("Fehler"))
            return False
        if warnings:
            self.ui.msgbox(_("Übernommen. Hinweise von testparm:\n\n") + warnings, title=_("Hinweis"))
        return True

    def reload(self) -> None:
        if os.path.exists(self.paths.config_json):
            self.cfg = Config.load(self.paths.config_json)

    def run_cmd(self, func, *args) -> bool:
        """Führt einen Systembefehl aus und zeigt Fehler im Dialog."""
        try:
            func(*args)
            return True
        except CommandError as exc:
            self.ui.msgbox(_("Befehl fehlgeschlagen:\n"
                             "\n"
                             "{exc}").format(exc=exc), title=_("Fehler"))
            return False

    # ---- Sprache und Info ------------------------------------------------
    def language_menu(self) -> None:
        current = i18n.language()
        choice = self.ui.radiolist(
            "Sprache / Language",
            [(code, i18n.NAMES.get(code, code), code == current) for code in i18n.available()],
            title="hortl")
        if not choice or choice == current:
            return
        self.cfg.language = choice
        if self.save_config():
            os.system("clear")
            i18n.restart_in(choice)

    def about_menu(self) -> None:
        self.ui.textbox(about.about_text(), title=_("Über hortl"))

    # ---- Hauptmenü --------------------------------------------------------
    def header(self, menu_items: int) -> str:
        """Titelgrafik, wenn das Terminal groß genug ist, sonst eine Zeile."""
        mode = _("  [PROBELAUF]") if self.system.dry_run else ""
        stats = (_("{n_shares} Share(s) · {n_users} Benutzer · {n_groups} Gruppe(n){mode}").format(n_shares=len(self.cfg.shares), n_users=len(self.cfg.users), n_groups=len(self.cfg.groups), mode=mode))
        failed = failed_jobs(self.cfg, self.bpaths)
        if failed:
            stats += _("\n(!) Datensicherung fehlgeschlagen: ") + ", ".join(failed)
        from .menus.disks import low_space_warning
        space = low_space_warning(self)
        if space:
            stats += "\n" + space
        stats += _("\nBereich wählen - Erklärungen unter '? Hilfe'")
        cols, rows = shutil.get_terminal_size((80, 24))
        art = banner(subtitle(__version__))
        art_lines = art.count("\n") + 1
        # Platz: Rahmen/Buttons (~8) + Grafik + Leerzeile + Kopfzeilen + Menüeinträge (+ Hilfe)
        head_lines = stats.count("\n") + 1
        if cols >= BANNER_WIDTH + 12 and rows >= 8 + art_lines + 1 + head_lines + menu_items + 2:
            centered = "\n".join(line.center(BANNER_WIDTH).rstrip() for line in stats.split("\n"))
            return f"{art}\n\n{centered}"
        return f"{APP_NAME} {__version__}\n{stats}"

    def run(self) -> None:
        from .menus import backup, disks, groups, settings, shares, status, users

        entries = [
            ("1 Shares", _("Freigegebene Ordner und ihre Zugriffsrechte"), shares.menu),
            (_("2 Benutzer"), _("Konten für die Anmeldung unter Windows"), users.menu),
            (_("3 Gruppen"), _("Benutzer zusammenfassen für gemeinsame Rechte"), groups.menu),
            ("4 Global", _("Servername, Netzwerk, Sicherheit, Protokoll"), settings.global_menu),
            ("5 Windows", _("Server im Explorer unter 'Netzwerk' anzeigen"), settings.wsdd_menu),
            (_("6 Status"), _("Dienste, Verbindungen, Anmeldungen, Reparatur"), status.menu),
            ("7 Backup", _("Datensicherung (USB, Cloud), frühere Stände"), backup.menu),
            (_("8 Datenträger"), _("Platten einbinden, Speicherplatz, Belegung"), disks.menu),
            (_("9 Sprache"), "Sprache / Language: " + i18n.NAMES.get(i18n.language(), ""),
             App.language_menu),
            (_("0 Über hortl"), _("Version, Lizenz, Haftungsausschluss, hortl.de"),
             App.about_menu),
        ]
        actions = {tag: func for tag, _x, func in entries}
        last = None
        while True:
            choice = self.ui.menu(
                self.header(len(entries)),
                [(tag, desc) for tag, desc, _x in entries],
                default=last, ok=_("Auswählen"), cancel=_("Beenden"),
                title=f"{APP_NAME} {__version__}", help=HELP.MAIN,
            )
            if choice is None:
                return
            last = choice
            actions[choice](self)
