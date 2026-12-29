# SPDX-License-Identifier: GPL-3.0-or-later
"""Menü 7 Backup -> Datensicherung (restic auf USB-Platte bzw. über rclone in die Cloud)."""
from __future__ import annotations

from ..i18n import _

import os
import posixpath
from datetime import datetime

from .. import backup as bk
from .. import help as HELP
from ..model import READ, BackupJob, Share
from ..system import CommandError
from ..validate import NAME_RE, share_name

NEW = "+"
TOOLS = _("Programme")
PLAIN_FSTYPES = ("ext4", "ext3", "ext2", "btrfs", "xfs")   # offen: braucht Hardlinks
FSTAB_TYPES = ("ext4", "ext3", "ext2", "btrfs", "xfs", "exfat", "vfat", "ntfs3")

REMOTES = _("Verbindungen")
OTHER = "andere"

# Auswahl beim Einrichten einer neuen Cloud-Verbindung
PROVIDER_MENU = [
    ("drive", "Google Drive"),
    ("onedrive", "Microsoft OneDrive"),
    ("dropbox", "Dropbox"),
    ("pcloud", "pCloud"),
    ("webdav", "Nextcloud / ownCloud / WebDAV"),
    ("sftp", _("SFTP-Server (NAS, Hetzner Storage Box, eigener Server)")),
    (OTHER, _("Alle weiteren Dienste (S3, Backblaze B2, MEGA, Box, ...)")),
]

AUTHORIZE_HELP = _("""\
{name}-Verbindung einrichten (einmalig)

Der Server hat keinen Browser, deshalb erfolgt die Anmeldung an deinem PC:

 1. rclone für Windows laden: https://rclone.org/downloads/
    (ZIP entpacken, kein Installieren nötig)
 2. Im entpackten Ordner PowerShell öffnen und ausführen:
       .\\rclone.exe authorize "{type}"
 3. Im Browser bei {name} anmelden und den Zugriff erlauben.
 4. In PowerShell erscheint ein Block zwischen ---> und <---End paste.
    Diesen Block kopieren.

Danach fügst du ihn hier im Terminal ein (im SSH-Fenster meist mit
Rechtsklick oder Strg+Umschalt+V).""")

PC_HELP = _("""\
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

Danach fügst du sie hier im Terminal ein.""")

WIZARD_HELP = _("""\
Der Einrichtungs-Assistent von rclone startet jetzt im Terminal.

  n            neue Verbindung anlegen
  name>        Name, z. B. onedrive (Kleinbuchstaben)
  Storage>     Nummer oder Name des Dienstes, z. B. onedrive, s3, b2
  Fragen       meist genügt Enter für den Vorschlag
  Use web browser to automatically authenticate?   ->  n
               rclone zeigt dann einen Befehl "rclone authorize ...",
               den du am PC ausführst; das Ergebnis hier einfügen.
  q            Assistent beenden, zurück zu hortl

Die Verbindung wird in der rclone.conf von hortl gespeichert.""")


def _fmt_time(iso: str | None) -> str:
    try:
        return datetime.fromisoformat(iso).strftime("%d.%m.%Y %H:%M")
    except (TypeError, ValueError):
        return iso or "?"


def _last(app, job: BackupJob) -> str:
    st = bk.load_status(app.bpaths, job.name)
    if not st:
        return _("noch nie gelaufen")
    return ("OK " if st.get("ok") else _("FEHLER ")) + _fmt_time(st.get("finished") or st.get("started"))


def _verify_label(app, job: BackupJob) -> str:
    vf = bk.load_verify(app.bpaths, job.name)
    if not vf:
        return _("Probe-Wiederherstellung (noch nie getestet)")
    return (_("Probe-Wiederherstellung, zuletzt ") + ("OK " if vf.get("ok") else _("FEHLER "))
            + _fmt_time(vf.get("time")))


def _schedule(job: BackupJob) -> str:
    return bk.schedule_label(job) if job.enabled else _("pausiert")


def _shares_label(app, job: BackupJob) -> str:
    if job.shares:
        return ", ".join(job.shares)
    names = ", ".join(s.name for s in app.cfg.shares) or _("noch keine")
    return _("alle ({names})").format(names=names)


# ---------------------------------------------------------------------------
def menu(app) -> None:
    last = None
    while True:
        items = [(j.name, f"{bk.job_label(j, app.bpaths):<14} {_schedule(j):<15} {_last(app, j)}")
                 for j in app.cfg.backup_jobs]
        items += [(NEW, _("Neue Sicherung einrichten")),
                  (REMOTES, _("Cloud-Verbindungen anzeigen / entfernen")),
                  (TOOLS, _("restic / rclone prüfen und installieren"))]
        choice = app.ui.menu(_("Automatische Sicherung der Shares.\n"
                             "Sicherung wählen = bedienen, '+' = neue einrichten."),
                             items, default=last, title=_("Datensicherung"), help=HELP.DATABACKUP)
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
def ensure_tools(app, kind: str, plain: bool = False) -> bool:
    needed = ["rsync"] if plain else ["restic"] + (["rclone"] if kind != "usb" else [])
    missing = [t for t in needed if not app.system.which(t)]
    if not missing:
        return True
    if not app.ui.yesno(_("Für diese Sicherung werden benötigt: ") + ", ".join(missing)
                        + _("\n\nJetzt installieren (apt)?")):
        return False
    app.ui.infobox(_("Installiere ") + ", ".join(missing) + _(" … bitte warten"))
    return app.run_cmd(app.system.apt_install, *missing)


