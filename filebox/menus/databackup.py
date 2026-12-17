"""Menü 7 Backup -> Datensicherung (restic auf USB-Platte bzw. über rclone in die Cloud)."""
from __future__ import annotations

import os
import posixpath
from datetime import datetime

from .. import backup as bk
from .. import help as HELP
from ..model import BackupJob
from ..system import CommandError
from ..validate import NAME_RE

NEW = "+"
TOOLS = "Programme"
FSTAB_TYPES = ("ext4", "ext3", "ext2", "btrfs", "xfs", "exfat", "vfat", "ntfs3")

REMOTES = "Verbindungen"
OTHER = "andere"

# Auswahl beim Einrichten einer neuen Cloud-Verbindung
PROVIDER_MENU = [
    ("drive", "Google Drive"),
    ("onedrive", "Microsoft OneDrive"),
    ("dropbox", "Dropbox"),
    ("pcloud", "pCloud"),
    ("webdav", "Nextcloud / ownCloud / WebDAV"),
    ("sftp", "SFTP-Server (NAS, Hetzner Storage Box, eigener Server)"),
    (OTHER, "Alle weiteren Dienste (S3, Backblaze B2, MEGA, Box, ...)"),
]

AUTHORIZE_HELP = """\
{name}-Verbindung einrichten (einmalig)

Der Pi hat keinen Browser, deshalb erfolgt die Anmeldung an deinem PC:

 1. rclone für Windows laden: https://rclone.org/downloads/
    (ZIP entpacken, kein Installieren nötig)
 2. Im entpackten Ordner PowerShell öffnen und ausführen:
       .\\rclone.exe authorize "{type}"
 3. Im Browser bei {name} anmelden und den Zugriff erlauben.
 4. In PowerShell erscheint ein Block zwischen ---> und <---End paste.
    Diesen Block kopieren.

Danach fügst du ihn hier im Terminal ein (im SSH-Fenster meist mit
Rechtsklick oder Strg+Umschalt+V)."""

PC_HELP = """\
Verbindung am PC einrichten und übernehmen

rclone kennt über 70 Dienste. Am PC mit Browser geht die Anmeldung
am einfachsten:

 1. rclone für Windows laden: https://rclone.org/downloads/
    (ZIP entpacken, kein Installieren nötig)
 2. Im entpackten Ordner PowerShell öffnen und ausführen:
       .\\rclone.exe config
    n (neue Verbindung) -> Name -> Dienst aus der Liste wählen
    -> Fragen beantworten (meist genügt Enter für den Vorschlag)
    -> Anmeldung im Browser bestätigen.
 3. Danach ausgeben lassen:
       .\\rclone.exe config show <name>
 4. Die Ausgabe ab der Zeile [<name>] kopieren.

Danach fügst du sie hier im Terminal ein."""

WIZARD_HELP = """\
Der Einrichtungs-Assistent von rclone startet jetzt im Terminal.

  n            neue Verbindung anlegen
  name>        Name, z. B. onedrive (Kleinbuchstaben)
  Storage>     Nummer oder Name des Dienstes, z. B. onedrive, s3, b2
  Fragen       meist genügt Enter für den Vorschlag
  Use web browser to automatically authenticate?   ->  n
               rclone zeigt dann einen Befehl "rclone authorize ...",
               den du am PC ausführst; das Ergebnis hier einfügen.
  q            Assistent beenden, zurück zu filebox

Die Verbindung wird in der rclone.conf von filebox gespeichert."""


def _fmt_time(iso: str | None) -> str:
    try:
        return datetime.fromisoformat(iso).strftime("%d.%m.%Y %H:%M")
    except (TypeError, ValueError):
        return iso or "?"


def _last(app, job: BackupJob) -> str:
    st = bk.load_status(app.bpaths, job.name)
    if not st:
        return "noch nie gelaufen"
    return ("OK " if st.get("ok") else "FEHLER ") + _fmt_time(st.get("finished") or st.get("started"))


def _schedule(job: BackupJob) -> str:
    return f"täglich {job.time}" if job.enabled else "pausiert"


def _shares_label(app, job: BackupJob) -> str:
    if job.shares:
        return ", ".join(job.shares)
    names = ", ".join(s.name for s in app.cfg.shares) or "noch keine"
    return f"alle ({names})"


