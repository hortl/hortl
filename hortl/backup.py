# SPDX-License-Identifier: GPL-3.0-or-later
"""Datensicherung mit restic.

- USB-Platte: restic-Repository direkt auf der Platte.
- USB offen:  lesbare Ordner ohne Verschlüsselung (siehe plain.py).
- Cloud:      restic-Repository über rclone - jeder Dienst, den rclone
              kennt (Google Drive, OneDrive, Dropbox, pCloud, Nextcloud,
              SFTP, S3, Backblaze B2, ...).

restic verschlüsselt jedes Repository (AES-256); der Schlüssel liegt nur auf
dem Server (/etc/hortl/backup/<job>.key) und muss zusätzlich sicher
aufbewahrt werden. Gestartet wird die Sicherung über systemd-Timer, die
`hortl backup run <job>` aufrufen.
"""
from __future__ import annotations

from .i18n import _

import base64
import binascii
import configparser
import json
import hashlib
import os
import random
import re
import secrets
from dataclasses import dataclass
from datetime import datetime

from .model import BackupJob, Config

KIND_LABEL = {"usb": _("USB-Platte"), "cloud": "Cloud", "pcloud": "Cloud"}

# Anzeigenamen der rclone-Typen (Typen ohne Eintrag werden wie in rclone angezeigt)
PROVIDERS = {
    "drive": "Google Drive", "onedrive": "OneDrive", "dropbox": "Dropbox",
    "pcloud": "pCloud", "webdav": "WebDAV/Nextcloud", "sftp": "SFTP",
    "s3": "S3", "b2": "Backblaze B2", "mega": "MEGA", "box": "Box",
    "koofr": "Koofr", "jottacloud": "Jottacloud", "hidrive": "HiDrive",
    "protondrive": "Proton Drive", "azureblob": "Azure Blob", "azurefiles": "Azure Files",
    "gcs": "Google Cloud Storage", "swift": "OpenStack Swift", "ftp": "FTP",
    "smb": "SMB/NAS", "yandex": "Yandex Disk", "zoho": "Zoho WorkDrive",
    "storj": "Storj", "seafile": "Seafile", "filen": "Filen", "icloud": "iCloud Drive",
    "opendrive": "OpenDrive", "putio": "put.io", "sharefile": "ShareFile",
    "sugarsync": "SugarSync", "internetarchive": "Internet Archive",
}
# Dienste, deren Anmeldung über "rclone authorize" am PC läuft und die hortl
# selbst eintragen kann (Token einfügen). Wert: zusätzliche Einträge im Abschnitt.
TOKEN_PROVIDERS = {"drive": {"scope": "drive"}, "dropbox": {}, "pcloud": {}}
# restic-Markierung aller Stände. Bleibt "filebox" (früherer Name), damit neue und
# ältere Stände gemeinsam nach der Aufbewahrungsregel ausgedünnt werden.
TAG = "filebox"
EXCLUDES = (".recycle", ".DS_Store", "Thumbs.db", "._*", ".hortl-restore-*", ".filebox-restore-*")
CONFIG_SOURCES = ("/etc/hortl", "/etc/samba", "/var/lib/samba/private")
PCLOUD_HOSTS = {"eu": "eapi.pcloud.com", "us": "api.pcloud.com"}
SERVICE_TEMPLATE = "hortl-backup@.service"
TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")

# restic-Rückgabewerte
RC_OK, RC_PARTIAL = 0, 3

# Probe-Wiederherstellung: so viele Dateien, höchstens so groß
VERIFY_FILES = 5
VERIFY_MAX_FILE = 50 * 1024 * 1024
VERIFY_MAX_TOTAL = 200 * 1024 * 1024
GLOB_CHARS = set("*?[]\\")


@dataclass
class BackupPaths:
    key_dir: str = "/etc/hortl/backup"
    state_dir: str = "/var/lib/hortl"
    rclone_conf: str = "/etc/hortl/rclone.conf"
    unit_dir: str = "/etc/systemd/system"
    binary: str = "/usr/local/sbin/hortl"

    @classmethod
    def for_dry_run(cls, base: str) -> "BackupPaths":
        return cls(key_dir=os.path.join(base, "backup-keys"),
                   state_dir=os.path.join(base, "state"),
                   rclone_conf=os.path.join(base, "rclone.conf"),
                   unit_dir=os.path.join(base, "systemd"))

    def key_file(self, job: str) -> str:
        return os.path.join(self.key_dir, f"{job}.key")

    def state_file(self, job: str) -> str:
        return os.path.join(self.state_dir, f"backup-{job}.json")

    def verify_file(self, job: str) -> str:
        return os.path.join(self.state_dir, f"verify-{job}.json")


