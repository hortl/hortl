# SPDX-License-Identifier: GPL-3.0-or-later
"""Menü 6: Status und Reparatur."""
from __future__ import annotations

from ..i18n import _

import os

from .. import help as HELP
from ..model import SMBDATA
from ..render import render
from ..system import WSDD_PACKAGES
from .common import share_summary
from .settings import show_auth_log


def _state(app, service: str) -> str:
    return _("aktiv") if app.system.service_active(service) else _("NICHT aktiv")


def overview(app) -> str:
    s = app.system
    lines = [
        f"Samba:        {s.samba_version()}",
        f"smbd:         {_state(app, 'smbd')}",
        "nmbd:         " + (_("aus (NetBIOS abgeschaltet)") if app.cfg.globals.disable_netbios
                            else _state(app, 'nmbd')),
    ]
    wsdd = next((p for p in WSDD_PACKAGES if s.package_installed(p)), None)
    lines.append(f"{(wsdd or 'wsdd') + ':':<14}{_state(app, wsdd) if wsdd else 'nicht installiert'}")
    lines += ["", "Shares:"]
    for share in sorted(app.cfg.shares, key=lambda x: x.name.casefold()):
        missing = "" if os.path.isdir(share.path) else _("   <- ORDNER FEHLT")
        lines.append(f"  [{share.name}] {share_summary(share)}{missing}")
    if not app.cfg.shares:
        lines.append(_("  (keine)"))
    from .disks import space_lines
    lines += ["", _("Speicherplatz:")] + (space_lines(app) or [_("  (keine Angaben)")])
    lines += ["", _("Konfiguration: {config_json}").format(config_json=app.paths.config_json),
              f"smb.conf:      {app.paths.smb_conf}"]
    return "\n".join(lines)


def repair_dirs(app) -> None:
    ui = app.ui
    shares = [s for s in app.cfg.shares if os.path.isdir(s.path) and not app.cfg.in_backup(s.path)]
    if not shares:
        ui.msgbox(_("Keine vorhandenen Share-Ordner gefunden."))
        return
    recursive = ui.yesno(
        _("Ordnerrechte für alle Shares neu setzen.\n"
          "\n"
          "Auch alle enthaltenen Dateien und Unterordner anpassen?\n"
          "(Gruppe {SMBDATA}, Gruppe darf lesen/schreiben)\n"
          "\n"
          "Nein = nur die Share-Ordner selbst.").format(SMBDATA=SMBDATA), default_no=True)
    if not app.run_cmd(app.system.ensure_group, SMBDATA):
        return
    done = [s.name for s in shares
            if app.run_cmd(app.system.prepare_dir, s.path, s.guest, recursive)]
    ui.msgbox(_("Ordnerrechte gesetzt für: ") + ", ".join(done))


def menu(app) -> None:
    ui = app.ui
    last = None
    while True:
        choice = ui.menu(_("Status: Zustand von Samba prüfen und Probleme beheben."), [
            (_("Übersicht"), _("Dienste und Shares")),
            ("Clients", _("Verbundene Rechner und offene Dateien")),
            (_("Anmeldungen"), _("Protokollierte Anmeldeversuche")),
            (_("Prüfen"), _("Aktuelle smb.conf mit testparm prüfen")),
            (_("Anzeigen"), _("Erzeugte smb.conf anzeigen")),
            (_("Reparieren"), _("Ordnerrechte aller Shares neu setzen")),
        ], default=last, title=_("Status"), help=HELP.STATUS)
        if choice is None:
            return
        last = choice
        if choice == _("Übersicht"):
            ui.textbox(overview(app), title=_("Übersicht"))
        elif choice == "Clients":
            ui.textbox(app.system.smbstatus("-b") + "\n\n" + app.system.smbstatus("-L"),
                       title=_("Verbundene Clients"))
        elif choice == _("Anmeldungen"):
            show_auth_log(app)
        elif choice == _("Prüfen"):
            ok, messages = app.system.testparm(app.paths.smb_conf)
            ui.textbox((_("OK - keine Fehler.\n\n") if ok else _("FEHLER:\n\n")) + messages,
                       title="testparm")
        elif choice == _("Anzeigen"):
            include = app.paths.local_include if os.path.exists(app.paths.local_include) else None
            ui.textbox(render(app.cfg, include), title="smb.conf")
        elif choice == _("Reparieren"):
            repair_dirs(app)
