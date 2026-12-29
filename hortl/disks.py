# SPDX-License-Identifier: GPL-3.0-or-later
"""Datenträger: erkennen, einbinden (fstab), vorbereiten, Speicherplatz.

Reine Funktionen ohne Systemzugriff - die Befehle führt System aus.
"""
from __future__ import annotations

from .i18n import _

import json
import os
import posixpath
import re

# Dateisysteme, die eingebunden werden können
UNIX_FS = ("ext4", "ext3", "ext2", "xfs", "btrfs")
FOREIGN_FS = ("exfat", "vfat", "ntfs")          # ohne Linux-Rechte (Windows/Mac-Platten)
MOUNTABLE_FS = UNIX_FS + FOREIGN_FS
# Dateisysteme, die "Vorbereiten" anlegen kann: (fs, Beschreibung, mkfs-Programm, Paket)
FORMAT_FS = {
    "ext4": (_("empfohlen - volle Linux-Rechte, robust"), "mkfs.ext4", "e2fsprogs"),
    "exfat": (_("Platte auch direkt am Windows/Mac lesbar"), "mkfs.exfat", "exfatprogs"),
}
MOUNT_BASES = ("/mnt/", "/media/", "/srv/")
FSTAB_MARK = "# hortl:"   # ältere Einträge ("# filebox:") zieht install.sh um
WARN_PERCENT = 90                               # ab hier "wenig Platz"
LABEL_RE = re.compile(r"^[A-Za-z0-9_-]{1,11}$")  # passt für ext4 (16) und exFAT (11)

SYSTEM_MOUNTS = ("/", "/boot", "/boot/firmware", "[SWAP]")
LSBLK_COLUMNS ="NAME,PATH,SIZE,TYPE,FSTYPE,LABEL,UUID,MOUNTPOINT,MODEL,TRAN,PKNAME"


# ---- Erkennen ----------------------------------------------------------------
def parse_lsblk(text: str) -> list:
    """`lsblk -J -b -o LSBLK_COLUMNS` -> flache Liste von Volumes.

    Jedes Volume: dict mit path, name, size, type (disk/part), fstype, label, uuid,
    mountpoint, model, tran, disk (Pfad der Platte), system (bool)."""
    data = json.loads(text or "{}")
    volumes = []

    def walk(node, disk):
        vol = {
            "path": node.get("path") or "/dev/" + node.get("name", ""),
            "name": node.get("name", ""),
            "size": int(node.get("size") or 0),
            "type": node.get("type", ""),
            "fstype": node.get("fstype") or "",
            "label": node.get("label") or "",
            "uuid": node.get("uuid") or "",
            "mountpoint": node.get("mountpoint") or "",
            "model": (node.get("model") or "").strip(),
            "tran": node.get("tran") or "",
            "disk": disk or "",
            "children": [c.get("path") or "/dev/" + c.get("name", "")
                         for c in node.get("children", [])],
        }
        if vol["type"] == "disk":
            vol["disk"] = vol["path"]
        if vol["type"] in ("disk", "part"):
            volumes.append(vol)
        for child in node.get("children", []):
            walk(child, vol["disk"])

    for dev in data.get("blockdevices", []):
        if dev.get("type") in ("loop", "rom", "zram") or dev.get("name", "").startswith(
                ("loop", "zram", "ram", "mtdblock")):
            continue
        walk(dev, None)

    system_disks = {v["disk"] for v in volumes if v["mountpoint"] in SYSTEM_MOUNTS}
    for v in volumes:
        # Gesperrt: die ganze Systemplatte (nie formatieren) und ihre System-Partitionen.
        # Eine zusätzliche Datenpartition auf der Boot-SSD bleibt einbindbar.
        v["system_disk"] = v["disk"] in system_disks
        v["system"] = v["mountpoint"] in SYSTEM_MOUNTS or (
            v["type"] == "disk" and v["system_disk"])
    return volumes


def state(vol: dict) -> str:
    """system | mounted | ready (Dateisystem vorhanden) | unknown_fs | empty | parted"""
    if vol["type"] == "disk" and vol["children"]:
        return "parted"          # Platte mit Partitionen - die Partitionen zählen
    if vol["system"]:
        return "system"
    if vol["mountpoint"]:
        return "mounted"
    if vol["fstype"] in MOUNTABLE_FS:
        return "ready"
    if vol["fstype"]:
        return "unknown_fs"      # z. B. LVM, RAID, swap, unbekannt
    return "empty"


STATE_LABEL = {
    "system": _("System (Betriebssystem) - wird nicht angefasst"),
    "mounted": "eingebunden",
    "ready": _("bereit zum Einbinden"),
    "unknown_fs": _("unbekanntes Dateisystem"),
    "empty": _("leer - muss vorbereitet werden"),
    "parted": _("Platte mit Partitionen"),
}


def human_size(num: int) -> str:
    value = float(num)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1000 or unit == "TB":
            return f"{value:.0f} {unit}" if unit in ("B", "KB") else f"{value:.1f} {unit}"
        value /= 1000
    return f"{num} B"


def describe(vol: dict) -> str:
    parts = [human_size(vol["size"])]
    if vol["fstype"]:
        parts.append(vol["fstype"])
    if vol["label"]:
        parts.append(f"\"{vol['label']}\"")
    if vol["model"]:
        parts.append(vol["model"])
    if vol["mountpoint"]:
        parts.append("-> " + vol["mountpoint"])
    return "  ".join(parts)


def suggest_mountpoint(vol: dict, taken=()) -> str:
    base = re.sub(r"[^a-z0-9_-]", "", (vol["label"] or "").lower().replace(" ", "_"))
    base = base or "platte"
    candidate, n = f"/mnt/{base}", 1
    while candidate in taken:
        n += 1
        candidate = f"/mnt/{base}{n}"
    return candidate