def timer_name(job: str) -> str:
    return f"hortl-backup-{job}.timer"


def service_name(job: str) -> str:
    return f"hortl-backup@{job}.service"


def is_cloud(job: BackupJob) -> bool:
    """Alles außer USB läuft über rclone ("pcloud" = Jobs aus Version 1.x)."""
    return job.kind != "usb"


def schedule_label(job: BackupJob) -> str:
    text = _("sonntags {time}") if job.weekly else _("täglich {time}")
    return text.format(time=job.time)


def provider_name(rclone_type: str) -> str:
    return PROVIDERS.get(rclone_type, rclone_type or "Cloud")


def job_label(job: BackupJob, bp: "BackupPaths") -> str:
    """'USB-Platte' bzw. der Dienst der rclone-Verbindung, z. B. 'Google Drive'."""
    if job.plain:
        return _("USB offen")
    if not is_cloud(job):
        return KIND_LABEL["usb"]
    return provider_name(dict(remotes(bp)).get(job.remote, ""))


# ---------------------------------------------------------------------------
# restic-Befehle
# ---------------------------------------------------------------------------
def repository(job: BackupJob) -> str:
    if is_cloud(job):
        return f"rclone:{job.remote}:{job.location}"
    return job.location


PROGRESS_FPS = "0.0167"  # eine Fortschrittsmeldung je Minute


def restic_env(job: BackupJob, bp: BackupPaths) -> dict:
    return {
        "RESTIC_REPOSITORY": repository(job),
        "RESTIC_PASSWORD_FILE": bp.key_file(job.name),
        "RCLONE_CONFIG": bp.rclone_conf,
        # Mit --json meldet restic sonst rund 60-mal je Sekunde den Fortschritt.
        # Die Ausgabe liegt bis zum Ende im Speicher: Ein erster Cloud-Upload
        # über mehrere Tage hat so 8 GB gefüllt und wurde vom Kernel beendet.
        "RESTIC_PROGRESS_FPS": PROGRESS_FPS,
    }


def _limit(job: BackupJob) -> list:
    if is_cloud(job) and job.upload_limit:
        return ["--limit-upload", str(job.upload_limit)]
    return []


def backup_sources(cfg: Config, job: BackupJob) -> tuple:
    """Liefert (Pfade, Warnungen)."""
    names = job.shares or [s.name for s in cfg.shares]
    sources, warnings = [], []
    for name in names:
        share = cfg.find_share(name)
        if share is None:
            warnings.append(_("Share '{name}' existiert nicht mehr und wird übersprungen.").format(name=name))
        else:
            if not cfg.in_backup(share.path):   # Sicherung nicht in sich selbst sichern
                sources.append(share.path)
    if job.include_config:
        sources += CONFIG_SOURCES
    return list(dict.fromkeys(sources)), warnings


def backup_cmd(job: BackupJob, sources: list) -> list:
    cmd = ["restic", "backup", "--json", "--tag", TAG, "--tag", job.name]
    for pattern in EXCLUDES:
        cmd += ["--exclude", pattern]
    if job.kind == "usb":
        cmd += ["--exclude", job.location]  # Repository nie in sich selbst sichern
    return cmd + _limit(job) + list(sources)


def unlock_cmd() -> list:
    """Entfernt nur verwaiste Sperren (z. B. nach Absturz), nie die laufender Sicherungen."""
    return ["restic", "unlock"]


def forget_cmd(job: BackupJob, prune: bool) -> list:
    cmd = ["restic", "forget", "--tag", job.name, "--group-by", "host,tags",
           "--keep-daily", str(job.keep_daily),
           "--keep-weekly", str(job.keep_weekly),
           "--keep-monthly", str(job.keep_monthly)]
    if prune:
        cmd.append("--prune")
    return cmd + _limit(job)


def snapshots_cmd(job: BackupJob) -> list:
    return ["restic", "snapshots", "--json", "--tag", job.name]


def restore_cmd(snapshot_id: str, target: str, include) -> list:
    includes = [include] if isinstance(include, str) else list(include)
    cmd = ["restic", "restore", snapshot_id, "--target", target]
    for path in includes:
        cmd += ["--include", path]
    return cmd