# ---------------------------------------------------------------------------
def menu(app) -> None:
    last = None
    while True:
        items = [(j.name, f"{bk.job_label(j, app.bpaths):<14} {_schedule(j):<15} {_last(app, j)}")
                 for j in app.cfg.backup_jobs]
        items += [(NEW, "Neue Sicherung einrichten"),
                  (REMOTES, "Cloud-Verbindungen anzeigen / entfernen"),
                  (TOOLS, "restic / rclone prüfen und installieren")]
        choice = app.ui.menu("Automatische, verschlüsselte Sicherung der Shares (restic).\n"
                             "Sicherung wählen = bedienen, '+' = neue einrichten.",
                             items, default=last, title="Datensicherung", help=HELP.DATABACKUP)
        if choice is None:
            return
        last = choice
        if choice == NEW:
            create(app)
        elif choice == TOOLS:
            tools_menu(app)
        elif choice == REMOTES:
            remotes_menu(app)
        else:
            edit(app, choice)


# ---------------------------------------------------------------------------
# Programme
# ---------------------------------------------------------------------------
def ensure_tools(app, kind: str) -> bool:
    needed = ["restic"] + (["rclone"] if kind != "usb" else [])
    missing = [t for t in needed if not app.system.which(t)]
    if not missing:
        return True
    if not app.ui.yesno("Für diese Sicherung werden benötigt: " + ", ".join(missing)
                        + "\n\nJetzt installieren (apt)?"):
        return False
    app.ui.infobox("Installiere " + ", ".join(missing) + " … bitte warten")
    return app.run_cmd(app.system.apt_install, *missing)


def _version(app, tool: str) -> str:
    if not app.system.which(tool):
        return "nicht installiert"
    proc = app.system.run([tool, "version"], mutating=False)
    first = (proc.stdout or "").strip().splitlines()
    return first[0] if first else "installiert"


def tools_menu(app) -> None:
    text = (f"restic: {_version(app, 'restic')}\n"
            f"rclone: {_version(app, 'rclone')}\n\n"
            "restic sichert und verschlüsselt, rclone stellt die Verbindung zum "
            "Cloud-Dienst her (Google Drive, OneDrive, Dropbox, pCloud, Nextcloud, ...).")
    missing = [t for t in ("restic", "rclone") if not app.system.which(t)]
    if not missing:
        app.ui.msgbox(text, title="Programme")
        return
    if app.ui.yesno(text + "\n\nFehlende Programme jetzt installieren?", title="Programme"):
        app.ui.infobox("Installiere " + ", ".join(missing) + " … bitte warten")
        app.run_cmd(app.system.apt_install, *missing)


# ---------------------------------------------------------------------------
# Einrichten
# ---------------------------------------------------------------------------
def _validate_job_name(app, name: str) -> str | None:
    if not NAME_RE.match(name or ""):
        return "Erlaubt: Kleinbuchstaben, Ziffern, '_' und '-', beginnend mit einem Buchstaben."
    if app.cfg.find_job(name):
        return f"Eine Sicherung '{name}' existiert bereits."
    return None


def create(app) -> None:
    ui = app.ui
    kind = ui.radiolist("Wohin soll gesichert werden?",
                        [("usb", "USB-Platte am Pi", True),
                         ("cloud", "Cloud-Speicher (Google Drive, OneDrive, Dropbox, "
                                   "pCloud, Nextcloud, ...)", False)],
                        title="Neue Sicherung")
    if kind is None or not ensure_tools(app, kind):
        return
    name = ui.ask_valid("Name der Sicherung (z. B. usb oder cloud):",
                        lambda n: _validate_job_name(app, n),
                        "" if app.cfg.find_job(kind) else kind, title="Neue Sicherung")
    if name is None:
        return
    job = BackupJob(name=name, kind=kind, location="",
                    time="03:00" if kind == "usb" else "04:00")
    if not (setup_usb(app, job) if kind == "usb" else setup_cloud(app, job)):
        return
    if not choose_shares(app, job):
        return
    time = ask_time(app, job.time)
    if time is None:
        return
    job.time = time
    if not init_repo(app, job):
        return
    app.cfg.backup_jobs.append(job)
    if not app.save_backup_config():
        app.reload()
        return
    show_key(app, job, first=True)
    if ui.yesno(f"Sicherung '{job.name}' ist eingerichtet (täglich {job.time}).\n\n"
                "Erste Sicherung jetzt starten? Sie läuft im Hintergrund; "
                "die erste kann je nach Datenmenge Stunden dauern."):
        run_now(app, job)