def _version(app, tool: str) -> str:
    if not app.system.which(tool):
        return _("nicht installiert")
    proc = app.system.run([tool, "version"], mutating=False)
    first = (proc.stdout or "").strip().splitlines()
    return first[0] if first else "installiert"


def tools_menu(app) -> None:
    text = (_("restic: {version}\n"
              "rclone: {version2}\n"
              "\n"
              "restic sichert und verschlüsselt, rclone stellt die Verbindung zum Cloud-Dienst her (Google Drive, OneDrive, Dropbox, pCloud, Nextcloud, ...).").format(version=_version(app, 'restic'), version2=_version(app, 'rclone')))
    missing = [t for t in ("restic", "rclone") if not app.system.which(t)]
    if not missing:
        app.ui.msgbox(text, title=_("Programme"))
        return
    if app.ui.yesno(text + _("\n\nFehlende Programme jetzt installieren?"), title=_("Programme")):
        app.ui.infobox(_("Installiere ") + ", ".join(missing) + _(" … bitte warten"))
        app.run_cmd(app.system.apt_install, *missing)


# ---------------------------------------------------------------------------
# Einrichten
# ---------------------------------------------------------------------------
def _validate_job_name(app, name: str) -> str | None:
    if not NAME_RE.match(name or ""):
        return _("Erlaubt: Kleinbuchstaben, Ziffern, '_' und '-', beginnend mit einem Buchstaben.")
    if app.cfg.find_job(name):
        return _("Eine Sicherung '{name}' existiert bereits.").format(name=name)
    return None


def create(app) -> None:
    ui = app.ui
    kind = ui.radiolist(_("Wohin soll gesichert werden?"),
                        [("usb", _("USB-Platte am Server"), True),
                         ("cloud", _("Cloud-Speicher (Google Drive, OneDrive, Dropbox, "
                                   "pCloud, Nextcloud, ...)"), False)],
                        title=_("Neue Sicherung"))
    if kind is None or (kind != "usb" and not ensure_tools(app, kind)):
        return
    name = ui.ask_valid(_("Name der Sicherung (z. B. usb oder cloud):"),
                        lambda n: _validate_job_name(app, n),
                        "" if app.cfg.find_job(kind) else kind, title=_("Neue Sicherung"))
    if name is None:
        return
    job = BackupJob(name=name, kind=kind, location="",
                    time="03:00" if kind == "usb" else "04:00")
    if not (setup_usb(app, job) if kind == "usb" else setup_cloud(app, job)):
        return
    if not choose_shares(app, job):
        return
    if not ask_schedule(app, job):
        return
    if bk.is_cloud(job) and not _upload_limit(app, job):
        return
    if job.plain:
        if not app.run_cmd(app.system.make_dir, job.location):
            return
    elif not init_repo(app, job):
        return
    app.cfg.backup_jobs.append(job)
    if not app.save_backup_config():
        app.reload()
        return
    if not job.plain:
        show_key(app, job, first=True)
    if ui.yesno(_("Sicherung '{name}' ist eingerichtet ({schedule}).\n"
                  "\n"
                  "Erste Sicherung jetzt starten? Sie läuft im Hintergrund; die erste kann je nach Datenmenge Stunden dauern.").format(name=job.name, schedule=bk.schedule_label(job))):
        run_now(app, job)


def setup_usb(app, job: BackupJob) -> bool:
    ui = app.ui
    mounts = app.system.mounts()
    if not mounts:
        ui.msgbox(_("Es ist keine USB-Platte eingehängt.\n\n"
                  "Platte anschließen und einhängen, z. B.:\n"
                  "   sudo mkdir -p /mnt/backup\n"
                  "   sudo mount /dev/sda1 /mnt/backup\n\n"
                  "Danach die Sicherung erneut einrichten."), title=_("USB-Platte"))
        return False
    items = [(m["target"], _("{m}  {m2}  frei {human_bytes}").format(m=m['source'], m2=m['fstype'], human_bytes=bk.human_bytes(app.system.free_space(m['target']))))
             for m in mounts]
    target = ui.menu(_("Auf welche Platte soll gesichert werden?\n"
                     "(Die Sicherung landet in einem eigenen Ordner.)"), items,
                     title=_("USB-Platte"), help=HELP.USB_SELECT)
    if target is None:
        return False
    mount = next(m for m in mounts if m["target"] == target)
    if mount["fstype"] in PLAIN_FSTYPES:
        mode = ui.radiolist(_("Wie sollen die Daten auf der Platte liegen?\n"
                              "\n"
                              "Verschlüsselt: Ohne den Schlüssel kann niemand etwas lesen.\n"
                              "Offen: normale Ordner, ohne Schlüssel und ohne hortl lesbar - auch für jeden, der die Platte in die Hand bekommt."),
                            [("verschluesselt", _("Verschlüsselt (restic)"), True),
                             ("offen", _("Offen lesbare Ordner (rsync)"), False)], title=_("USB-Platte"))
        if mode is None:
            return False
        job.plain = mode == "offen"
    if not ensure_tools(app, "usb", job.plain):
        return False
    job.location = posixpath.join(target, "hortl-sicherung" if job.plain else "hortl-backup")
    job.disk_uuid = mount["uuid"]
    if not app.system.in_fstab(target, mount["uuid"]):
        if mount["uuid"] and mount["fstype"] in FSTAB_TYPES:
            if ui.yesno(_("{target} wird nach einem Neustart nicht automatisch eingehängt.\n"
                          "\n"
                          "Eintrag in /etc/fstab anlegen? Mit der Option 'nofail' startet der Server auch dann normal, wenn die Platte einmal fehlt.\n"
                          "(Sicherung der alten Datei: /etc/fstab.hortl.bak)").format(target=target)):
                app.run_cmd(app.system.add_fstab, target, mount["uuid"], mount["fstype"])
        else:
            ui.msgbox(_("Hinweis: {target} steht nicht in /etc/fstab und wird nach einem Neustart eventuell nicht eingehängt. Die Sicherung bricht dann mit einer Meldung ab (sie schreibt nie auf die Systemplatte).").format(target=target))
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
        _("Name für diese Verbindung (Kleinbuchstaben, z. B. gdrive):"),
        lambda n: None if NAME_RE.match(n or "") and n not in existing
        else _("Ungültiger oder bereits vergebener Name."),
        name, title=_("Neue Verbindung"))