def ls_cmd(snapshot_id: str) -> list:
    return ["restic", "ls", "--json", snapshot_id]


def parse_summary(stdout: str) -> dict:
    """Zusammenfassung aus `restic backup --json` (letzte summary-Zeile)."""
    for line in reversed(stdout.splitlines()):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            data = json.loads(line)
        except ValueError:
            continue
        if data.get("message_type") == "summary":
            return data
    return {}


def human_bytes(n) -> str:
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def summary_text(summary: dict) -> str:
    if not summary:
        return ""
    return (_("{get} neue, {get2} geänderte Dateien, +{human_bytes} (gesamt {get3} Dateien, {human_bytes2})").format(get=summary.get('files_new', 0), get2=summary.get('files_changed', 0), human_bytes=human_bytes(summary.get('data_added', 0)), get3=summary.get('total_files_processed', 0), human_bytes2=human_bytes(summary.get('total_bytes_processed', 0))))


# ---------------------------------------------------------------------------
# systemd
# ---------------------------------------------------------------------------
def service_unit(bp: BackupPaths) -> str:
    return f"""\
# Erzeugt von hortl
[Unit]
Description=hortl Datensicherung %i
Wants=network-online.target
After=network-online.target local-fs.target

[Service]
Type=oneshot
ExecStart={bp.binary} backup run %i
Nice=10
IOSchedulingClass=idle
"""


def timer_unit(job: BackupJob) -> str:
    return f"""\
# Erzeugt von hortl
[Unit]
Description=hortl Datensicherung {job.name} {"sonntags" if job.weekly else "täglich"} {job.time}

[Timer]
OnCalendar={"Sun " if job.weekly else ""}*-*-* {job.time}:00
Persistent=true
RandomizedDelaySec=5min
Unit={service_name(job.name)}

[Install]
WantedBy=timers.target
"""


def sync_units(cfg: Config, bp: BackupPaths, system) -> None:
    """Bringt die systemd-Timer in Einklang mit den Sicherungsjobs."""
    system.write_file(os.path.join(bp.unit_dir, SERVICE_TEMPLATE), service_unit(bp))
    wanted = {timer_name(j.name): j for j in cfg.backup_jobs}
    for job in cfg.backup_jobs:
        system.write_file(os.path.join(bp.unit_dir, timer_name(job.name)), timer_unit(job))
    existing = []
    if os.path.isdir(bp.unit_dir):
        existing = [n for n in os.listdir(bp.unit_dir)
                    if n.startswith("hortl-backup-") and n.endswith(".timer")]
    for name in existing:
        if name not in wanted:
            system.disable_service(name)
            system.remove_file(os.path.join(bp.unit_dir, name))
    system.daemon_reload()
    for name, job in wanted.items():
        if job.enabled:
            system.enable_service(name)
            system.restart_unit(name)  # neue Uhrzeit sofort übernehmen
        else:
            system.disable_service(name)


# ---------------------------------------------------------------------------
# Schlüssel & Repository
# ---------------------------------------------------------------------------
def ensure_key(job: BackupJob, bp: BackupPaths, system) -> bool:
    """Erzeugt einen zufälligen Schlüssel, falls keiner existiert. True = neu."""
    path = bp.key_file(job.name)
    if os.path.exists(path):
        return False
    system.write_file(path, secrets.token_urlsafe(32) + "\n", mode=0o600)
    return True


def set_key(job: BackupJob, bp: BackupPaths, system, key: str) -> None:
    system.write_file(bp.key_file(job.name), key.strip() + "\n", mode=0o600)


def read_key(job: BackupJob, bp: BackupPaths) -> str | None:
    try:
        with open(bp.key_file(job.name), encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return None


def init_repository(job: BackupJob, bp: BackupPaths, system) -> tuple:
    """Liefert ('exists' | 'created' | 'wrong_key' | 'error', Meldung)."""
    env = restic_env(job, bp)
    probe = system.run(["restic", "cat", "config"], env=env, mutating=False)
    if probe.returncode == 0:
        return "exists", ""
    err = (probe.stderr or "").lower()
    if "wrong password" in err or "no key found" in err:
        return "wrong_key", probe.stderr.strip()
    proc = system.run(["restic", "init"], env=env)
    if proc.returncode == 0:
        return "created", ""
    return "error", (proc.stderr or proc.stdout or "").strip()


def list_snapshots(job: BackupJob, bp: BackupPaths, system) -> list:
    if job.plain:
        from . import plain
        error = check_usb(job, system)
        if error:
            raise RuntimeError(error)
        return plain.snapshots(job)
    proc = system.run(snapshots_cmd(job), env=restic_env(job, bp), mutating=False)
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or "").strip() or _("restic snapshots fehlgeschlagen"))
    try:
        snaps = json.loads(proc.stdout or "[]") or []
    except ValueError:
        return []
    return sorted(snaps, key=lambda s: s.get("time", ""), reverse=True)


