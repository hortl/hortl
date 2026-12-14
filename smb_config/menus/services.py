"""Menü 2 -> D: Dienstkonten (Programme wie Paperless) bekommen Dateizugriff."""
from __future__ import annotations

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
    """[(name, von smb-config eingetragen?)] aller Nicht-Samba-Mitglieder von smbdata."""
    samba = {u.name for u in app.cfg.users}
    members = set(app.system.group_members(SMBDATA) or []) - samba
    names = sorted(set(app.cfg.service_accounts) | members)
    return [(n, n in app.cfg.service_accounts) for n in names]


def docker_info(app) -> str:
    gid = app.system.group_gid(SMBDATA)
    gid_text = str(gid) if gid is not None else "<GID>"
    example = app.cfg.shares[0].path if app.cfg.shares else "/mnt/daten/scans"
    lines = [
        f"Die Gruppe {SMBDATA} hat die GID {gid_text}.",
        "",
        "Docker-Container laufen nicht als Linux-Benutzer des Pi. Sie",
        f"bekommen Dateizugriff, indem sie mit der GID {gid_text} laufen.",
        "",
        "Beliebiger Container (docker-compose.yml):",
        "    group_add:",
        f"      - \"{gid_text}\"",
        "    volumes:",
        f"      - {example}:/data",
        "",
        "Paperless-ngx (docker-compose.env bzw. environment:):",
        f"    USERMAP_GID={gid_text}",
        "    volumes:",
        f"      - {example}:/usr/src/paperless/consume",
        "",
        "Wichtig: Neue Dateien müssen für die Gruppe schreibbar sein",
        "(umask 002, bei vielen Images UMASK=002), sonst können",
        "Windows-Benutzer sie nur lesen.",
        "",
        "Share-Ordner:",
    ]
    lines += [f"    [{s.name}]  {s.path}" for s in app.cfg.shares] or ["    (keine Shares)"]
    return "\n".join(lines)


def add(app) -> None:
    ui, system = app.ui, app.system
    samba = {u.name for u in app.cfg.users}
    present = {n for n, _ in accounts(app)}
    candidates = [(n, uid) for n, uid in (system.all_accounts() or [])
                  if n not in samba and n not in present]
    known = [c for c in candidates if c[0] in KNOWN or c[0].startswith("paperless")]
    others = [c for c in candidates if c not in known]
    items = [(n, f"Dienst (UID {uid})") for n, uid in known]
    items += [(n, f"Benutzer (UID {uid})" if uid >= 1000 else f"Systemkonto (UID {uid})")
              for n, uid in others]
    items.append((TYPE_NAME, "Namen selbst eintippen"))
    name = ui.menu("Welches Programm bzw. Konto soll auf die Dateien der Shares\n"
                   "zugreifen dürfen? Bekannte Dienste stehen oben.",
                   items, title="Dienstkonto", help=HELP.SERVICES)
    if name is None:
        return
    if name == TYPE_NAME:
        name = ui.ask_valid("Name des Linux-Kontos (z. B. paperless):",
                            lambda n: None if validate.NAME_RE.match(n or "")
                            else "Ungültiger Name.", title="Dienstkonto")
        if name is None:
            return
        if not system.user_exists(name):
            ui.msgbox(f"Es gibt kein Linux-Konto '{name}'.\n\n"
                      "Läuft das Programm in Docker, siehe Eintrag 'Docker'.")
            return
    if not ui.yesno(
            f"'{name}' bekommt Lese- und Schreibzugriff auf die Dateien ALLER Shares.\n\n"
            "Die Rechte, die du in Samba pro Share vergibst, gelten nur für die\n"
            "Anmeldung über das Netzwerk - Programme auf dem Pi greifen direkt auf\n"
            f"die Dateien zu (über die Gruppe {SMBDATA}).\n\n"
            "Fortfahren?", default_no=True, title="Dienstkonto"):
        return
    if not (app.run_cmd(system.ensure_group, SMBDATA)
            and app.run_cmd(system.add_to_group, name, SMBDATA)):
        return
    app.cfg.service_accounts.append(name)
    app.save_config()
    text = (f"'{name}' gehört jetzt zur Gruppe {SMBDATA}.\n\n"
            "Die neue Gruppe wirkt erst, wenn das Programm neu gestartet wird.\n"
            "Damit Windows-Benutzer die vom Programm angelegten Dateien bearbeiten\n"
            "können, sollte es mit umask 002 laufen (siehe Hilfe).")
    unit = f"{name}.service"
    if system.unit_property(unit, "LoadState") == "loaded":
        if ui.yesno(text + f"\n\nDienst {unit} jetzt neu starten?"):
            system.restart_unit(unit)
    else:
        ui.msgbox(text, title="Dienstkonto")


def remove(app, name: str) -> None:
    ui = app.ui
    if not ui.yesno(f"'{name}' den Dateizugriff entziehen?\n\n"
                    f"Das Konto wird aus der Gruppe {SMBDATA} entfernt; das Programm "
                    "selbst bleibt unverändert. Wirkt nach dessen Neustart.",
                    default_no=True, title="Dienstkonto"):
        return
    if app.run_cmd(app.system.remove_from_group, name, SMBDATA):
        if name in app.cfg.service_accounts:
            app.cfg.service_accounts.remove(name)
            app.save_config()
        ui.msgbox(f"'{name}' hat keinen Zugriff mehr über {SMBDATA}.")


def menu(app) -> None:
    last = None
    while True:
        gid = app.system.group_gid(SMBDATA)
        items = [(n, "Dateizugriff über smbdata" + ("" if ours else "  (von Hand eingetragen)"))
                 for n, ours in accounts(app)]
        items += [(NEW, "Programm/Konto Dateizugriff geben"),
                  (DOCKER, f"Werte für Docker-Container (GID {gid if gid is not None else '?'})")]
        choice = app.ui.menu("Dienstkonten: Programme auf dem Pi (Paperless, Nextcloud, ...)\n"
                             "dürfen auf die Dateien der Shares zugreifen. Wählen = entziehen.",
                             items, default=last, title="Dienstkonten", help=HELP.SERVICES)
        if choice is None:
            return
        last = choice
        if choice == NEW:
            add(app)
        elif choice == DOCKER:
            app.ui.textbox(docker_info(app), title="Docker")
        else:
            remove(app, choice)