def _save_remote(app, name: str, options: dict) -> str | None:
    try:
        bk.add_remote(app.bpaths, app.system, name, options)
    except (OSError, ValueError) as exc:
        app.ui.msgbox(_("Die Verbindung konnte nicht gespeichert werden:\n"
                        "{exc}").format(exc=exc))
        return None
    return name


def _tunnel_ready(app, label: str) -> bool:
    user = os.environ.get("SUDO_USER") or _("<benutzer>")
    return app.ui.yesno(_("Der Link funktioniert nur, wenn hortl vom PC aus mit einem Tunnel gestartet wurde:\n"
                          "\n"
                          "ssh -t -L 53682:localhost:53682 {user}@{server} \"sudo hortl\"\n"
                          "\n"
                          "Falls nicht: Abbrechen, hortl beenden und so neu starten.").format(
                              user=user, server=app.system.hostname()),
                        yes=_("Weiter"), no=_("Abbrechen"), title=label)


def add_token_remote(app, rclone_type: str) -> str | None:
    """Google Drive, Dropbox, pCloud: Anmeldung im Browser am PC."""
    ui = app.ui
    label = bk.provider_name(rclone_type)
    way = ui.radiolist(_("Wie möchtest du dich bei {label} anmelden?").format(label=label),
                       [("link", _("Link am PC öffnen, ohne etwas zu kopieren (empfohlen)"), True),
                        ("rclone", _("Mit rclone am PC, Ergebnis hier einfügen"), False)], title=label)
    if way is None:
        return None
    if way == "link":
        if not _tunnel_ready(app, label):
            return None
    else:
        ui.msgbox(AUTHORIZE_HELP.format(name=label, type=rclone_type), title=label)
    name = _ask_remote_name(app, rclone_type if rclone_type != "drive" else "gdrive")
    if name is None:
        return None
    token = hostname = None
    if way == "link":
        print("\033[2J\033[H" + _("== Anmeldung bei {label} ==\n"
                                  "\n"
                                  "Gleich erscheint eine Adresse mit \"auth?state=\" darin. Öffne sie vollständig im\n"
                                  "Browser an deinem PC, melde dich an und erlaube den Zugriff.\n"
                                  "Danach geht es hier von selbst weiter. Abbrechen mit Strg+C.\n").format(label=label), flush=True)
        try:
            token, hostname = bk.parse_token(app.system.rclone_authorize(rclone_type))
        except (ValueError, CommandError):
            ui.msgbox(_("Die Anmeldung hat nicht geklappt. Es wurde nichts geändert."), title=label)
            return None
    while token is None:
        text = ui.paste(_("Ausgabe von  rclone authorize \"{rclone_type}\"  einfügen (der Block zwischen ---> und <---End paste):").format(rclone_type=rclone_type), title=label)
        if text is None:
            return None
        try:
            token, hostname = bk.parse_token(text)
            break
        except ValueError as exc:
            ui.msgbox(_("{exc}\n"
                        "\n"
                        "Bitte den kompletten Block zwischen ---> und <--- einfügen.").format(exc=exc))
    if rclone_type == "pcloud" and not hostname:
        region = ui.radiolist(_("In welcher Region liegt dein pCloud-Konto?\n"
                              "(Bei der Registrierung gewählt; steht in den pCloud-Einstellungen.)"),
                              [("eu", _("Europa (Luxemburg)"), True), ("us", "USA", False)],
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
        app.ui.msgbox(_("Passwort konnte nicht gespeichert werden:\n"
                        "{exc}").format(exc=exc), title=_("Fehler"))
        return None


def add_webdav_remote(app) -> str | None:
    ui = app.ui
    title = "Nextcloud / WebDAV"
    vendor = ui.radiolist(_("Welcher Server?"),
                          [("nextcloud", "Nextcloud", True), ("owncloud", "ownCloud", False),
                           ("other", _("anderer WebDAV-Server"), False)], title=title)
    if vendor is None:
        return None
    hint = (_("Nextcloud: https://cloud.example.de/remote.php/dav/files/<benutzer>/\n"
            "(steht in Nextcloud unter Dateien -> Einstellungen -> WebDAV)")
            if vendor == "nextcloud" else _("z. B. https://server.example.de/webdav/"))
    url = ui.ask_valid(_("WebDAV-Adresse:") + "\n" + hint,
                       lambda u: None if u.startswith(("https://", "http://")) and " " not in u
                       else _("Bitte eine Adresse mit https:// angeben."), "", title=title)
    if url is None:
        return None
    user = ui.ask_valid(_("Benutzername:"), lambda u: None if u.strip() else _("Bitte angeben."),
                        "", title=title)
    if user is None:
        return None
    secret = _ask_secret(app, _("Passwort (bei Nextcloud am besten ein App-Passwort:\n"
                         "Einstellungen -> Sicherheit -> Neues App-Passwort):"), title)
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
    host = ui.ask_valid(_("Adresse des Servers (z. B. u12345.your-storagebox.de oder 192.168.1.20):"),
                        lambda h: None if h.strip() and " " not in h.strip()
                        else _("Bitte eine Adresse angeben."), "", title=title)
    if host is None:
        return None
    port = ui.ask_valid(_("Port (Standard 22, Hetzner Storage Box: 23):"),
                        lambda p: None if p.isdigit() and 0 < int(p) < 65536
                        else _("Bitte eine Zahl zwischen 1 und 65535."), "22", title=title)
    if port is None:
        return None
    user = ui.ask_valid(_("Benutzername:"), lambda u: None if u.strip() else _("Bitte angeben."),
                        "", title=title)
    if user is None:
        return None
    secret = _ask_secret(app, _("Passwort:"), title)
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
    ui.msgbox(PC_HELP, title=_("Verbindung vom PC"))
    while True:
        text = ui.paste(_("Ausgabe von  rclone config show <name>  einfügen "
                        "(beginnt mit [name]):"), title=_("Verbindung vom PC"))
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
    app.ui.msgbox(WIZARD_HELP, title=_("rclone-Assistent"))
    before = dict(bk.remotes(app.bpaths))
    try:
        app.system.run_interactive(["rclone", "config", "--config", app.bpaths.rclone_conf])
    except CommandError as exc:
        app.ui.msgbox(str(exc), title=_("Fehler"))
        return None
    if not app.system.dry_run and os.path.exists(app.bpaths.rclone_conf):
        os.chmod(app.bpaths.rclone_conf, 0o600)
    new = [name for name, _kind in bk.remotes(app.bpaths) if name not in before]
    if not new:
        app.ui.msgbox(_("Es wurde keine neue Verbindung angelegt."))
        return None
    if len(new) == 1:
        return new[0]
    return app.ui.menu(_("Welche der neuen Verbindungen verwenden?"),
                       [(n, bk.provider_name(dict(bk.remotes(app.bpaths))[n])) for n in new],
                       title=_("rclone-Assistent"), help=HELP.CLOUD_SELECT)


def add_other_remote(app, hint: str = "") -> str | None:
    ui = app.ui
    head = (f"{hint}\n\n" if hint else "") + _("Wie möchtest du die Verbindung einrichten?")
    how = ui.menu(head, [("PC", _("Am PC einrichten und hier einfügen (empfohlen)")),
                         (_("Assistent"), _("Assistent von rclone hier im Terminal"))],
                  title=_("Neue Verbindung"), help=HELP.CLOUD_SELECT)
    if how is None:
        return None
    return add_pasted_remote(app) if how == "PC" else add_wizard_remote(app)


def add_remote(app) -> str | None:
    """Neue Cloud-Verbindung einrichten. Liefert ihren Namen oder None."""
    provider = app.ui.menu(_("Welchen Dienst möchtest du verwenden?\n"
                           "Die Daten werden schon auf dem Server verschlüsselt - der Dienst "
                           "sieht nur unlesbare Dateien."), PROVIDER_MENU,
                           title=_("Neue Verbindung"), help=HELP.CLOUD_SELECT)
    if provider is None:
        return None
    if provider in bk.TOKEN_PROVIDERS:
        return add_token_remote(app, provider)
    if provider == "webdav":
        return add_webdav_remote(app)
    if provider == "sftp":
        return add_sftp_remote(app)
    if provider == "onedrive":
        return add_other_remote(app, _("OneDrive braucht bei der Einrichtung eine Auswahl des "
                                     "Laufwerks, die rclone selbst abfragt."))
    return add_other_remote(app)


def setup_cloud(app, job: BackupJob) -> bool:
    ui = app.ui
    items = _remote_items(app)
    choice = NEW
    if items:
        choice = ui.menu(_("Welche Cloud-Verbindung verwenden?\n"
                         "Eine Verbindung kann von mehreren Sicherungen genutzt werden."),
                         items + [(NEW, _("Neue Verbindung einrichten"))], title="Cloud",
                         help=HELP.CLOUD_SELECT)
        if choice is None:
            return False
    remote = add_remote(app) if choice == NEW else choice
    if remote is None:
        return False
    job.remote = remote
    label = bk.provider_name(dict(bk.remotes(app.bpaths)).get(remote, ""))
    if not app.system.dry_run:
        ui.infobox(_("Teste die Verbindung zu {label} …").format(label=label))
        ok, err = bk.check_remote(app.bpaths, app.system, remote)
        if not ok:
            ui.msgbox(_("Die Verbindung zu {label} funktioniert nicht:\n"
                        "\n"
                        "{err}\n"
                        "\n"
                        "Zugangsdaten prüfen; ggf. unter 'Verbindungen' entfernen und neu einrichten.").format(label=label, err=err), title=label)
            return False
    location = ui.ask_valid(
        _("Ordner bei {label} für diese Sicherung:\n"
          "(Der Inhalt ist verschlüsselt; dort siehst du nur unlesbare Dateien.)").format(label=label),
        lambda p: None if p.strip().strip("/") and p.isprintable()
        else _("Bitte einen Ordnernamen angeben."),
        f"Backups/{app.system.hostname()}-hortl", title=label)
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
            items.append((name, f"{label:<18} " + (_("genutzt von: {join}").format(join=', '.join(used))
                                                   if used else _("nicht genutzt"))))
        items.append((NEW, _("Neue Verbindung einrichten")))
        choice = ui.menu(_("Cloud-Verbindungen (gespeichert in {rclone_conf}).\n"
                           "Verbindung wählen = testen oder entfernen.").format(rclone_conf=app.bpaths.rclone_conf),
                         items, title=_("Verbindungen"), help=HELP.CLOUD_SELECT)
        if choice is None:
            return
        if choice == NEW:
            if not ensure_tools(app, "cloud"):
                continue
            remote = add_remote(app)
            if remote:
                ui.msgbox(_("Verbindung '{remote}' gespeichert. Du kannst sie jetzt bei einer neuen Sicherung auswählen.").format(remote=remote))
            continue
        used = [j.name for j in app.cfg.backup_jobs if bk.is_cloud(j) and j.remote == choice]
        action = ui.menu(_("Verbindung '{choice}'").format(choice=choice), [(_("Testen"), _("Verbindung prüfen")),
                                                     (_("Entfernen"), _("Zugangsdaten löschen"))],
                         title=_("Verbindungen"), help=HELP.CLOUD_SELECT)
        if action == _("Testen"):
            ui.infobox(_("Teste die Verbindung …"))
            ok, err = bk.check_remote(app.bpaths, app.system, choice)
            ui.msgbox(_("Die Verbindung funktioniert.") if ok
                      else _("Die Verbindung funktioniert nicht:\n"
                             "\n"
                             "{err}").format(err=err))
        elif action == _("Entfernen"):
            if used:
                ui.msgbox(_("'{choice}' wird noch von diesen Sicherungen genutzt: {join}.\n"
                            "Zuerst die Sicherungen löschen.").format(choice=choice, join=', '.join(used)))
            elif ui.yesno(_("Zugangsdaten für '{choice}' entfernen?\n"
                            "\n"
                            "Die gesicherten Daten beim Dienst bleiben erhalten.").format(choice=choice), default_no=True):
                bk.remove_remote(app.bpaths, app.system, choice)


def choose_shares(app, job: BackupJob) -> bool:
    ui = app.ui
    if app.cfg.shares:
        mode = ui.radiolist(_("Welche Shares sollen gesichert werden?"),
                            [(_("alle"), _("Alle Shares (auch später angelegte)"), not job.shares),
                             ("auswahl", _("Nur ausgewählte Shares"), bool(job.shares))],
                            title=_("Umfang"))
        if mode is None:
            return False
        if mode == _("alle"):
            job.shares = []
        else:
            while True:
                chosen = ui.checklist(_("Shares auswählen (Leertaste = an/aus):"),
                                      [(s.name, s.path, s.name in job.shares)
                                       for s in app.cfg.shares], title=_("Umfang"))
                if chosen is None:
                    return False
                if chosen:
                    job.shares = chosen
                    break
                ui.msgbox(_("Bitte mindestens einen Share auswählen."))
    else:
        job.shares = []
        ui.msgbox(_("Es gibt noch keine Shares. Die Sicherung umfasst automatisch alle Shares, "
                  "sobald du welche anlegst."))
    job.include_config = ui.yesno(
        _("Zusätzlich die Konfiguration sichern?\n\n"
        "hortl, Samba und die Samba-Benutzerdatenbank. Damit lässt sich ein "
        "ausgefallener Server komplett wiederherstellen. (Empfohlen)"), title=_("Umfang"))
    return True


def ask_schedule(app, job: BackupJob) -> bool:
    """Rhythmus und Uhrzeit abfragen und in den Job übernehmen."""
    mode = app.ui.radiolist(_("Wie oft soll gesichert werden?"),
                            [("taeglich", _("Jeden Tag"), not job.weekly),
                             ("woechentlich", _("Einmal pro Woche (sonntags)"), job.weekly)],
                            title=_("Zeitplan"))
    if mode is None:
        return False
    time = ask_time(app, job.time)
    if time is None:
        return False
    job.weekly, job.time = mode == "woechentlich", time
    return True


def ask_time(app, current: str) -> str | None:
    return app.ui.ask_valid(_("Startzeit (HH:MM, z. B. 03:00):\n"
                            "Ist der Server zu dieser Zeit aus, wird die Sicherung nachgeholt."),
                            lambda t: None if bk.TIME_RE.match(t) else _("Format: HH:MM, z. B. 03:00"),
                            current, title=_("Zeitplan"))


def init_repo(app, job: BackupJob) -> bool:
    ui = app.ui
    for _attempt in range(3):
        try:
            bk.ensure_key(job, app.bpaths, app.system)
            ui.infobox(_("Richte die verschlüsselte Sicherung ein … bitte warten"))
            state, message = bk.init_repository(job, app.bpaths, app.system)
        except (CommandError, OSError) as exc:
            ui.msgbox(_("Einrichten fehlgeschlagen:\n"
                        "\n"
                        "{exc}").format(exc=exc), title=_("Fehler"))
            return False
        if state == "created":
            return True
        if state == "exists":
            ui.msgbox(_("An diesem Ort gibt es bereits eine Sicherung mit passendem Schlüssel.\n"
                      "Sie wird weiterverwendet."))
            return True
        if state == "error":
            ui.msgbox(_("Einrichten fehlgeschlagen:\n"
                        "\n"
                        "{message}").format(message=message), title=_("Fehler"))
            return False
        # wrong_key: Repository existiert mit anderem Schlüssel
        key = ui.passwordbox(_("An diesem Ort liegt bereits eine Sicherung mit einem anderen "
                             "Schlüssel.\n\nSchlüssel der vorhandenen Sicherung eingeben "
                             "(Abbrechen = anderen Ort wählen):"))
        if not key:
            return False
        bk.set_key(job, app.bpaths, app.system, key)
    ui.msgbox(_("Der Schlüssel passt nicht. Abgebrochen."))
    return False


def show_key(app, job: BackupJob, first: bool = False) -> None:
    key = bk.read_key(job, app.bpaths) or _("(im Probelauf nicht erzeugt)")
    head = _("Neue Sicherung eingerichtet.\n\n") if first else ""
    app.ui.msgbox(
        _("{head}WICHTIG - Schlüssel der Sicherung '{name}':\n"
          "\n"
          "    {key}\n"
          "\n"
          "Ohne diesen Schlüssel lassen sich die Daten NICHT wiederherstellen - auch nicht, wenn die Systemplatte des Servers defekt ist.\n"
          "Bewahre ihn getrennt vom Server auf (Passwort-Manager oder ausgedruckt).\n"
          "\n"
          "Auf dem Server gespeichert in: {key_file}").format(head=head, name=job.name, key=key, key_file=app.bpaths.key_file(job.name)),
        title=_("Schlüssel"))


def run_now(app, job: BackupJob) -> None:
    if app.run_cmd(app.system.start_unit_nowait, bk.service_name(job.name)):
        app.ui.msgbox(_("Die Sicherung läuft im Hintergrund.\n\n"
                      "Fortschritt: 'Log', Ergebnis: 'Status'."), title=job.name)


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
        _("Sicherung:     {name} ({label}, {mode})").format(
            name=job.name, label=label, mode=_("unverschlüsselt") if job.plain else _("verschlüsselt")),
        _("Ziel:          {where}").format(where=where),
        "Shares:        " + _shares_label(app, job),
        _("Konfiguration: {value}").format(value=_('wird mitgesichert') if job.include_config else _('nein')),
        _("Zeitplan:      {value}").format(value=_schedule(job)),
        _("Nächster Lauf: {value}").format(value=next_run or '-'),
        _("Aufbewahrung:  {keep_daily} Tage, {keep_weekly} Wochen, {keep_monthly} Monate").format(keep_daily=job.keep_daily, keep_weekly=job.keep_weekly, keep_monthly=job.keep_monthly),
    ]
    if bk.is_cloud(job):
        lines.append(_("Upload-Limit:  {value}").format(
            value=f"{job.upload_limit} KB/s" if job.upload_limit else _("keins")))
    lines.append("")
    if st:
        lines.append(_("Letzter Lauf:  {time} - {result}").format(
            time=_fmt_time(st.get("started")), result="OK" if st.get("ok") else _("FEHLER")))
        lines += ["", st.get("message", "")]
    else:
        lines.append(_("Letzter Lauf:  noch nie"))
    vf = bk.load_verify(app.bpaths, job.name)
    lines.append("")
    if vf:
        lines.append(_("Letzter Test:  {time} - {result}").format(
            time=_fmt_time(vf.get("time")), result="OK" if vf.get("ok") else _("FEHLER")))
        lines.append(vf.get("message", ""))
    else:
        lines.append(_("Letzter Test:  noch nie (Menüpunkt 'Testen')"))
    return "\n".join(lines)