def snapshot_label(snap: dict) -> str:
    stamp = snap.get("time", "")[:16].replace("T", " ")
    try:
        stamp = datetime.strptime(stamp, "%Y-%m-%d %H:%M").strftime("%d.%m.%Y %H:%M")
    except ValueError:
        pass
    return stamp


def restore(job: BackupJob, bp: BackupPaths, system, snapshot_id: str, include: str,
            share_path: str, final_dir: str) -> tuple:
    """Stellt `include` (absoluter Pfad) aus einem Stand in den Ordner `final_dir` her.

    Es wird nichts überschrieben: restic schreibt zuerst in einen versteckten
    Arbeitsordner im selben Share, danach wird das Ergebnis verschoben.
    Liefert (ok, Zielpfad oder Fehlermeldung).
    """
    if job.plain:
        from . import plain
        return plain.restore(job, system, snapshot_id, include, final_dir)
    tmp = os.path.join(share_path, ".hortl-restore-" + secrets.token_hex(4))
    proc = system.run(restore_cmd(snapshot_id, tmp, include), env=restic_env(job, bp))
    if proc.returncode != 0:
        system.run(["rm", "-rf", tmp])
        return False, _tail(proc.stderr) or _("restic restore fehlgeschlagen")
    src = tmp + include
    if not system.dry_run and not os.path.exists(src):
        system.run(["rm", "-rf", tmp])
        return False, _("'{include}' ist in diesem Stand nicht enthalten.").format(include=include)
    system.run(["mkdir", "-p", final_dir])
    proc = system.run(["mv", src, final_dir + "/"])
    system.run(["rm", "-rf", tmp])
    if proc.returncode != 0:
        return False, _tail(proc.stderr) or _("Verschieben fehlgeschlagen")
    return True, os.path.join(final_dir, os.path.basename(include.rstrip("/")))


# ---------------------------------------------------------------------------
# pCloud / rclone
# ---------------------------------------------------------------------------
def parse_token(text: str) -> tuple:
    """Ausgabe von `rclone authorize "pcloud"` -> (token_json, hostname | None).

    Akzeptiert den Token als JSON oder den Base64-Block neuerer rclone-Versionen,
    der Token und pCloud-Hostname enthält. Wirft ValueError.
    """
    text = text.strip()
    if "--->" in text:
        text = text.split("--->", 1)[1]
    if "<---" in text:
        text = text.split("<---", 1)[0]
    text = text.strip()
    if not text:
        raise ValueError(_("Kein Token eingegeben."))
    if not text.startswith("{"):
        try:
            padded = text + "=" * (-len(text) % 4)
            text = base64.urlsafe_b64decode(padded).decode("utf-8")
        except (binascii.Error, UnicodeDecodeError, ValueError) as exc:
            raise ValueError(_("Der Token ist weder JSON noch gültiges Base64.")) from exc
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise ValueError(_("Der Token ist kein gültiges JSON.")) from exc
    hostname = None
    if "access_token" not in data:
        # Neuere rclone-Versionen: {"token": "<json>", "hostname": "..."} o. ä.
        inner = data.get("token")
        hostname = data.get("hostname")
        if isinstance(inner, str):
            try:
                inner = json.loads(inner)
            except ValueError as exc:
                raise ValueError(_("Der enthaltene Token ist kein gültiges JSON.")) from exc
        if not isinstance(inner, dict) or "access_token" not in inner:
            raise ValueError(_("Im Token fehlt 'access_token'."))
        data = inner
    return json.dumps(data, separators=(",", ":")), hostname


def _read_rclone_conf(bp: BackupPaths) -> configparser.ConfigParser:
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read(bp.rclone_conf, encoding="utf-8")
    except configparser.Error:
        pass
    return parser


