"""Datensicherung mit restic.

- USB-Platte: restic-Repository direkt auf der Platte.
- pCloud:     restic-Repository über rclone in der Cloud.

restic verschlüsselt jedes Repository (AES-256); der Schlüssel liegt nur auf
dem Pi (/etc/smb-config/backup/<job>.key) und muss zusätzlich sicher
aufbewahrt werden. Gestartet wird die Sicherung über systemd-Timer, die
`smb-config backup run <job>` aufrufen.
"""
from __future__ import annotations

import base64
import binascii
import configparser
import json
import os
import re
import secrets
from dataclasses import dataclass
from datetime import datetime

from .model import BackupJob, Config

KIND_LABEL = {"usb": "USB-Platte", "pcloud": "pCloud"}
TAG = "smb-config"
EXCLUDES = (".recycle", ".DS_Store", "Thumbs.db", "._*", ".smb-config-restore-*")
CONFIG_SOURCES = ("/etc/smb-config", "/etc/samba", "/var/lib/samba/private")
PCLOUD_HOSTS = {"eu": "eapi.pcloud.com", "us": "api.pcloud.com"}
SERVICE_TEMPLATE = "smb-config-backup@.service"
TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")

# restic-Rückgabewerte
RC_OK, RC_PARTIAL = 0, 3


@dataclass
class BackupPaths:
    key_dir: str = "/etc/smb-config/backup"
    state_dir: str = "/var/lib/smb-config"
    rclone_conf: str = "/etc/smb-config/rclone.conf"
    unit_dir: str = "/etc/systemd/system"
    binary: str = "/usr/local/sbin/smb-config"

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


def timer_name(job: str) -> str:
    return f"smb-config-backup-{job}.timer"


def service_name(job: str) -> str:
    return f"smb-config-backup@{job}.service"


# ---------------------------------------------------------------------------
# restic-Befehle
# ---------------------------------------------------------------------------
def repository(job: BackupJob) -> str:
    if job.kind == "pcloud":
        return f"rclone:{job.remote}:{job.location}"
    return job.location


def restic_env(job: BackupJob, bp: BackupPaths) -> dict:
    return {
        "RESTIC_REPOSITORY": repository(job),
        "RESTIC_PASSWORD_FILE": bp.key_file(job.name),
        "RCLONE_CONFIG": bp.rclone_conf,
    }


def _limit(job: BackupJob) -> list:
    if job.kind == "pcloud" and job.upload_limit:
        return ["--limit-upload", str(job.upload_limit)]
    return []


def backup_sources(cfg: Config, job: BackupJob) -> tuple:
    """Liefert (Pfade, Warnungen)."""
    names = job.shares or [s.name for s in cfg.shares]
    sources, warnings = [], []
    for name in names:
        share = cfg.find_share(name)
        if share is None:
            warnings.append(f"Share '{name}' existiert nicht mehr und wird übersprungen.")
        else:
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


def restore_cmd(snapshot_id: str, target: str, include: str) -> list:
    return ["restic", "restore", snapshot_id, "--target", target, "--include", include]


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
    return (f"{summary.get('files_new', 0)} neue, {summary.get('files_changed', 0)} geänderte "
            f"Dateien, +{human_bytes(summary.get('data_added', 0))} "
            f"(gesamt {summary.get('total_files_processed', 0)} Dateien, "
            f"{human_bytes(summary.get('total_bytes_processed', 0))})")