def _retention(app, job: BackupJob) -> bool:
    def check(text):
        parts = text.split()
        if len(parts) != 3 or not all(p.isdigit() and int(p) <= 999 for p in parts):
            return _("Bitte drei Zahlen angeben: Tage Wochen Monate (z. B. 7 4 12).")
        if not any(int(p) for p in parts):
            return _("Mindestens ein Wert muss größer als 0 sein.")
        return None
    text = app.ui.ask_valid(
        _("Wie viele Stände sollen aufbewahrt werden?\n"
        "Format: Tage Wochen Monate  (z. B. 7 4 12 = je ein Stand der letzten 7 Tage,\n"
        "4 Wochen und 12 Monate). Ältere Stände werden sonntags entfernt."),
        check, f"{job.keep_daily} {job.keep_weekly} {job.keep_monthly}", title=_("Aufbewahrung"))
    if text is None:
        return False
    job.keep_daily, job.keep_weekly, job.keep_monthly = (int(p) for p in text.split())
    return True


def _upload_limit(app, job: BackupJob) -> bool:
    text = app.ui.ask_valid(
        _("Upload-Limit in KB/s (0 = unbegrenzt).\n"
        "Beispiel: 1000 ≈ 8 Mbit/s - lässt bei 10 Mbit/s Upload noch Luft fürs Internet."),
        lambda t: None if t.isdigit() else _("Bitte eine Zahl angeben (0 = unbegrenzt)."),
        str(job.upload_limit), title=_("Upload-Limit"))
    if text is None:
        return False
    job.upload_limit = int(text)
    return True