def remotes(bp: BackupPaths) -> list:
    """Alle Verbindungen aus der rclone.conf von hortl: [(name, typ), ...]."""
    parser = _read_rclone_conf(bp)
    return [(name, parser.get(name, "type", fallback="")) for name in parser.sections()]


def pcloud_remotes(bp: BackupPaths) -> list:
    return [name for name, kind in remotes(bp) if kind == "pcloud"]


def add_remote(bp: BackupPaths, system, name: str, options: dict) -> None:
    """Hängt einen Abschnitt [name] an die rclone.conf an (Datei bleibt 0600)."""
    if "type" not in options:
        raise ValueError(_("Der Verbindung fehlt der Eintrag 'type'."))
    if name in dict(remotes(bp)):
        raise ValueError(_("Eine Verbindung '{name}' existiert bereits.").format(name=name))
    existing = ""
    if os.path.exists(bp.rclone_conf):
        with open(bp.rclone_conf, encoding="utf-8") as fh:
            existing = fh.read()
    lines = [f"[{name}]"] + [f"{key} = {value}" for key, value in options.items()]
    content = existing.rstrip("\n") + ("\n\n" if existing.strip() else "") + "\n".join(lines) + "\n"
    system.write_file(bp.rclone_conf, content, mode=0o600)


def remove_remote(bp: BackupPaths, system, name: str) -> None:
    parser = _read_rclone_conf(bp)
    if not parser.remove_section(name):
        return
    out = []
    for section in parser.sections():
        out.append(f"[{section}]")
        out += [f"{k} = {v}" for k, v in parser.items(section)]
        out.append("")
    system.write_file(bp.rclone_conf, "\n".join(out), mode=0o600)


def add_pcloud_remote(bp: BackupPaths, system, name: str, token: str, hostname: str) -> None:
    add_remote(bp, system, name, {"type": "pcloud", "hostname": hostname, "token": token})


def token_remote_options(rclone_type: str, token: str, hostname: str | None = None) -> dict:
    """Abschnitt für einen Dienst mit Anmeldung per `rclone authorize`."""
    options = {"type": rclone_type, **TOKEN_PROVIDERS.get(rclone_type, {})}
    if rclone_type == "pcloud":
        options["hostname"] = hostname or PCLOUD_HOSTS["eu"]
    options["token"] = token
    return options


def parse_remote_block(text: str) -> tuple:
    """Eingefügter Abschnitt einer rclone.conf -> (name, {option: wert}).

    Erwartet genau einen Abschnitt wie ihn `rclone config show <name>` ausgibt.
    Wirft ValueError.
    """
    parser = configparser.ConfigParser(interpolation=None)
    parser.optionxform = str  # Groß-/Kleinschreibung der Optionen erhalten
    try:
        parser.read_string(text.strip() + "\n")
    except configparser.Error as exc:
        raise ValueError(_("Das ist kein gültiger Abschnitt einer rclone.conf.")) from exc
    sections = parser.sections()
    if len(sections) != 1:
        raise ValueError(_("Bitte genau EINE Verbindung einfügen (beginnt mit [name])."))
    name = sections[0]
    options = dict(parser.items(name))
    if not options.get("type"):
        raise ValueError(_("In [{name}] fehlt die Zeile 'type = ...'.").format(name=name))
    if any("\n" in v for v in options.values()):
        raise ValueError(_("Werte dürfen nicht über mehrere Zeilen gehen."))
    return name, options


def obscure(system, secret: str) -> str:
    """Passwort für die rclone.conf verschleiern (über stdin, nie als Argument)."""
    proc = system.run_input(["rclone", "obscure", "-"], secret)
    value = (proc.stdout or "").strip()
    if proc.returncode != 0 or not value:
        raise RuntimeError((proc.stderr or "").strip() or _("rclone obscure fehlgeschlagen"))
    return value


def check_remote(bp: BackupPaths, system, remote: str) -> tuple:
    proc = system.run(["rclone", "--config", bp.rclone_conf, "lsd", f"{remote}:"],
                      mutating=False)
    return proc.returncode == 0, (proc.stderr or "").strip()


# ---------------------------------------------------------------------------
# USB-Platte
# ---------------------------------------------------------------------------
def mount_root(path: str) -> str:
    path = os.path.abspath(path)
    while not os.path.ismount(path):
        parent = os.path.dirname(path)
        if parent == path:
            break
        path = parent
    return path


