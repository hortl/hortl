# SPDX-License-Identifier: GPL-3.0-or-later
"""Datenmodell und Persistenz (config.json).

Die Zustandsdatei ist die einzige Quelle der Wahrheit; die smb.conf wird
daraus erzeugt. Passwörter werden hier nie gespeichert.
"""
from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass, field, fields

SCHEMA_VERSION = 1

# Gemeinsame Linux-Gruppe aller Samba-Benutzer (siehe SPEC 4.3).
SMBDATA = "smbdata"
# Rechte-Eintrag "Alle Samba-Benutzer".
ALL_USERS = "@" + SMBDATA

READ = "read"
WRITE = "write"
LEVELS = (READ, WRITE)


def principal_sort_key(principal: str):
    """Sortierung: Alle Benutzer, dann Gruppen, dann Benutzer."""
    if principal == ALL_USERS:
        rank = 0
    elif principal.startswith("@"):
        rank = 1
    else:
        rank = 2
    return (rank, principal.lower())


@dataclass
class Share:
    name: str
    path: str
    comment: str = ""
    browseable: bool = True
    guest: bool = False          # öffentlicher Share (Gäste ohne Passwort)
    guest_write: bool = False    # Gäste dürfen schreiben
    # Principal ("anna", "@familie", ALL_USERS) -> READ | WRITE
    access: dict = field(default_factory=dict)
    # Zusatzoptionen (z. B. beim Import übernommen), werden unverändert ausgegeben
    extra: dict = field(default_factory=dict)

    def principals(self, level: str | None = None) -> list:
        return sorted(
            (p for p, lvl in self.access.items() if level is None or lvl == level),
            key=principal_sort_key,
        )


@dataclass
class User:
    name: str
    managed: bool = True   # vom Tool angelegt (darf per userdel gelöscht werden)
    enabled: bool = True


@dataclass
class Group:
    name: str
    managed: bool = True   # vom Tool angelegt (darf per groupdel gelöscht werden)
    members: list = field(default_factory=list)


MIN_PROTOCOLS = ("SMB2", "SMB3", "SMB3_11")
ENCRYPTION = ("default", "desired", "required")
SIGNING = ("default", "mandatory")
LOG_LEVELS = (0, 1, 2, 3)


@dataclass
class Globals:
    # Name
    workgroup: str = "WORKGROUP"
    netbios_name: str = ""          # leer = Hostname
    server_string: str = "%h Samba"
    # Netzwerk
    disable_netbios: bool = False   # nur SMB über Port 445, nmbd aus
    interfaces: list = field(default_factory=list)   # leer = alle Schnittstellen
    hosts_allow: list = field(default_factory=list)  # leer = alle Rechner
    # Sicherheit
    min_protocol: str = "SMB2"      # MIN_PROTOCOLS
    encryption: str = "default"     # ENCRYPTION
    signing: str = "default"        # SIGNING
    # Kompatibilität
    macos: bool = False             # vfs_fruit für Mac-Clients
    veto_junk: bool = False         # ._*, .DS_Store, Thumbs.db blockieren
    # Protokoll
    log_level: int = 0
    auth_log: bool = False          # Anmeldungen protokollieren (auth_audit)
    # Eigene Optionen für [global]
    extra: dict = field(default_factory=dict)


BACKUP_KINDS = ("usb", "cloud", "pcloud")  # "pcloud" = Version 1.x


@dataclass
class BackupJob:
    """Eine automatische Datensicherung (Ziel + Zeitplan)."""
    name: str
    kind: str                       # "usb" | "cloud" (1.x: "pcloud")
    location: str                   # usb: Ordner auf der Platte; cloud: Ordner beim Dienst
    remote: str = ""                # cloud: Name der rclone-Verbindung
    disk_uuid: str = ""             # usb: UUID des Dateisystems (richtige Platte?)
    shares: list = field(default_factory=list)   # leer = alle Shares (auch künftige)
    include_config: bool = True     # hortl-/Samba-Konfiguration mitsichern
    time: str = "03:00"             # Startzeit
    weekly: bool = False            # nur sonntags statt täglich
    plain: bool = False             # usb: offen lesbare Ordner statt restic
    enabled: bool = True
    keep_daily: int = 7
    keep_weekly: int = 4
    keep_monthly: int = 12
    upload_limit: int = 0           # KiB/s (nur Cloud), 0 = unbegrenzt