def setup_usb(app, job: BackupJob) -> bool:
    ui = app.ui
    mounts = app.system.mounts()
    if not mounts:
        ui.msgbox("Es ist keine USB-Platte eingehängt.\n\n"
                  "Platte anschließen und einhängen, z. B.:\n"
                  "   sudo mkdir -p /mnt/backup\n"
                  "   sudo mount /dev/sda1 /mnt/backup\n\n"
                  "Danach die Sicherung erneut einrichten.", title="USB-Platte")
        return False
    items = [(m["target"], f"{m['source']}  {m['fstype']}  frei "
                          f"{bk.human_bytes(app.system.free_space(m['target']))}")
             for m in mounts]
    target = ui.menu("Auf welche Platte soll gesichert werden?\n"
                     "(Die Sicherung landet im Ordner filebox-backup.)", items,
                     title="USB-Platte", help=HELP.USB_SELECT)
    if target is None:
        return False
    mount = next(m for m in mounts if m["target"] == target)
    job.location = posixpath.join(target, "filebox-backup")
    job.disk_uuid = mount["uuid"]
    if not app.system.in_fstab(target, mount["uuid"]):
        if mount["uuid"] and mount["fstype"] in FSTAB_TYPES:
            if ui.yesno(f"{target} wird nach einem Neustart nicht automatisch eingehängt.\n\n"
                        "Eintrag in /etc/fstab anlegen? Mit der Option 'nofail' startet der Pi "
                        "auch dann normal, wenn die Platte einmal fehlt.\n"
                        "(Sicherung der alten Datei: /etc/fstab.filebox.bak)"):
                app.run_cmd(app.system.add_fstab, target, mount["uuid"], mount["fstype"])
        else:
            ui.msgbox(f"Hinweis: {target} steht nicht in /etc/fstab und wird nach einem Neustart "
                      "eventuell nicht eingehängt. Die Sicherung bricht dann mit einer Meldung ab "
                      "(sie schreibt nie auf die SD-Karte).")
    return True


# ---------------------------------------------------------------------------
# Cloud-Verbindungen (rclone)
# ---------------------------------------------------------------------------
def _remote_items(app) -> list:
    return [(name, bk.provider_name(kind)) for name, kind in bk.remotes(app.bpaths)]


def _ask_remote_name(app, suggestion: str) -> str | None:
    existing = dict(bk.remotes(app.bpaths))
    name = suggestion if suggestion not in existing else ""
    return app.ui.ask_valid(
        "Name für diese Verbindung (Kleinbuchstaben, z. B. gdrive):",
        lambda n: None if NAME_RE.match(n or "") and n not in existing
        else "Ungültiger oder bereits vergebener Name.",
        name, title="Neue Verbindung")


def _save_remote(app, name: str, options: dict) -> str | None:
    try:
        bk.add_remote(app.bpaths, app.system, name, options)
    except (OSError, ValueError) as exc:
        app.ui.msgbox(f"Die Verbindung konnte nicht gespeichert werden:\n{exc}")
        return None
    return name


def add_token_remote(app, rclone_type: str) -> str | None:
    """Google Drive, Dropbox, pCloud: Anmeldung am PC, Token hier einfügen."""
    ui = app.ui
    label = bk.provider_name(rclone_type)
    ui.msgbox(AUTHORIZE_HELP.format(name=label, type=rclone_type), title=label)
    name = _ask_remote_name(app, rclone_type if rclone_type != "drive" else "gdrive")
    if name is None:
        return None
    while True:
        text = ui.paste(f"Ausgabe von  rclone authorize \"{rclone_type}\"  einfügen "
                        "(der Block zwischen ---> und <---End paste):", title=label)
        if text is None:
            return None
        try:
            token, hostname = bk.parse_token(text)
            break
        except ValueError as exc:
            ui.msgbox(f"{exc}\n\nBitte den kompletten Block zwischen ---> und <--- einfügen.")
    if rclone_type == "pcloud" and not hostname:
        region = ui.radiolist("In welcher Region liegt dein pCloud-Konto?\n"
                              "(Bei der Registrierung gewählt; steht in den pCloud-Einstellungen.)",
                              [("eu", "Europa (Luxemburg)", True), ("us", "USA", False)],
                              title="pCloud")
        if region is None:
            return None
        hostname = bk.PCLOUD_HOSTS[region]
    return _save_remote(app, name, bk.token_remote_options(rclone_type, token, hostname))


def _ask_secret(app, text: str, title: str) -> str | None:
    """Passwort abfragen und für die rclone.conf verschleiern."""
    password = app.ui.passwordbox(text, title=title)
    if not password:
        return None
    try:
        return bk.obscure(app.system, password)
    except (RuntimeError, CommandError) as exc:
        app.ui.msgbox(f"Passwort konnte nicht gespeichert werden:\n{exc}", title="Fehler")
        return None


