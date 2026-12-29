# SPDX-License-Identifier: GPL-3.0-or-later
"""Menü 2 -> D: Dienstkonten (Programme wie Paperless) bekommen Dateizugriff."""
from __future__ import annotations

from ..i18n import _

from .. import help as HELP
from .. import validate
from ..model import SMBDATA

NEW = "+"
DOCKER = "Docker"
TYPE_NAME = "="

# Bekannte Dienste werden in der Auswahl zuerst angezeigt
KNOWN = ("paperless", "www-data", "nextcloud", "jellyfin", "plex", "emby", "immich",
         "syncthing", "photoprism", "minidlna", "transmission", "debian-transmission",
         "navidrome", "seafile", "docker")


def accounts(app) -> list:
    """[(name, von hortl eingetragen?)] aller Nicht-Samba-Mitglieder von smbdata."""
    samba = {u.name for u in app.cfg.users}
    members = set(app.system.group_members(SMBDATA) or []) - samba
    names = sorted(set(app.cfg.service_accounts) | members)
    return [(n, n in app.cfg.service_accounts) for n in names]


def docker_info(app) -> str:
    gid = app.system.group_gid(SMBDATA)
    gid_text = str(gid) if gid is not None else "<GID>"
    example = app.cfg.shares[0].path if app.cfg.shares else "/mnt/daten/scans"
    lines = [
        _("Die Gruppe {SMBDATA} hat die GID {gid_text}.").format(SMBDATA=SMBDATA, gid_text=gid_text),
        "",
        _("Docker-Container laufen nicht als Linux-Benutzer des Servers. Sie"),
        _("bekommen Dateizugriff, indem sie mit der GID {gid_text} laufen.").format(gid_text=gid_text),
        "",
        _("Beliebiger Container (docker-compose.yml):"),
        "    group_add:",
        f"      - \"{gid_text}\"",
        "    volumes:",
        f"      - {example}:/data",
        "",
        _("Paperless-ngx (docker-compose.env bzw. environment:):"),
        f"    USERMAP_GID={gid_text}",
        "    volumes:",
        f"      - {example}:/usr/src/paperless/consume",
        "",
        _("Wichtig: Neue Dateien müssen für die Gruppe schreibbar sein"),
        _("(umask 002, bei vielen Images UMASK=002), sonst können"),
        _("Windows-Benutzer sie nur lesen."),
        "",
        _("Share-Ordner:"),
    ]
    lines += [f"    [{s.name}]  {s.path}" for s in app.cfg.shares] or [_("    (keine Shares)")]
    return "\n".join(lines)


def add(app) -> None:
    ui, system = app.ui, app.system
    samba = {u.name for u in app.cfg.users}
    present = {n for n, _x in accounts(app)}
    candidates = [(n, uid) for n, uid in (system.all_accounts() or [])
                  if n not in samba and n not in present]
    known = [c for c in candidates if c[0] in KNOWN or c[0].startswith("paperless")]
    others = [c for c in candidates if c not in known]
    items = [(n, _("Dienst (UID {uid})").format(uid=uid)) for n, uid in known]
    items += [(n, _("Benutzer (UID {uid})").format(uid=uid) if uid >= 1000 else _("Systemkonto (UID {uid})").format(uid=uid))
              for n, uid in others]
    items.append((TYPE_NAME, _("Namen selbst eintippen")))
    name = ui.menu(_("Welches Programm bzw. Konto soll auf die Dateien der Shares\n"
                   "zugreifen dürfen? Bekannte Dienste stehen oben."),
                   items, title=_("Dienstkonto"), help=HELP.SERVICES)
    if name is None:
        return
    if name == TYPE_NAME:
        name = ui.ask_valid(_("Name des Linux-Kontos (z. B. paperless):"),
                            lambda n: None if validate.NAME_RE.match(n or "")
                            else _("Ungültiger Name."), title=_("Dienstkonto"))
        if name is None:
            return
        if not system.user_exists(name):
            ui.msgbox(_("Es gibt kein Linux-Konto '{name}'.\n"
                        "\n"
                        "Läuft das Programm in Docker, siehe Eintrag 'Docker'.").format(name=name))
            return
    if not ui.yesno(
            _("'{name}' bekommt Lese- und Schreibzugriff auf die Dateien ALLER Shares.\n"
              "\n"
              "Die Rechte, die du in Samba pro Share vergibst, gelten nur für die\n"
              "Anmeldung über das Netzwerk - Programme auf dem Server greifen direkt auf\n"
              "die Dateien zu (über die Gruppe {SMBDATA}).\n"
              "\n"
              "Fortfahren?").format(name=name, SMBDATA=SMBDATA), default_no=True, title=_("Dienstkonto")):
        return
    if not (app.run_cmd(system.ensure_group, SMBDATA)
            and app.run_cmd(system.add_to_group, name, SMBDATA)):
        return
    app.cfg.service_accounts.append(name)
    app.save_config()
    text = (_("'{name}' gehört jetzt zur Gruppe {SMBDATA}.\n"
              "\n"
              "Die neue Gruppe wirkt erst, wenn das Programm neu gestartet wird.\n"
              "Damit Windows-Benutzer die vom Programm angelegten Dateien bearbeiten\n"
              "können, sollte es mit umask 002 laufen (siehe Hilfe).").format(name=name, SMBDATA=SMBDATA))
    unit = f"{name}.service"
    if system.unit_property(unit, "LoadState") == "loaded":
        if ui.yesno(text + _("\n"
                             "\n"
                             "Dienst {unit} jetzt neu starten?").format(unit=unit)):
            system.restart_unit(unit)
    else:
        ui.msgbox(text, title=_("Dienstkonto"))


def remove(app, name: str) -> None:
    ui = app.ui
    if not ui.yesno(_("'{name}' den Dateizugriff entziehen?\n"
                      "\n"
                      "Das Konto wird aus der Gruppe {SMBDATA} entfernt; das Programm selbst bleibt unverändert. Wirkt nach dessen Neustart.").format(name=name, SMBDATA=SMBDATA),
                    default_no=True, title=_("Dienstkonto")):
        return
    if app.run_cmd(app.system.remove_from_group, name, SMBDATA):
        if name in app.cfg.service_accounts:
            app.cfg.service_accounts.remove(name)
            app.save_config()
        ui.msgbox(_("'{name}' hat keinen Zugriff mehr über {SMBDATA}.").format(name=name, SMBDATA=SMBDATA))


def menu(app) -> None:
    last = None
    while True:
        gid = app.system.group_gid(SMBDATA)
        items = [(n, _("Dateizugriff über smbdata") + ("" if ours else _("  (von Hand eingetragen)")))
                 for n, ours in accounts(app)]
        items += [(NEW, _("Programm/Konto Dateizugriff geben")),
                  (DOCKER, _("Werte für Docker-Container (GID {value})").format(value=gid if gid is not None else '?'))]
        choice = app.ui.menu(_("Dienstkonten: Programme auf dem Server (Paperless, Nextcloud, ...)\n"
                             "dürfen auf die Dateien der Shares zugreifen. Wählen = entziehen."),
                             items, default=last, title=_("Dienstkonten"), help=HELP.SERVICES)
        if choice is None:
            return
        last = choice
        if choice == NEW:
            add(app)
        elif choice == DOCKER:
            app.ui.textbox(docker_info(app), title="Docker")
        else:
            remove(app, choice)