def _find_share(app, job: BackupJob):
    return next((s for s in app.cfg.shares if s.path.rstrip("/") == job.location.rstrip("/")), None)


def _share_label(app, job: BackupJob) -> str:
    share = _find_share(app, job)
    if share is None:
        return _("im Windows-Netzwerk nicht sichtbar")
    return _("[{name}], nur lesen").format(name=share.name)


def share_menu(app, job: BackupJob) -> None:
    """Offene Sicherung als Nur-Lese-Share zeigen. Die Ordnerrechte bleiben unverändert."""
    ui = app.ui
    share = _find_share(app, job)
    if not app.cfg.users:
        ui.msgbox(_("Es gibt noch keine Samba-Benutzer (Menü 2)."))
        return
    chosen = ui.checklist(_("Wer darf die Sicherung im Windows-Netzwerk ansehen (nur lesen)?\n"
                            "\n"
                            "Achtung: Wer hier angekreuzt ist, sieht die gesicherten Dateien ALLER Shares, auch die privaten der anderen. Niemand angekreuzt = keine Freigabe."),
                          [(u.name, "", bool(share and u.name in share.access)) for u in app.cfg.users],
                          title=_("Freigabe"))
    if chosen is None:
        return
    if not chosen:
        if share is not None:
            app.cfg.shares = [s for s in app.cfg.shares if s is not share]
            app.commit()
        return
    if share is None:
        name = ui.ask_valid(_("Name der Freigabe unter Windows:"), lambda n: share_name(n, app.cfg),
                            _("Sicherung"), title=_("Freigabe"))
        if name is None:
            return
        share = Share(name, job.location)
        app.cfg.shares.append(share)
    share.guest = share.guest_write = False
    share.access = {user: READ for user in chosen}
    if app.commit():
        ui.msgbox(_("Unter Windows: \\\\{server}\\{name}\n"
                    "\n"
                    "Jeder Stand ist ein Ordner mit Datum. Ansehen und herauskopieren geht, ändern und löschen nicht.").format(
                        server=app.cfg.globals.netbios_name or app.system.hostname(), name=share.name))


