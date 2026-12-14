"""Menü 6: Status und Reparatur."""
from __future__ import annotations

import os

from .. import help as HELP
from ..model import SMBDATA
from ..render import render
from ..system import WSDD_PACKAGES
from .common import share_summary
from .settings import show_auth_log


def _state(app, service: str) -> str:
    return "aktiv" if app.system.service_active(service) else "NICHT aktiv"


def overview(app) -> str:
    s = app.system
    lines = [
        f"Samba:        {s.samba_version()}",
        f"smbd:         {_state(app, 'smbd')}",
        "nmbd:         " + ("aus (NetBIOS abgeschaltet)" if app.cfg.globals.disable_netbios
                            else _state(app, 'nmbd')),
    ]
    wsdd = next((p for p in WSDD_PACKAGES if s.package_installed(p)), None)
    lines.append(f"{(wsdd or 'wsdd') + ':':<14}{_state(app, wsdd) if wsdd else 'nicht installiert'}")
    lines += ["", "Shares:"]
    for share in sorted(app.cfg.shares, key=lambda x: x.name.casefold()):
        missing = "" if os.path.isdir(share.path) else "   <- ORDNER FEHLT"
        lines.append(f"  [{share.name}] {share_summary(share)}{missing}")
    if not app.cfg.shares:
        lines.append("  (keine)")
    from .disks import space_lines
    lines += ["", "Speicherplatz:"] + (space_lines(app) or ["  (keine Angaben)"])
    lines += ["", f"Konfiguration: {app.paths.config_json}",
              f"smb.conf:      {app.paths.smb_conf}"]
    return "\n".join(lines)


def repair_dirs(app) -> None:
    ui = app.ui
    shares = [s for s in app.cfg.shares if os.path.isdir(s.path)]
    if not shares:
        ui.msgbox("Keine vorhandenen Share-Ordner gefunden.")
        return
    recursive = ui.yesno(
        "Ordnerrechte für alle Shares neu setzen.\n\n"
        "Auch alle enthaltenen Dateien und Unterordner anpassen?\n"
        f"(Gruppe {SMBDATA}, Gruppe darf lesen/schreiben)\n\n"
        "Nein = nur die Share-Ordner selbst.", default_no=True)
    if not app.run_cmd(app.system.ensure_group, SMBDATA):
        return
    done = [s.name for s in shares
            if app.run_cmd(app.system.prepare_dir, s.path, s.guest, recursive)]
    ui.msgbox("Ordnerrechte gesetzt für: " + ", ".join(done))


def menu(app) -> None:
    ui = app.ui
    last = None
    while True:
        choice = ui.menu("Status: Zustand von Samba prüfen und Probleme beheben.", [
            ("Übersicht", "Dienste und Shares"),
            ("Clients", "Verbundene Rechner und offene Dateien"),
            ("Anmeldungen", "Protokollierte Anmeldeversuche"),
            ("Prüfen", "Aktuelle smb.conf mit testparm prüfen"),
            ("Anzeigen", "Erzeugte smb.conf anzeigen"),
            ("Reparieren", "Ordnerrechte aller Shares neu setzen"),
        ], default=last, title="Status", help=HELP.STATUS)
        if choice is None:
            return
        last = choice
        if choice == "Übersicht":
            ui.textbox(overview(app), title="Übersicht")
        elif choice == "Clients":
            ui.textbox(app.system.smbstatus("-b") + "\n\n" + app.system.smbstatus("-L"),
                       title="Verbundene Clients")
        elif choice == "Anmeldungen":
            show_auth_log(app)
        elif choice == "Prüfen":
            ok, messages = app.system.testparm(app.paths.smb_conf)
            ui.textbox(("OK - keine Fehler.\n\n" if ok else "FEHLER:\n\n") + messages,
                       title="testparm")
        elif choice == "Anzeigen":
            include = app.paths.local_include if os.path.exists(app.paths.local_include) else None
            ui.textbox(render(app.cfg, include), title="smb.conf")
        elif choice == "Reparieren":
            repair_dirs(app)