# ---------------------------------------------------------------------------
# systemd
# ---------------------------------------------------------------------------
def service_unit(bp: BackupPaths) -> str:
    return f"""\
# Erzeugt von smb-config
[Unit]
Description=smb-config Datensicherung %i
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
# Erzeugt von smb-config
[Unit]
Description=smb-config Datensicherung {job.name} täglich {job.time}

[Timer]
OnCalendar=*-*-* {job.time}:00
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
                    if n.startswith("smb-config-backup-") and n.endswith(".timer")]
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
    proc = system.run(snapshots_cmd(job), env=restic_env(job, bp), mutating=False)
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or "").strip() or "restic snapshots fehlgeschlagen")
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
    tmp = os.path.join(share_path, ".smb-config-restore-" + secrets.token_hex(4))
    proc = system.run(restore_cmd(snapshot_id, tmp, include), env=restic_env(job, bp))
    if proc.returncode != 0:
        system.run(["rm", "-rf", tmp])
        return False, _tail(proc.stderr) or "restic restore fehlgeschlagen"
    src = tmp + include
    if not system.dry_run and not os.path.exists(src):
        system.run(["rm", "-rf", tmp])
        return False, f"'{include}' ist in diesem Stand nicht enthalten."
    system.run(["mkdir", "-p", final_dir])
    proc = system.run(["mv", src, final_dir + "/"])
    system.run(["rm", "-rf", tmp])
    if proc.returncode != 0:
        return False, _tail(proc.stderr) or "Verschieben fehlgeschlagen"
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
        raise ValueError("Kein Token eingegeben.")
    if not text.startswith("{"):
        try:
            padded = text + "=" * (-len(text) % 4)
            text = base64.urlsafe_b64decode(padded).decode("utf-8")
        except (binascii.Error, UnicodeDecodeError, ValueError) as exc:
            raise ValueError("Der Token ist weder JSON noch gültiges Base64.") from exc
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise ValueError("Der Token ist kein gültiges JSON.") from exc
    hostname = None
    if "access_token" not in data:
        # Neuere rclone-Versionen: {"token": "<json>", "hostname": "..."} o. ä.
        inner = data.get("token")
        hostname = data.get("hostname")
        if isinstance(inner, str):
            try:
                inner = json.loads(inner)
            except ValueError as exc:
                raise ValueError("Der enthaltene Token ist kein gültiges JSON.") from exc
        if not isinstance(inner, dict) or "access_token" not in inner:
            raise ValueError("Im Token fehlt 'access_token'.")
        data = inner
    return json.dumps(data, separators=(",", ":")), hostname


def pcloud_remotes(bp: BackupPaths) -> list:
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read(bp.rclone_conf, encoding="utf-8")
    except configparser.Error:
        return []
    return [s for s in parser.sections() if parser.get(s, "type", fallback="") == "pcloud"]


def add_pcloud_remote(bp: BackupPaths, system, name: str, token: str, hostname: str) -> None:
    existing = ""
    if os.path.exists(bp.rclone_conf):
        with open(bp.rclone_conf, encoding="utf-8") as fh:
            existing = fh.read()
    section = f"\n[{name}]\ntype = pcloud\nhostname = {hostname}\ntoken = {token}\n"
    system.write_file(bp.rclone_conf, existing.rstrip("\n") + "\n" + section, mode=0o600)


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
        return (f"Die USB-Platte ist nicht eingehängt ({job.location} läge auf der SD-Karte). "
                "Sicherung abgebrochen.")
    if job.disk_uuid:
        uuid = system.fs_uuid(root)
        if uuid and uuid != job.disk_uuid:
            return (f"Unter {root} ist eine andere Platte eingehängt "
                    f"(UUID {uuid}, erwartet {job.disk_uuid}). Sicherung abgebrochen.")
    return None


# ---------------------------------------------------------------------------
# Status
# ---------------------------------------------------------------------------
def load_status(bp: BackupPaths, job: str) -> dict | None:
    try:
        with open(bp.state_file(job), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def save_status(bp: BackupPaths, job: str, status: dict) -> None:
    os.makedirs(bp.state_dir, exist_ok=True)
    tmp = bp.state_file(job) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(status, fh, indent=2, ensure_ascii=False)
    os.replace(tmp, bp.state_file(job))


def failed_jobs(cfg: Config, bp: BackupPaths) -> list:
    result = []
    for job in cfg.backup_jobs:
        status = load_status(bp, job.name)
        if job.enabled and status and not status.get("ok"):
            result.append(job.name)
    return result


# ---------------------------------------------------------------------------
# Sicherung ausführen (wird von systemd über die CLI aufgerufen)
# ---------------------------------------------------------------------------
def _tail(text: str, lines: int = 8) -> str:
    return "\n".join((text or "").strip().splitlines()[-lines:])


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
        log(("OK: " if ok else "FEHLER: ") + message)
        return ok, message

    if not system.which("restic"):
        return finish(False, "restic ist nicht installiert (sudo apt install restic).")
    if job.kind == "pcloud" and not system.which("rclone"):
        return finish(False, "rclone ist nicht installiert (sudo apt install rclone).")
    if not os.path.exists(bp.key_file(job.name)):
        return finish(False, f"Schlüsseldatei fehlt: {bp.key_file(job.name)}")
    if job.kind == "usb":
        error = check_usb(job, system)
        if error:
            return finish(False, error)

    sources, warnings = backup_sources(cfg, job)
    sources = [s for s in sources if os.path.exists(s)]
    for w in warnings:
        log("Warnung: " + w)
    if not sources:
        return finish(False, "Es gibt nichts zu sichern (keine vorhandenen Ordner).")

    env = restic_env(job, bp)
    log(f"Sichere {len(sources)} Ordner nach {repository(job)} ...")
    proc = system.run(backup_cmd(job, sources), env=env)
    status["summary"] = parse_summary(proc.stdout or "")
    if proc.returncode not in (RC_OK, RC_PARTIAL):
        return finish(False, "restic backup fehlgeschlagen:\n" + _tail(proc.stderr))
    notes = list(warnings)
    if proc.returncode == RC_PARTIAL:
        notes.append("Einige Dateien konnten nicht gelesen werden (siehe Log).")

    prune = now.weekday() == 6  # sonntags alte Daten wirklich entfernen
    proc = system.run(forget_cmd(job, prune), env=env)
    if proc.returncode != 0:
        notes.append("Aufräumen alter Stände fehlgeschlagen: " + _tail(proc.stderr, 3))

    if now.day == 1:  # monatlich Repository prüfen
        proc = system.run(["restic", "check"], env=env)
        if proc.returncode != 0:
            return finish(False, "Prüfung des Repositorys (restic check) meldet Fehler:\n"
                          + _tail(proc.stderr))

    message = summary_text(status["summary"]) or "Sicherung abgeschlossen."
    if notes:
        message += "\n" + "\n".join(notes)
    return finish(True, message)