def check_mountpoint(path: str, taken=()) -> str | None:
    """Fehlermeldung oder None."""
    path = (path or "").strip()
    if not path.startswith("/") or path != posixpath.normpath(path):
        return _("Bitte einen absoluten Pfad angeben, z. B. /mnt/daten.")
    if not path.startswith(MOUNT_BASES) or path.rstrip("/") in ("/mnt", "/media", "/srv"):
        return _("Der Ordner muss unter /mnt/, /media/ oder /srv/ liegen, z. B. /mnt/daten.")
    if not re.fullmatch(r"[A-Za-z0-9/_.-]+", path):
        return _("Bitte nur Buchstaben, Ziffern, '-', '_' und '.' verwenden (keine Leerzeichen).")
    if path in taken:
        return _("{path} wird bereits für einen anderen Datenträger verwendet.").format(path=path)
    return None


def partition_path(disk: str, number: int = 1) -> str:
    """/dev/sda -> /dev/sda1, /dev/nvme0n1 -> /dev/nvme0n1p1, /dev/mmcblk1 -> ...p1"""
    return f"{disk}p{number}" if disk[-1:].isdigit() else f"{disk}{number}"


# ---- fstab -----------------------------------------------------------------
def mount_type(fstype: str, ntfs_driver: str = "ntfs3") -> str:
    return ntfs_driver if fstype == "ntfs" else fstype


def mount_options(fstype: str, gid: int) -> str:
    """Einhängeoptionen. nofail: Server startet auch ohne Platte.
    Fremde Dateisysteme kennen keine Linux-Rechte: alles gehört root:smbdata,
    die Gruppe darf lesen und schreiben, andere nichts."""
    base = "defaults,nofail,x-systemd.device-timeout=10s"
    if fstype in FOREIGN_FS:
        base += f",uid=0,gid={gid},umask=0007"
        if fstype == "vfat":
            base += ",quiet"           # chmod/chown nicht als Fehler melden
    return base


def fstab_line(uuid: str, target: str, fstype: str, gid: int,
               ntfs_driver: str = "ntfs3") -> str:
    passno = "2" if fstype in UNIX_FS and fstype != "xfs" and fstype != "btrfs" else "0"
    return (f"UUID={uuid}  {target}  {mount_type(fstype, ntfs_driver)}  "
            f"{mount_options(fstype, gid)}  0  {passno}")


def fstab_entries(text: str) -> list:
    """[(quelle, ziel, typ)] aller aktiven Zeilen."""
    result = []
    for line in text.splitlines():
        fields = line.split()
        if len(fields) >= 3 and not line.lstrip().startswith("#"):
            result.append((fields[0], fields[1].replace("\\040", " "), fields[2]))
    return result


def fstab_add(text: str, line: str, note: str) -> str:
    if text and not text.endswith("\n"):
        text += "\n"
    return f"{text}{FSTAB_MARK} {note}\n{line}\n"


def fstab_remove(text: str, target: str) -> tuple:
    """Entfernt die Zeile(n) für `target` samt vorangehendem hortl-Kommentar.
    Liefert (neuer Text, Anzahl entfernter Einträge)."""
    out, removed = [], 0
    for line in text.splitlines(keepends=True):
        fields = line.split()
        if len(fields) >= 2 and not line.lstrip().startswith("#") \
                and fields[1].replace("\\040", " ") == target:
            removed += 1
            if out and out[-1].startswith(FSTAB_MARK):
                out.pop()
            continue
        out.append(line)
    return "".join(out), removed


def fstab_targets(text: str) -> list:
    return [target for _x, target, _x in fstab_entries(text)]


# ---- Speicherplatz -----------------------------------------------------------
def usage(path: str):
    """(gesamt, frei) in Byte oder None."""
    try:
        st = os.statvfs(path)
    except (OSError, AttributeError):
        return None
    return st.f_blocks * st.f_frsize, st.f_bavail * st.f_frsize


def percent_used(total: int, free: int) -> int:
    return 0 if total <= 0 else round(100 * (total - free) / total)


def usage_text(total: int, free: int) -> str:
    return (_("{human_size} frei von {human_size2} ({percent_used} % belegt)").format(human_size=human_size(free), human_size2=human_size(total), percent_used=percent_used(total, free)))


def mount_of(path: str, mountpoints) -> str:
    """Längster passender Einhängepunkt für einen Pfad ('/' als Rückfall)."""
    best = "/"
    for mp in mountpoints:
        if mp and (path == mp or path.startswith(mp.rstrip("/") + "/")) and len(mp) > len(best):
            best = mp
    return best


def low_space(cfg, mountpoints, usage_fn=usage) -> list:
    """['/mnt/daten 95 %', ...] für Datenträger mit Shares, die zu voll sind."""
    result, seen = [], set()
    for share in cfg.shares:
        mp = mount_of(share.path, mountpoints)
        if mp in seen:
            continue
        seen.add(mp)
        info = usage_fn(mp)
        if info and percent_used(*info) >= WARN_PERCENT:
            result.append(f"{mp} {percent_used(*info)} %")
    return result


def users_of_mount(cfg, mountpoint: str) -> tuple:
    """(Shares, Sicherungen), die auf diesem Einhängepunkt liegen."""
    def inside(path):
        return path == mountpoint or path.startswith(mountpoint.rstrip("/") + "/")
    shares = [s.name for s in cfg.shares if inside(s.path)]
    jobs = [j.name for j in cfg.backup_jobs if j.kind == "usb" and inside(j.location)]
    return shares, jobs