def _migrate_job(job: "BackupJob") -> "BackupJob":
    """Version 1.x kannte nur "pcloud"; ab 2.0 heißt jede rclone-Sicherung "cloud"."""
    if job.kind == "pcloud":
        job.kind = "cloud"
    return job


def _build(cls, data: dict):
    names = {f.name for f in fields(cls)}
    return cls(**{k: v for k, v in (data or {}).items() if k in names})


@dataclass
class Config:
    globals: Globals = field(default_factory=Globals)
    shares: list = field(default_factory=list)
    users: list = field(default_factory=list)
    groups: list = field(default_factory=list)
    backup_jobs: list = field(default_factory=list)
    # Linux-Konten von Programmen (z. B. paperless, www-data), die über die Gruppe
    # smbdata Dateizugriff bekommen haben. Keine Samba-Anmeldung.
    service_accounts: list = field(default_factory=list)
    # Sprache der Oberfläche ("de", "en"; leer = Systemsprache)
    language: str = ""
    # Version des bestätigten Haftungsausschlusses (about.TERMS_VERSION)
    accepted_terms: str = ""

    # ---- Suchen -------------------------------------------------------
    def in_backup(self, path: str) -> bool:
        """Liegt der Ordner in einer USB-Sicherung (oder ist er sie selbst)?"""
        return any(job.kind == "usb" and (path.rstrip("/") + "/").startswith(job.location.rstrip("/") + "/")
                   for job in self.backup_jobs if job.location)

    def find_job(self, name: str) -> BackupJob | None:
        return next((j for j in self.backup_jobs if j.name == name), None)

    def find_share(self, name: str) -> Share | None:
        key = name.casefold()
        return next((s for s in self.shares if s.name.casefold() == key), None)

    def find_user(self, name: str) -> User | None:
        return next((u for u in self.users if u.name == name), None)

    def find_group(self, name: str) -> Group | None:
        return next((g for g in self.groups if g.name == name), None)

    # ---- Pflege -------------------------------------------------------
    def remove_principal(self, principal: str) -> None:
        """Entfernt einen Benutzer/eine Gruppe aus allen Share-Rechten."""
        for share in self.shares:
            share.access.pop(principal, None)

    def remove_user(self, name: str) -> None:
        self.remove_principal(name)
        for group in self.groups:
            if name in group.members:
                group.members.remove(name)
        self.users = [u for u in self.users if u.name != name]

    def remove_group(self, name: str) -> None:
        self.remove_principal("@" + name)
        self.groups = [g for g in self.groups if g.name != name]

    def groups_of(self, user: str) -> list:
        return [g.name for g in self.groups if user in g.members]

    # ---- (De)Serialisierung --------------------------------------------
    def to_dict(self) -> dict:
        return {
            "version": SCHEMA_VERSION,
            "globals": asdict(self.globals),
            "shares": [asdict(s) for s in self.shares],
            "users": [asdict(u) for u in self.users],
            "groups": [asdict(g) for g in self.groups],
            "backup_jobs": [asdict(j) for j in self.backup_jobs],
            "service_accounts": list(self.service_accounts),
            "language": self.language,
            "accepted_terms": self.accepted_terms,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Config":
        return cls(
            globals=_build(Globals, data.get("globals")),
            shares=[_build(Share, s) for s in data.get("shares", [])],
            users=[_build(User, u) for u in data.get("users", [])],
            groups=[_build(Group, g) for g in data.get("groups", [])],
            backup_jobs=[_migrate_job(_build(BackupJob, j)) for j in data.get("backup_jobs", [])],
            service_accounts=[str(a) for a in data.get("service_accounts", [])],
            # Konfigurationen vor 2.2 entstanden in der deutschen Fassung
            language=str(data.get("language", "de")),
            accepted_terms=str(data.get("accepted_terms", "")),
        )

    @classmethod
    def load(cls, path: str) -> "Config":
        with open(path, encoding="utf-8") as fh:
            return cls.from_dict(json.load(fh))

    def save(self, path: str) -> None:
        """Atomar schreiben, nur für root lesbar."""
        directory = os.path.dirname(path) or "."
        os.makedirs(directory, mode=0o700, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".config-", dir=directory)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(self.to_dict(), fh, indent=2, ensure_ascii=False)
                fh.write("\n")
            os.chmod(tmp, 0o600)
            os.replace(tmp, path)
        except BaseException:
            if os.path.exists(tmp):
                os.remove(tmp)
            raise