def add_webdav_remote(app) -> str | None:
    ui = app.ui
    title = "Nextcloud / WebDAV"
    vendor = ui.radiolist("Welcher Server?",
                          [("nextcloud", "Nextcloud", True), ("owncloud", "ownCloud", False),
                           ("other", "anderer WebDAV-Server", False)], title=title)
    if vendor is None:
        return None
    hint = ("Nextcloud: https://cloud.example.de/remote.php/dav/files/<benutzer>/\n"
            "(steht in Nextcloud unter Dateien -> Einstellungen -> WebDAV)"
            if vendor == "nextcloud" else "z. B. https://server.example.de/webdav/")
    url = ui.ask_valid(f"WebDAV-Adresse:\n{hint}",
                       lambda u: None if u.startswith(("https://", "http://")) and " " not in u
                       else "Bitte eine Adresse mit https:// angeben.", "", title=title)
    if url is None:
        return None
    user = ui.ask_valid("Benutzername:", lambda u: None if u.strip() else "Bitte angeben.",
                        "", title=title)
    if user is None:
        return None
    secret = _ask_secret(app, "Passwort (bei Nextcloud am besten ein App-Passwort:\n"
                         "Einstellungen -> Sicherheit -> Neues App-Passwort):", title)
    if secret is None:
        return None
    name = _ask_remote_name(app, vendor if vendor != "other" else "webdav")
    if name is None:
        return None
    return _save_remote(app, name, {"type": "webdav", "url": url.strip(), "vendor": vendor,
                                    "user": user.strip(), "pass": secret})


def add_sftp_remote(app) -> str | None:
    ui = app.ui
    title = "SFTP-Server"
    host = ui.ask_valid("Adresse des Servers (z. B. u12345.your-storagebox.de oder 192.168.1.20):",
                        lambda h: None if h.strip() and " " not in h.strip()
                        else "Bitte eine Adresse angeben.", "", title=title)
    if host is None:
        return None
    port = ui.ask_valid("Port (Standard 22, Hetzner Storage Box: 23):",
                        lambda p: None if p.isdigit() and 0 < int(p) < 65536
                        else "Bitte eine Zahl zwischen 1 und 65535.", "22", title=title)
    if port is None:
        return None
    user = ui.ask_valid("Benutzername:", lambda u: None if u.strip() else "Bitte angeben.",
                        "", title=title)
    if user is None:
        return None
    secret = _ask_secret(app, "Passwort:", title)
    if secret is None:
        return None
    name = _ask_remote_name(app, "sftp")
    if name is None:
        return None
    return _save_remote(app, name, {"type": "sftp", "host": host.strip(), "port": port,
                                    "user": user.strip(), "pass": secret})


def add_pasted_remote(app) -> str | None:
    """Beliebiger Dienst: am PC mit `rclone config` eingerichtet, Abschnitt einfügen."""
    ui = app.ui
    ui.msgbox(PC_HELP, title="Verbindung vom PC")
    while True:
        text = ui.paste("Ausgabe von  rclone config show <name>  einfügen "
                        "(beginnt mit [name]):", title="Verbindung vom PC")
        if text is None:
            return None
        try:
            name, options = bk.parse_remote_block(text)
        except ValueError as exc:
            ui.msgbox(str(exc))
            continue
        break
    if name in dict(bk.remotes(app.bpaths)) or not NAME_RE.match(name):
        name = _ask_remote_name(app, "")
        if name is None:
            return None
    return _save_remote(app, name, options)


def add_wizard_remote(app) -> str | None:
    """Beliebiger Dienst: Assistent von rclone direkt im Terminal."""
    app.ui.msgbox(WIZARD_HELP, title="rclone-Assistent")
    before = dict(bk.remotes(app.bpaths))
    try:
        app.system.run_interactive(["rclone", "config", "--config", app.bpaths.rclone_conf])
    except CommandError as exc:
        app.ui.msgbox(str(exc), title="Fehler")
        return None
    if not app.system.dry_run and os.path.exists(app.bpaths.rclone_conf):
        os.chmod(app.bpaths.rclone_conf, 0o600)
    new = [name for name, _kind in bk.remotes(app.bpaths) if name not in before]
    if not new:
        app.ui.msgbox("Es wurde keine neue Verbindung angelegt.")
        return None
    if len(new) == 1:
        return new[0]
    return app.ui.menu("Welche der neuen Verbindungen verwenden?",
                       [(n, bk.provider_name(dict(bk.remotes(app.bpaths))[n])) for n in new],
                       title="rclone-Assistent", help=HELP.CLOUD_SELECT)


def add_other_remote(app, hint: str = "") -> str | None:
    ui = app.ui
    head = (f"{hint}\n\n" if hint else "") + "Wie möchtest du die Verbindung einrichten?"
    how = ui.menu(head, [("PC", "Am PC einrichten und hier einfügen (empfohlen)"),
                         ("Assistent", "Assistent von rclone hier im Terminal")],
                  title="Neue Verbindung", help=HELP.CLOUD_SELECT)
    if how is None:
        return None
    return add_pasted_remote(app) if how == "PC" else add_wizard_remote(app)