def check_usb(job: BackupJob, system) -> str | None:
    root = mount_root(job.location)
    if root == "/":
        return (_("Die USB-Platte ist nicht eingehängt ({location} läge auf der Systemplatte). Sicherung abgebrochen.").format(location=job.location))
    if job.disk_uuid:
        uuid = system.fs_uuid(root)
        if uuid and uuid != job.disk_uuid:
            return (_("Unter {root} ist eine andere Platte eingehängt (UUID {uuid}, erwartet {disk_uuid}). Sicherung abgebrochen.").format(root=root, uuid=uuid, disk_uuid=job.disk_uuid))
    return None


# ---------------------------------------------------------------------------
# Status
# ---------------------------------------------------------------------------
def _load_json(path: str) -> dict | None:
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _save_json(path: str, data: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def load_status(bp: BackupPaths, job: str) -> dict | None:
    return _load_json(bp.state_file(job))


def save_status(bp: BackupPaths, job: str, status: dict) -> None:
    _save_json(bp.state_file(job), status)


def load_verify(bp: BackupPaths, job: str) -> dict | None:
    return _load_json(bp.verify_file(job))


def failed_jobs(cfg: Config, bp: BackupPaths) -> list:
    result = []
    for job in cfg.backup_jobs:
        status = load_status(bp, job.name)
        if job.enabled and status and not status.get("ok"):
            result.append(job.name)
    return result


# ---------------------------------------------------------------------------
# Probe-Wiederherstellung
# ---------------------------------------------------------------------------
def parse_ls(stdout: str) -> list:
    """Dateien aus `restic ls --json`: [{"path", "size"}, ...]."""
    files = []
    for line in (stdout or "").splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            data = json.loads(line)
        except ValueError:
            continue
        if data.get("type") == "file" and data.get("path"):
            files.append({"path": data["path"], "size": int(data.get("size") or 0)})
    return files


def pick_sample(files: list, roots: list, count: int = VERIFY_FILES,
                rng: random.Random | None = None) -> list:
    """Zufällige Stichprobe aus den Dateien unterhalb von `roots`.

    Bevorzugt nicht-leere Dateien, überspringt sehr große Dateien und Namen mit
    Platzhalterzeichen (restic --include versteht sie als Muster).
    """
    rng = rng or random.Random()
    prefixes = [r.rstrip("/") + "/" for r in roots]
    pool = [f for f in files
            if any(f["path"].startswith(p) for p in prefixes)
            and f["size"] <= VERIFY_MAX_FILE
            and not GLOB_CHARS & set(f["path"])]
    filled = [f for f in pool if f["size"] > 0]
    pool = filled or pool
    rng.shuffle(pool)
    sample, total = [], 0
    for f in pool:
        if len(sample) >= count:
            break
        if total + f["size"] > VERIFY_MAX_TOTAL:
            continue
        sample.append(f)
        total += f["size"]
    return sample


def _sha256(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _snapshot_epoch(snap: dict) -> float | None:
    """Zeitpunkt eines Stands als Unix-Zeit (restic liefert Nanosekunden)."""
    text = snap.get("time", "")
    match = re.match(r"^(.*T\d\d:\d\d:\d\d)(\.\d+)?(Z|[+-]\d\d:\d\d)?$", text)
    if not match:
        return None
    frac = (match.group(2) or ".0")[:7]
    zone = match.group(3) or "+00:00"
    try:
        return datetime.fromisoformat(match.group(1) + frac
                                      + ("+00:00" if zone == "Z" else zone)).timestamp()
    except ValueError:
        return None


def verify_sample(cfg: Config, job: BackupJob, bp: BackupPaths, system,
                  count: int = VERIFY_FILES, rng: random.Random | None = None,
                  now=None) -> tuple:
    """Holt eine Stichprobe aus dem neuesten Stand zurück und prüft sie.

    Die Dateien landen in einem Arbeitsordner unter /var/lib/hortl, der danach
    gelöscht wird; an den Shares ändert sich nichts. restic prüft beim Lesen die
    Prüfsummen aller Datenblöcke. Ist das Original seit der Sicherung unverändert,
    wird es zusätzlich bitgenau verglichen. Liefert (ok, meldung) und speichert
    das Ergebnis.
    """
    now = now or datetime.now()

    def finish(ok: bool, message: str, **extra):
        _save_json(bp.verify_file(job.name),
                   {"time": now.isoformat(timespec="seconds"), "ok": ok,
                    "message": message, **extra})
        return ok, message

    if system.dry_run:
        return True, _("Probelauf: Die Probe-Wiederherstellung wird nicht ausgeführt.")
    try:
        snaps = list_snapshots(job, bp, system)
    except RuntimeError as exc:
        return finish(False, _("Sicherungsstände konnten nicht gelesen werden:\n{exc}").format(exc=exc))
    if not snaps:
        return finish(False, _("Es gibt noch keinen Sicherungsstand, der geprüft werden kann."))
    snap = snaps[0]
    label = snapshot_label(snap)
    if job.plain:
        from . import plain
        checked, size, compared, errors = plain.verify(job, snap, rng)
        if errors:
            return finish(False, _("Stand {label}: Fehler gefunden:\n").format(label=label)
                          + "\n".join(errors[:10]), snapshot=snap["id"])
        return finish(True, _("Stand {label}: {count} Dateien ({total}) gelesen, {compared} davon "
                              "bitgenau mit dem Original verglichen - alles in Ordnung.").format(
            label=label, count=checked, total=human_bytes(size), compared=compared),
            snapshot=snap["id"], files=checked, compared=compared)
    env = restic_env(job, bp)
    proc = system.run(ls_cmd(snap["id"]), env=env, mutating=False)
    if proc.returncode != 0:
        return finish(False, _("Inhalt des Stands {label} konnte nicht gelesen werden:\n{err}").format(
            label=label, err=_tail(proc.stderr)), snapshot=snap.get("short_id", ""))
    roots = [s.path for s in cfg.shares if s.path in snap.get("paths", [])]
    sample = pick_sample(parse_ls(proc.stdout), roots, count, rng)
    if not sample:
        return finish(True, _("Stand {label}: Die gesicherten Shares enthalten keine Dateien, "
                              "die geprüft werden könnten.").format(label=label),
                      snapshot=snap.get("short_id", ""))

    os.makedirs(bp.state_dir, exist_ok=True)
    work = os.path.join(bp.state_dir, "verify-" + secrets.token_hex(4))
    try:
        proc = system.run(restore_cmd(snap["id"], work, [f["path"] for f in sample]), env=env)
        if proc.returncode != 0:
            return finish(False, _("Probe-Wiederherstellung aus Stand {label} fehlgeschlagen:\n{err}").format(
                label=label, err=_tail(proc.stderr)), snapshot=snap.get("short_id", ""))
        taken = _snapshot_epoch(snap)
        compared, errors = 0, []
        for f in sample:
            restored = work + f["path"]
            if not os.path.isfile(restored):
                errors.append(_("fehlt: {path}").format(path=f["path"]))
                continue
            if os.path.getsize(restored) != f["size"]:
                errors.append(_("falsche Größe: {path}").format(path=f["path"]))
                continue
            original = f["path"]
            try:
                unchanged = (taken is not None and os.path.isfile(original)
                             and os.path.getsize(original) == f["size"]
                             and os.path.getmtime(original) <= taken)
            except OSError:
                unchanged = False
            if unchanged:
                compared += 1
                if _sha256(restored) != _sha256(original):
                    errors.append(_("Inhalt weicht vom Original ab: {path}").format(path=f["path"]))
    finally:
        system.run(["rm", "-rf", work])

    total = human_bytes(sum(f["size"] for f in sample))
    if errors:
        return finish(False, _("Stand {label}: {n} von {count} Dateien fehlerhaft:\n").format(
            label=label, n=len(errors), count=len(sample)) + "\n".join(errors[:10]),
            snapshot=snap.get("short_id", ""))
    return finish(True, _("Stand {label}: {count} Dateien ({total}) zurückgeholt und gelesen, "
                          "{compared} davon bitgenau mit dem Original verglichen - alles in Ordnung.").format(
        label=label, count=len(sample), total=total, compared=compared),
        snapshot=snap.get("short_id", ""), files=len(sample), compared=compared)


# ---------------------------------------------------------------------------
# Sicherung ausführen (wird von systemd über die CLI aufgerufen)
# ---------------------------------------------------------------------------
def _tail(text: str, lines: int = 8) -> str:
    return "\n".join((text or "").strip().splitlines()[-lines:])


def monthly_due(job: BackupJob, now) -> bool:
    """Monatliche Prüfung: täglich am 1., wöchentlich beim ersten Lauf im Monat."""
    return now.day <= 7 if job.weekly else now.day == 1


def _run_plain(cfg: Config, job: BackupJob, bp: BackupPaths, system, now, log, status) -> tuple:
    from . import plain
    if not system.which("rsync"):
        return False, _("rsync ist nicht installiert (sudo apt install rsync).")
    error = check_usb(job, system)
    if error:
        return False, error
    _paths, warnings = backup_sources(cfg, job)
    for w in warnings:
        log(_("Warnung: ") + w)
    try:
        ok, message, status["summary"] = plain.run(cfg, job, system, now, log)
    except OSError as exc:
        return False, _("Sicherung fehlgeschlagen: {exc}").format(exc=exc)
    if ok and monthly_due(job, now):
        good, text = verify_sample(cfg, job, bp, system, now=now)
        log(_("Probe-Wiederherstellung: ") + text)
        if not good:
            return False, _("Probe-Wiederherstellung fehlgeschlagen:\n") + text
    return ok, "\n".join([message] + warnings)


def run_job(cfg: Config, job: BackupJob, bp: BackupPaths, system, now=None,
            log=print) -> tuple:
    """Führt eine Sicherung aus. Liefert (ok, meldung) und schreibt den Status."""
    now = now or datetime.now()
    status = {"started": now.isoformat(timespec="seconds"), "ok": False,
              "message": "", "summary": {}}

    def finish(ok: bool, message: str):
        status["ok"] = ok
        status["message"] = message
        status["finished"] = datetime.now().isoformat(timespec="seconds")
        save_status(bp, job.name, status)
        log(("OK: " if ok else _("FEHLER: ")) + message)
        return ok, message

    if job.plain:
        return finish(*_run_plain(cfg, job, bp, system, now, log, status))
    if not system.which("restic"):
        return finish(False, _("restic ist nicht installiert (sudo apt install restic)."))
    if is_cloud(job) and not system.which("rclone"):
        return finish(False, _("rclone ist nicht installiert (sudo apt install rclone)."))
    if not os.path.exists(bp.key_file(job.name)):
        return finish(False, _("Schlüsseldatei fehlt: {key_file}").format(key_file=bp.key_file(job.name)))
    if job.kind == "usb":
        error = check_usb(job, system)
        if error:
            return finish(False, error)

    sources, warnings = backup_sources(cfg, job)
    sources = [s for s in sources if os.path.exists(s)]
    for w in warnings:
        log(_("Warnung: ") + w)
    if not sources:
        return finish(False, _("Es gibt nichts zu sichern (keine vorhandenen Ordner)."))

    env = restic_env(job, bp)
    log(_("Sichere {n_sources} Ordner nach {repository} ...").format(n_sources=len(sources), repository=repository(job)))
    # Die Sperre eines abgebrochenen Laufs würde sonst Aufräumen und Prüfung verhindern.
    # Schlägt das fehl, meldet die Sicherung selbst den Grund.
    system.run(unlock_cmd(), env=env)
    proc = system.run(backup_cmd(job, sources), env=env)
    status["summary"] = parse_summary(proc.stdout or "")
    if proc.returncode not in (RC_OK, RC_PARTIAL):
        return finish(False, _("restic backup fehlgeschlagen:\n") + _tail(proc.stderr))
    notes = list(warnings)
    if proc.returncode == RC_PARTIAL:
        notes.append(_("Einige Dateien konnten nicht gelesen werden (siehe Log)."))

    prune = job.weekly or now.weekday() == 6  # sonntags alte Daten wirklich entfernen
    proc = system.run(forget_cmd(job, prune), env=env)
    if proc.returncode != 0:
        notes.append(_("Aufräumen alter Stände fehlgeschlagen: ") + _tail(proc.stderr, 3))

    if monthly_due(job, now):  # monatlich Repository prüfen und Stichprobe zurückholen
        proc = system.run(["restic", "check"], env=env)
        if proc.returncode != 0:
            return finish(False, _("Prüfung des Repositorys (restic check) meldet Fehler:\n")
                          + _tail(proc.stderr))
        ok, message = verify_sample(cfg, job, bp, system, now=now)
        log(_("Probe-Wiederherstellung: ") + message)
        if not ok:
            return finish(False, _("Probe-Wiederherstellung fehlgeschlagen:\n") + message)

    message = summary_text(status["summary"]) or _("Sicherung abgeschlossen.")
    if notes:
        message += "\n" + "\n".join(notes)
    return finish(True, message)