def edit(app, name: str) -> None:
    ui = app.ui
    last = None
    while True:
        job = app.cfg.find_job(name)
        if job is None:
            return
        items = [
            (_("Jetzt sichern"), _("Sicherung sofort im Hintergrund starten")),
            (_("Status"), _last(app, job)),
            (_("Wiederherstellen"), _("Dateien aus einem früheren Stand zurückholen")),
            (_("Testen"), _verify_label(app, job)),
            ("Shares", _shares_label(app, job)),
            (_("Zeitplan"), _schedule(job)),
            (_("Aufbewahrung"), _("{keep_daily} Tage, {keep_weekly} Wochen, {keep_monthly} Monate").format(keep_daily=job.keep_daily, keep_weekly=job.keep_weekly, keep_monthly=job.keep_monthly)),
        ]
        if bk.is_cloud(job):
            items.append((_("Upload-Limit"), f"{job.upload_limit} KB/s" if job.upload_limit
                          else "unbegrenzt"))
        items += [
            (_("Pausieren") if job.enabled else _("Fortsetzen"),
             _("Automatische Sicherung anhalten") if job.enabled else _("Automatik wieder einschalten")),
        ]
        if job.plain:
            items.append((_("Freigabe"), _share_label(app, job)))
        else:
            items.append((_("Schlüssel"), _("Schlüssel anzeigen")))
        items += [
            (_("Log"), _("Ausgabe der letzten Läufe")),
            (_("Löschen"), _("Sicherung entfernen (gesicherte Daten bleiben erhalten)")),
        ]
        choice = ui.menu(_("Sicherung '{name}' - {job_label}\n"
                           "Starten, prüfen, wiederherstellen und einstellen.").format(name=job.name, job_label=bk.job_label(job, app.bpaths)), items,
                         default=last, title=_("Datensicherung"), help=HELP.JOB_EDIT)
        if choice is None:
            return
        last = choice

        if choice == _("Jetzt sichern"):
            run_now(app, job)
        elif choice == _("Status"):
            ui.textbox(status_text(app, job), title=_("Status {name}").format(name=job.name))
        elif choice == _("Wiederherstellen"):
            restore_menu(app, job)
        elif choice == _("Testen"):
            verify_menu(app, job)
        elif choice == "Shares":
            if choose_shares(app, job):
                app.save_backup_config()
        elif choice == _("Zeitplan"):
            before = (job.weekly, job.time)
            if ask_schedule(app, job) and before != (job.weekly, job.time):
                app.save_backup_config()
        elif choice == _("Aufbewahrung"):
            if _retention(app, job):
                app.save_backup_config()
        elif choice == _("Upload-Limit"):
            if _upload_limit(app, job):
                app.save_backup_config()
        elif choice in (_("Pausieren"), _("Fortsetzen")):
            job.enabled = choice == _("Fortsetzen")
            app.save_backup_config()
        elif choice == _("Freigabe"):
            share_menu(app, job)
        elif choice == _("Schlüssel"):
            show_key(app, job)
        elif choice == _("Log"):
            ui.textbox(app.system.journal(bk.service_name(job.name)), title=f"Log {job.name}")
        elif choice == _("Löschen"):
            where = (job.location if not bk.is_cloud(job)
                     else f"{bk.job_label(job, app.bpaths)}: {job.location}")
            if job.plain:
                question = _("Sicherung '{name}' entfernen?\n"
                             "\n"
                             "Die automatische Sicherung wird beendet. Die bereits gesicherten Daten ({where}) bleiben erhalten.").format(name=job.name, where=where)
            else:
                question = (_("Sicherung '{name}' entfernen?\n"
                              "\n"
                              "Die automatische Sicherung wird beendet. Die bereits gesicherten Daten ({where}) und der Schlüssel ({key_file}) bleiben erhalten.").format(name=job.name, where=where, key_file=app.bpaths.key_file(job.name)))
            if not ui.yesno(question, default_no=True):
                continue
            app.cfg.backup_jobs = [j for j in app.cfg.backup_jobs if j.name != job.name]
            app.save_backup_config()
            return