def add_remote(app) -> str | None:
    """Neue Cloud-Verbindung einrichten. Liefert ihren Namen oder None."""
    provider = app.ui.menu("Welchen Dienst möchtest du verwenden?\n"
                           "Die Daten werden schon auf dem Pi verschlüsselt - der Dienst "
                           "sieht nur unlesbare Dateien.", PROVIDER_MENU,
                           title="Neue Verbindung", help=HELP.CLOUD_SELECT)
    if provider is None:
        return None
    if provider in bk.TOKEN_PROVIDERS:
        return add_token_remote(app, provider)
    if provider == "webdav":
        return add_webdav_remote(app)
    if provider == "sftp":
        return add_sftp_remote(app)
    if provider == "onedrive":
        return add_other_remote(app, "OneDrive braucht bei der Einrichtung eine Auswahl des "
                                     "Laufwerks, die rclone selbst abfragt.")
    return add_other_remote(app)


def setup_cloud(app, job: BackupJob) -> bool:
    ui = app.ui
    items = _remote_items(app)
    choice = NEW
    if items:
        choice = ui.menu("Welche Cloud-Verbindung verwenden?\n"
                         "Eine Verbindung kann von mehreren Sicherungen genutzt werden.",
                         items + [(NEW, "Neue Verbindung einrichten")], title="Cloud",
                         help=HELP.CLOUD_SELECT)
        if choice is None:
            return False
    remote = add_remote(app) if choice == NEW else choice
    if remote is None:
        return False
    job.remote = remote
    label = bk.provider_name(dict(bk.remotes(app.bpaths)).get(remote, ""))
    if not app.system.dry_run:
        ui.infobox(f"Teste die Verbindung zu {label} …")
        ok, err = bk.check_remote(app.bpaths, app.system, remote)
        if not ok:
            ui.msgbox(f"Die Verbindung zu {label} funktioniert nicht:\n\n{err}\n\n"
                      "Zugangsdaten prüfen; ggf. unter 'Verbindungen' entfernen und neu "
                      "einrichten.", title=label)
            return False
    location = ui.ask_valid(
        f"Ordner bei {label} für diese Sicherung:\n"
        "(Der Inhalt ist verschlüsselt; dort siehst du nur unlesbare Dateien.)",
        lambda p: None if p.strip().strip("/") and p.isprintable()
        else "Bitte einen Ordnernamen angeben.",
        f"Backups/{app.system.hostname()}-filebox", title=label)
    if location is None:
        return False
    job.location = location.strip().strip("/")
    return True


def remotes_menu(app) -> None:
    ui = app.ui
    while True:
        items = []
        for name, label in _remote_items(app):
            used = [j.name for j in app.cfg.backup_jobs if bk.is_cloud(j) and j.remote == name]
            items.append((name, f"{label:<18} " + (f"genutzt von: {', '.join(used)}"
                                                   if used else "nicht genutzt")))
        items.append((NEW, "Neue Verbindung einrichten"))
        choice = ui.menu("Cloud-Verbindungen (gespeichert in "
                         f"{app.bpaths.rclone_conf}).\nVerbindung wählen = testen oder entfernen.",
                         items, title="Verbindungen", help=HELP.CLOUD_SELECT)
        if choice is None:
            return
        if choice == NEW:
            if not ensure_tools(app, "cloud"):
                continue
            remote = add_remote(app)
            if remote:
                ui.msgbox(f"Verbindung '{remote}' gespeichert. Du kannst sie jetzt bei "
                          "einer neuen Sicherung auswählen.")
            continue
        used = [j.name for j in app.cfg.backup_jobs if bk.is_cloud(j) and j.remote == choice]
        action = ui.menu(f"Verbindung '{choice}'", [("Testen", "Verbindung prüfen"),
                                                     ("Entfernen", "Zugangsdaten löschen")],
                         title="Verbindungen", help=HELP.CLOUD_SELECT)
        if action == "Testen":
            ui.infobox("Teste die Verbindung …")
            ok, err = bk.check_remote(app.bpaths, app.system, choice)
            ui.msgbox("Die Verbindung funktioniert." if ok
                      else f"Die Verbindung funktioniert nicht:\n\n{err}")
        elif action == "Entfernen":
            if used:
                ui.msgbox(f"'{choice}' wird noch von diesen Sicherungen genutzt: "
                          f"{', '.join(used)}.\nZuerst die Sicherungen löschen.")
            elif ui.yesno(f"Zugangsdaten für '{choice}' entfernen?\n\n"
                          "Die gesicherten Daten beim Dienst bleiben erhalten.", default_no=True):
                bk.remove_remote(app.bpaths, app.system, choice)


