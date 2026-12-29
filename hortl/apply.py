# SPDX-License-Identifier: GPL-3.0-or-later
"""Apply-Pipeline: rendern -> testparm -> sichern -> ersetzen -> reload."""
from __future__ import annotations

from .i18n import _

import os
import shutil
from dataclasses import dataclass
from datetime import datetime

from .model import READ, SMBDATA, Config
from .render import render

KEEP_SNAPSHOTS = 10


@dataclass
class Paths:
    config_json: str = "/etc/hortl/config.json"
    smb_conf: str = "/etc/samba/smb.conf"            # Ziel der erzeugten Datei
    smb_conf_source: str = "/etc/samba/smb.conf"     # Quelle für den Import
    local_include: str = "/etc/samba/hortl.local.conf"
    backup_dir: str = "/var/backups/hortl"
    lock_file: str = "/run/lock/hortl.lock"

    @classmethod
    def for_dry_run(cls, base: str) -> "Paths":
        """Probelauf: alles Schreibende landet unter `base`, gelesen wird das Original."""
        return cls(
            config_json=os.path.join(base, "config.json"),
            smb_conf=os.path.join(base, "smb.conf"),
            backup_dir=os.path.join(base, "backups"),
            lock_file=os.path.join(base, "hortl.lock"),
        )

    @property
    def original_backup(self) -> str:
        return os.path.join(self.backup_dir, "smb.conf.original")


class ApplyError(Exception):
    """Die neue Konfiguration wurde nicht übernommen."""


def snapshot(paths: Paths) -> str | None:
    """Sichert den aktuellen Stand (smb.conf + config.json) in einen Zeitstempel-Ordner."""
    sources = [p for p in (paths.smb_conf, paths.config_json) if os.path.exists(p)]
    if not sources:
        return None
    os.makedirs(paths.backup_dir, mode=0o700, exist_ok=True)
    # Mikrosekunden halten die Namen auch bei schnellen Änderungen eindeutig und sortierbar.
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    target = os.path.join(paths.backup_dir, stamp)
    n = 1
    while os.path.exists(target):
        target = os.path.join(paths.backup_dir, f"{stamp}-{n:03d}")  # sortierbar
        n += 1
    os.makedirs(target, mode=0o700)
    for src in sources:
        shutil.copy2(src, os.path.join(target, os.path.basename(src)))
    prune(paths)
    return target


def list_snapshots(paths: Paths) -> list:
    """Neueste zuerst."""
    if not os.path.isdir(paths.backup_dir):
        return []
    names = [n for n in os.listdir(paths.backup_dir)
             if os.path.isdir(os.path.join(paths.backup_dir, n))]
    return sorted(names, reverse=True)


def prune(paths: Paths, keep: int = KEEP_SNAPSHOTS) -> None:
    for name in list_snapshots(paths)[keep:]:
        shutil.rmtree(os.path.join(paths.backup_dir, name), ignore_errors=True)


def apply(cfg: Config, paths: Paths, system, restart_nmbd: bool = False,
          restart: bool = False) -> str:
    """Übernimmt die Konfiguration. Liefert testparm-Hinweise; wirft ApplyError."""
    for share in cfg.shares:   # Shares auf eine Sicherung dürfen nie beschreibbar sein
        if cfg.in_backup(share.path):
            share.guest_write = False
            share.access = {who: READ for who in share.access}
    include = paths.local_include if os.path.exists(paths.local_include) else None
    text = render(cfg, include)

    os.makedirs(os.path.dirname(paths.smb_conf) or ".", exist_ok=True)
    tmp = paths.smb_conf + ".hortl.new"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(text)

    ok, messages = system.testparm(tmp)
    if not ok:
        os.remove(tmp)
        raise ApplyError(messages or _("testparm hat die Konfiguration abgelehnt."))

    snapshot(paths)
    os.chmod(tmp, 0o644)
    os.replace(tmp, paths.smb_conf)
    cfg.save(paths.config_json)

    # Alle Samba-Benutzer gehören zur gemeinsamen Gruppe (SPEC 4.3).
    system.ensure_group(SMBDATA)
    for user in cfg.users:
        if system.user_exists(user.name) and SMBDATA not in system.user_groups(user.name):
            system.add_to_group(user.name, SMBDATA)

    system.reload_samba(restart_nmbd=restart_nmbd, restart=restart)
    return _warnings(messages)


def _warnings(messages: str) -> str:
    keep = [line for line in messages.splitlines()
            if "WARNING" in line or "Unknown parameter" in line or "Ignoring" in line]
    return "\n".join(keep)


def save_original(paths: Paths) -> None:
    """Einmalige Sicherung der ursprünglichen smb.conf vor dem ersten Überschreiben."""
    if os.path.exists(paths.smb_conf_source) and not os.path.exists(paths.original_backup):
        os.makedirs(paths.backup_dir, mode=0o700, exist_ok=True)
        shutil.copy2(paths.smb_conf_source, paths.original_backup)