# ---------------------------------------------------------------------------
# Probe-Wiederherstellung
# ---------------------------------------------------------------------------
def verify_menu(app, job: BackupJob) -> None:
    ui = app.ui
    if not ui.yesno(_("Probe-Wiederherstellung für '{name}'\n"
                      "\n"
                      "hortl holt {count} zufällig ausgewählte Dateien aus dem neuesten "
                      "Stand zurück, liest sie vollständig und vergleicht sie mit den "
                      "Originalen, soweit diese seither unverändert sind.\n"
                      "\n"
                      "Die Dateien landen in einem Arbeitsordner, der danach gelöscht wird. "
                      "An den Shares ändert sich nichts.\n"
                      "\n"
                      "Bei Cloud-Sicherungen werden dafür Daten heruntergeladen.\n"
                      "\n"
                      "Jetzt testen?").format(name=job.name, count=bk.VERIFY_FILES),
                    title=_("Sicherung testen")):
        return
    ui.infobox(_("Probe-Wiederherstellung läuft … bitte warten"))
    try:
        ok, message = bk.verify_sample(app.cfg, job, app.bpaths, app.system)
    except CommandError as exc:
        ok, message = False, str(exc)
    if ok:
        ui.msgbox(_("Test bestanden.\n\n{message}").format(message=message),
                  title=_("Sicherung testen"))
    else:
        ui.msgbox(_("Test FEHLGESCHLAGEN.\n\n{message}\n\n"
                    "Bitte die Sicherung prüfen (Status, Log) und notfalls neu einrichten.").format(
                        message=message), title=_("Sicherung testen"))