def choose_shares(app, job: BackupJob) -> bool:
    ui = app.ui
    if app.cfg.shares:
        mode = ui.radiolist("Welche Shares sollen gesichert werden?",
                            [("alle", "Alle Shares (auch später angelegte)", not job.shares),
                             ("auswahl", "Nur ausgewählte Shares", bool(job.shares))],
                            title="Umfang")
        if mode is None:
            return False
        if mode == "alle":
            job.shares = []
        else:
            while True:
                chosen = ui.checklist("Shares auswählen (Leertaste = an/aus):",
                                      [(s.name, s.path, s.name in job.shares)
                                       for s in app.cfg.shares], title="Umfang")
                if chosen is None:
                    return False
                if chosen:
                    job.shares = chosen
                    break
                ui.msgbox("Bitte mindestens einen Share auswählen.")
    else:
        job.shares = []
        ui.msgbox("Es gibt noch keine Shares. Die Sicherung umfasst automatisch alle Shares, "
                  "sobald du welche anlegst.")
    job.include_config = ui.yesno(
        "Zusätzlich die Konfiguration sichern?\n\n"
        "filebox, Samba und die Samba-Benutzerdatenbank. Damit lässt sich ein "
        "ausgefallener Pi komplett wiederherstellen. (Empfohlen)", title="Umfang")
    return True


def ask_time(app, current: str) -> str | None:
    return app.ui.ask_valid("Tägliche Startzeit (HH:MM, z. B. 03:00):\n"
                            "Ist der Pi zu dieser Zeit aus, wird die Sicherung nachgeholt.",
                            lambda t: None if bk.TIME_RE.match(t) else "Format: HH:MM, z. B. 03:00",
                            current, title="Zeitplan")


def init_repo(app, job: BackupJob) -> bool:
    ui = app.ui
    for _attempt in range(3):
        try:
            bk.ensure_key(job, app.bpaths, app.system)
            ui.infobox("Richte die verschlüsselte Sicherung ein … bitte warten")
            state, message = bk.init_repository(job, app.bpaths, app.system)
        except (CommandError, OSError) as exc:
            ui.msgbox(f"Einrichten fehlgeschlagen:\n\n{exc}", title="Fehler")
            return False
        if state == "created":
            return True
        if state == "exists":
            ui.msgbox("An diesem Ort gibt es bereits eine Sicherung mit passendem Schlüssel.\n"
                      "Sie wird weiterverwendet.")
            return True
        if state == "error":
            ui.msgbox(f"Einrichten fehlgeschlagen:\n\n{message}", title="Fehler")
            return False
        # wrong_key: Repository existiert mit anderem Schlüssel
        key = ui.passwordbox("An diesem Ort liegt bereits eine Sicherung mit einem anderen "
                             "Schlüssel.\n\nSchlüssel der vorhandenen Sicherung eingeben "
                             "(Abbrechen = anderen Ort wählen):")
        if not key:
            return False
        bk.set_key(job, app.bpaths, app.system, key)
    ui.msgbox("Der Schlüssel passt nicht. Abgebrochen.")
    return False


def show_key(app, job: BackupJob, first: bool = False) -> None:
    key = bk.read_key(job, app.bpaths) or "(im Probelauf nicht erzeugt)"
    head = "Neue Sicherung eingerichtet.\n\n" if first else ""
    app.ui.msgbox(
        f"{head}WICHTIG - Schlüssel der Sicherung '{job.name}':\n\n    {key}\n\n"
        "Ohne diesen Schlüssel lassen sich die Daten NICHT wiederherstellen - auch nicht, "
        "wenn die SD-Karte des Pi defekt ist.\n"
        "Bewahre ihn getrennt vom Pi auf (Passwort-Manager oder ausgedruckt).\n\n"
        f"Auf dem Pi gespeichert in: {app.bpaths.key_file(job.name)}",
        title="Schlüssel")


def run_now(app, job: BackupJob) -> None:
    if app.run_cmd(app.system.start_unit_nowait, bk.service_name(job.name)):
        app.ui.msgbox("Die Sicherung läuft im Hintergrund.\n\n"
                      "Fortschritt: 'Log', Ergebnis: 'Status'.", title=job.name)


# ---------------------------------------------------------------------------
# Bearbeiten
# ---------------------------------------------------------------------------
def status_text(app, job: BackupJob) -> str:
    st = bk.load_status(app.bpaths, job.name) or {}
    next_run = (app.system.unit_property(bk.timer_name(job.name), "NextElapseUSecRealtime")
                if job.enabled else "")
    label = bk.job_label(job, app.bpaths)
    where = job.location if not bk.is_cloud(job) else f"{label} ({job.remote}): {job.location}"
    lines = [
        f"Sicherung:     {job.name} ({label}, verschlüsselt)",
        f"Ziel:          {where}",
        f"Shares:        {_shares_label(app, job)}",
        f"Konfiguration: {'wird mitgesichert' if job.include_config else 'nein'}",
        f"Zeitplan:      {_schedule(job)}",
        f"Nächster Lauf: {next_run or '-'}",
        f"Aufbewahrung:  {job.keep_daily} Tage, {job.keep_weekly} Wochen, "
        f"{job.keep_monthly} Monate",
    ]
    if bk.is_cloud(job):
        lines.append(f"Upload-Limit:  {f'{job.upload_limit} KB/s' if job.upload_limit else 'keins'}")
    lines.append("")
    if st:
        lines.append(f"Letzter Lauf:  {_fmt_time(st.get('started'))} - "
                     f"{'OK' if st.get('ok') else 'FEHLER'}")
        lines += ["", st.get("message", "")]
    else:
        lines.append("Letzter Lauf:  noch nie")
    return "\n".join(lines)


def _retention(app, job: BackupJob) -> bool:
    def check(text):
        parts = text.split()
        if len(parts) != 3 or not all(p.isdigit() and int(p) <= 999 for p in parts):
            return "Bitte drei Zahlen angeben: Tage Wochen Monate (z. B. 7 4 12)."
        if not any(int(p) for p in parts):
            return "Mindestens ein Wert muss größer als 0 sein."
        return None
    text = app.ui.ask_valid(
        "Wie viele Stände sollen aufbewahrt werden?\n"
        "Format: Tage Wochen Monate  (z. B. 7 4 12 = je ein Stand der letzten 7 Tage,\n"
        "4 Wochen und 12 Monate). Ältere Stände werden sonntags entfernt.",
        check, f"{job.keep_daily} {job.keep_weekly} {job.keep_monthly}", title="Aufbewahrung")
    if text is None:
        return False
    job.keep_daily, job.keep_weekly, job.keep_monthly = (int(p) for p in text.split())
    return True


def _upload_limit(app, job: BackupJob) -> bool:
    text = app.ui.ask_valid(
        "Upload-Limit in KB/s (0 = unbegrenzt).\n"
        "Beispiel: 1000 ≈ 8 Mbit/s - lässt bei 10 Mbit/s Upload noch Luft fürs Internet.",
        lambda t: None if t.isdigit() else "Bitte eine Zahl angeben (0 = unbegrenzt).",
        str(job.upload_limit), title="Upload-Limit")
    if text is None:
        return False
    job.upload_limit = int(text)
    return True


def edit(app, name: str) -> None:
    ui = app.ui
    last = None
    while True:
        job = app.cfg.find_job(name)
        if job is None:
            return
        items = [
            ("Jetzt sichern", "Sicherung sofort im Hintergrund starten"),
            ("Status", _last(app, job)),
            ("Wiederherstellen", "Dateien aus einem früheren Stand zurückholen"),
            ("Shares", _shares_label(app, job)),
            ("Zeitplan", _schedule(job)),
            ("Aufbewahrung", f"{job.keep_daily} Tage, {job.keep_weekly} Wochen, "
                             f"{job.keep_monthly} Monate"),
        ]
        if bk.is_cloud(job):
            items.append(("Upload-Limit", f"{job.upload_limit} KB/s" if job.upload_limit
                          else "unbegrenzt"))
        items += [
            ("Pausieren" if job.enabled else "Fortsetzen",
             "Automatische Sicherung anhalten" if job.enabled else "Automatik wieder einschalten"),
            ("Schlüssel", "Schlüssel anzeigen"),
            ("Log", "Ausgabe der letzten Läufe"),
            ("Löschen", "Sicherung entfernen (gesicherte Daten bleiben erhalten)"),
        ]
        choice = ui.menu(f"Sicherung '{job.name}' - {bk.job_label(job, app.bpaths)}\n"
                         "Starten, prüfen, wiederherstellen und einstellen.", items,
                         default=last, title="Datensicherung", help=HELP.JOB_EDIT)
        if choice is None:
            return
        last = choice

        if choice == "Jetzt sichern":
            run_now(app, job)
        elif choice == "Status":
            ui.textbox(status_text(app, job), title=f"Status {job.name}")
        elif choice == "Wiederherstellen":
            restore_menu(app, job)
        elif choice == "Shares":
            if choose_shares(app, job):
                app.save_backup_config()
        elif choice == "Zeitplan":
            time = ask_time(app, job.time)
            if time is not None and time != job.time:
                job.time = time
                app.save_backup_config()
        elif choice == "Aufbewahrung":
            if _retention(app, job):
                app.save_backup_config()
        elif choice == "Upload-Limit":
            if _upload_limit(app, job):
                app.save_backup_config()
        elif choice in ("Pausieren", "Fortsetzen"):
            job.enabled = choice == "Fortsetzen"
            app.save_backup_config()
        elif choice == "Schlüssel":
            show_key(app, job)
        elif choice == "Log":
            ui.textbox(app.system.journal(bk.service_name(job.name)), title=f"Log {job.name}")
        elif choice == "Löschen":
            where = (job.location if not bk.is_cloud(job)
                     else f"{bk.job_label(job, app.bpaths)}: {job.location}")
            if not ui.yesno(f"Sicherung '{job.name}' entfernen?\n\n"
                            "Die automatische Sicherung wird beendet. Die bereits gesicherten "
                            f"Daten ({where}) und der Schlüssel "
                            f"({app.bpaths.key_file(job.name)}) bleiben erhalten.",
                            default_no=True):
                continue
            app.cfg.backup_jobs = [j for j in app.cfg.backup_jobs if j.name != job.name]
            app.save_backup_config()
            return