# ---------------------------------------------------------------------------
# Wiederherstellen
# ---------------------------------------------------------------------------
def restore_menu(app, job: BackupJob) -> None:
    ui = app.ui
    ui.infobox(_("Lade die Sicherungsstände …"))
    try:
        snaps = bk.list_snapshots(job, app.bpaths, app.system)
    except (RuntimeError, CommandError) as exc:
        ui.msgbox(_("Sicherungsstände konnten nicht gelesen werden:\n"
                    "\n"
                    "{exc}").format(exc=exc), title=_("Fehler"))
        return
    if not snaps:
        ui.msgbox(_("Es gibt noch keine Sicherungsstände."))
        return
    by_id = {s["short_id"]: s for s in snaps}
    sid = ui.menu(_("Schritt 1/3: Welchen Stand wiederherstellen? (neueste zuerst)\n"
                  "Das Ergebnis landet in einem neuen Ordner - nichts wird überschrieben."),
                  [(s["short_id"], bk.snapshot_label(s)) for s in snaps[:60]],
                  title=_("Wiederherstellen"), help=HELP.RESTORE)
    if sid is None:
        return
    snap = by_id[sid]
    shares = [s for s in app.cfg.shares if s.path in snap.get("paths", [])]
    if not shares:
        ui.msgbox(_("Dieser Stand enthält keinen der aktuellen Shares."))
        return
    share_name = ui.menu(_("Schritt 2/3: Aus welchem Share?"), [(s.name, s.path) for s in shares],
                         title=_("Wiederherstellen"), help=HELP.RESTORE)
    if share_name is None:
        return
    share = app.cfg.find_share(share_name)
    sub = ui.ask_valid(
        _("Schritt 3/3: Was soll aus [{name}] wiederhergestellt werden?\n"
          "Unterordner oder Datei relativ zum Share, z. B.  Fotos/2024\n"
          "Leer lassen = ganzer Share.").format(name=share.name),
        lambda p: _("Ungültiger Pfad.") if ".." in p.split("/") or not p.isprintable() else None,
        "", title=_("Wiederherstellen"))
    if sub is None:
        return
    include = share.path.rstrip("/") + ("/" + sub.strip("/") if sub.strip("/") else "")
    stamp = bk.snapshot_label(snap).replace(".", "-").replace(" ", "_").replace(":", "")
    final_dir = os.path.join(share.path, _("Wiederhergestellt") + f"_{stamp}")
    n = 2
    while os.path.exists(final_dir):
        final_dir = os.path.join(share.path, _("Wiederhergestellt") + f"_{stamp}_{n}")
        n += 1
    if not ui.yesno(_("Stand {snapshot_label}\n"
                      "\n"
                      "{include}\n"
                      "\n"
                      "wird wiederhergestellt nach\n"
                      "{final_dir}\n"
                      "\n"
                      "Vorhandene Dateien werden nicht verändert.").format(snapshot_label=bk.snapshot_label(snap), include=include, final_dir=final_dir)):
        return
    ui.infobox(_("Wiederherstellung läuft … bitte warten"))
    try:
        ok, result = bk.restore(job, app.bpaths, app.system, snap["id"], include,
                                share.path, final_dir)
    except CommandError as exc:
        ok, result = False, str(exc)
    if not ok:
        ui.msgbox(_("Wiederherstellung fehlgeschlagen:\n"
                    "\n"
                    "{result}").format(result=result), title=_("Fehler"))
        return
    app.run_cmd(app.system.prepare_dir, final_dir, share.guest, True)
    ui.msgbox(_("Wiederhergestellt nach:\n"
                "{result}\n"
                "\n"
                "Unter Windows im Share [{name}] im Ordner '{basename}'.").format(result=result, name=share.name, basename=os.path.basename(final_dir)), title=_("Wiederherstellen"))