# ---------------------------------------------------------------------------
# Wiederherstellen
# ---------------------------------------------------------------------------
def restore_menu(app, job: BackupJob) -> None:
    ui = app.ui
    ui.infobox("Lade die Sicherungsstände …")
    try:
        snaps = bk.list_snapshots(job, app.bpaths, app.system)
    except (RuntimeError, CommandError) as exc:
        ui.msgbox(f"Sicherungsstände konnten nicht gelesen werden:\n\n{exc}", title="Fehler")
        return
    if not snaps:
        ui.msgbox("Es gibt noch keine Sicherungsstände.")
        return
    by_id = {s["short_id"]: s for s in snaps}
    sid = ui.menu("Schritt 1/3: Welchen Stand wiederherstellen? (neueste zuerst)\n"
                  "Das Ergebnis landet in einem neuen Ordner - nichts wird überschrieben.",
                  [(s["short_id"], bk.snapshot_label(s)) for s in snaps[:60]],
                  title="Wiederherstellen", help=HELP.RESTORE)
    if sid is None:
        return
    snap = by_id[sid]
    shares = [s for s in app.cfg.shares if s.path in snap.get("paths", [])]
    if not shares:
        ui.msgbox("Dieser Stand enthält keinen der aktuellen Shares.")
        return
    share_name = ui.menu("Schritt 2/3: Aus welchem Share?", [(s.name, s.path) for s in shares],
                         title="Wiederherstellen", help=HELP.RESTORE)
    if share_name is None:
        return
    share = app.cfg.find_share(share_name)
    sub = ui.ask_valid(
        f"Schritt 3/3: Was soll aus [{share.name}] wiederhergestellt werden?\n"
        "Unterordner oder Datei relativ zum Share, z. B.  Fotos/2024\n"
        "Leer lassen = ganzer Share.",
        lambda p: "Ungültiger Pfad." if ".." in p.split("/") or not p.isprintable() else None,
        "", title="Wiederherstellen")
    if sub is None:
        return
    include = share.path.rstrip("/") + ("/" + sub.strip("/") if sub.strip("/") else "")
    stamp = bk.snapshot_label(snap).replace(".", "-").replace(" ", "_").replace(":", "")
    final_dir = os.path.join(share.path, f"Wiederhergestellt_{stamp}")
    n = 2
    while os.path.exists(final_dir):
        final_dir = os.path.join(share.path, f"Wiederhergestellt_{stamp}_{n}")
        n += 1
    if not ui.yesno(f"Stand {bk.snapshot_label(snap)}\n\n{include}\n\nwird wiederhergestellt nach\n"
                    f"{final_dir}\n\nVorhandene Dateien werden nicht verändert."):
        return
    ui.infobox("Wiederherstellung läuft … bitte warten")
    try:
        ok, result = bk.restore(job, app.bpaths, app.system, snap["id"], include,
                                share.path, final_dir)
    except CommandError as exc:
        ok, result = False, str(exc)
    if not ok:
        ui.msgbox(f"Wiederherstellung fehlgeschlagen:\n\n{result}", title="Fehler")
        return
    app.run_cmd(app.system.prepare_dir, final_dir, share.guest, True)
    ui.msgbox(f"Wiederhergestellt nach:\n{result}\n\n"
              f"Unter Windows im Share [{share.name}] im Ordner "
              f"'{os.path.basename(final_dir)}'.", title="Wiederherstellen")
