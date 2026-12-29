# SPDX-License-Identifier: GPL-3.0-or-later
"""Offene (unverschlüsselte) Sicherung auf eine USB-Platte mit rsync.

Jeder Stand ist ein normaler Ordner mit allen Dateien und ohne hortl lesbar:

    <Ziel>/2026-12-29_030000/<Share>/...

Unveränderte Dateien sind Hardlinks auf den vorigen Stand und belegen keinen
zusätzlichen Platz. Ein Stand entsteht zuerst in ".unfertig" und bekommt seinen
Namen erst, wenn er vollständig ist.
"""
from __future__ import annotations

from .i18n import _

import os
import re
from datetime import datetime

from . import backup as bk
from .model import BackupJob, Config

try:  # nur unter Linux vorhanden
    import fcntl
except ImportError:  # pragma: no cover - Windows (Entwicklung/Tests)
    fcntl = None

META = ".hortl-stand.json"
PARTIAL = ".unfertig"
CONFIG_DIR = "_konfiguration"
STAMP_RE = re.compile(r"^\d{4}-\d\d-\d\d_\d{6}$")
# Dateisysteme mit Hardlinks und Linux-Rechten
FSTYPES = ("ext4", "ext3", "ext2", "btrfs", "xfs")
VERIFY_FILES = 50
RSYNC = ["rsync", "-aHAX", "--numeric-ids", "--stats"]
RC_VANISHED = 24   # Datei während der Sicherung gelöscht - unkritisch


def _inside(path: str, parent: str) -> bool:
    return path == parent or path.startswith(parent.rstrip("/") + "/")


def snapshots(job: BackupJob) -> list:
    """Vollständige Stände dieser Sicherung, neueste zuerst."""
    result = []
    try:
        names = os.listdir(job.location)
    except FileNotFoundError:
        return []
    for name in names:
        if not STAMP_RE.match(name):
            continue
        meta = bk._load_json(os.path.join(job.location, name, META))
        if meta and meta.get("job") == job.name:
            result.append({**meta, "id": name, "short_id": name})
    return sorted(result, key=lambda s: s["id"], reverse=True)


def locate(job: BackupJob, snap: dict, path: str) -> str | None:
    """Wo liegt `path` (absoluter Pfad des Originals) in diesem Stand?"""
    roots = [r for r in snap.get("dirs", {}) if _inside(path, r)]
    if not roots:
        return None
    root = max(roots, key=len)
    return os.path.join(job.location, snap["id"], snap["dirs"][root]) + path[len(root.rstrip("/")):]


def keep(ids: list, daily: int, weekly: int, monthly: int) -> set:
    """Welche Stände bleiben? Je Tag/Woche/Monat der neueste (wie bei restic)."""
    kept = set()
    for count, fmt in ((daily, "%Y-%m-%d"), (weekly, "%G-%V"), (monthly, "%Y-%m")):
        seen = set()
        for sid in sorted(ids, reverse=True):
            period = datetime.strptime(sid, "%Y-%m-%d_%H%M%S").strftime(fmt)
            if period in seen:
                continue
            if len(seen) >= count:
                break
            seen.add(period)
            kept.add(sid)
    return kept


def parse_stats(stdout: str) -> dict:
    def number(pattern):
        m = re.search(pattern, stdout or "")
        return int(re.sub(r"\D", "", m.group(1))) if m else 0
    return {"files": number(r"Number of files: .*?reg: ([\d.,]+)"),
            "new": number(r"Number of regular files transferred: ([\d.,]+)"),
            "bytes": number(r"Total file size: ([\d.,]+)"),
            "new_bytes": number(r"Total transferred file size: ([\d.,]+)")}


def rsync_cmd(job: BackupJob, source: str, target: str, link_dest: str | None) -> list:
    cmd = RSYNC + ["--delete"]
    for pattern in bk.EXCLUDES:
        cmd += ["--exclude", pattern]
    if _inside(job.location, source):  # Sicherung nie in sich selbst sichern
        cmd += ["--exclude", job.location[len(source.rstrip("/")):]]
    if link_dest:
        cmd += ["--link-dest", link_dest]
    return cmd + [source.rstrip("/") + "/", target + "/"]


def _share_dirs(cfg: Config, job: BackupJob) -> tuple:
    """({Pfad: Ordnername}, [alle Pfade]). Shares innerhalb anderer Shares nur einmal."""
    names = job.shares or [s.name for s in cfg.shares]
    shares = [s for s in cfg.shares if s.name in names and os.path.isdir(s.path)
              and not cfg.in_backup(s.path)]
    dirs = {}
    for share in sorted(shares, key=lambda s: len(s.path)):
        if not any(_inside(share.path, root) for root in dirs):
            dirs[share.path] = share.name
    return dirs, [s.path for s in shares]


def run(cfg: Config, job: BackupJob, system, now: datetime, log=print) -> tuple:
    """Neuen Stand anlegen und alte ausdünnen. Liefert (ok, Meldung, Zahlen)."""
    os.makedirs(job.location, mode=0o755, exist_ok=True)
    with open(os.path.join(job.location, ".sperre"), "w") as lock:
        if fcntl:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                return False, _("Diese Sicherung läuft gerade schon."), {}
        return _run(cfg, job, system, now, log)


def _run(cfg: Config, job: BackupJob, system, now: datetime, log) -> tuple:
    dirs, paths = _share_dirs(cfg, job)
    if not dirs:
        return False, _("Es gibt nichts zu sichern (keine vorhandenen Ordner)."), {}
    snaps = snapshots(job)
    previous = snaps[0] if snaps else None
    stamp = now.strftime("%Y-%m-%d_%H%M%S")
    final, work = os.path.join(job.location, stamp), os.path.join(job.location, PARTIAL)
    if os.path.exists(final):
        return False, _("Der Stand {stamp} existiert bereits.").format(stamp=stamp), {}
    # Nur die allererste, lange Sicherung wird nach einem Abbruch fortgesetzt. Später
    # enthält der Rest Hardlinks auf fertige Stände und wird deshalb neu angelegt.
    if previous and os.path.exists(work):
        system.run(["rm", "-rf", work])
    os.makedirs(work, mode=0o755, exist_ok=True)

    env = {"LC_ALL": "C"}
    total = {"files": 0, "new": 0, "bytes": 0, "new_bytes": 0}
    for path, name in dirs.items():
        log(_("Sichere {source} ...").format(source=path))
        link = locate(job, previous, path) if previous else None
        proc = system.run(rsync_cmd(job, path, os.path.join(work, name),
                                    link if link and os.path.isdir(link) else None), env=env)
        if proc.returncode not in (0, RC_VANISHED):
            return False, _("{source} konnte nicht vollständig gesichert werden:\n").format(source=path) \
                + bk._tail(proc.stderr), total
        for key, value in parse_stats(proc.stdout).items():
            total[key] += value
    if job.include_config:
        target = os.path.join(work, CONFIG_DIR)
        os.makedirs(target, exist_ok=True)
        os.chmod(target, 0o700)  # enthält Schlüssel und Kennwort-Prüfsummen: nur root
        sources = [s for s in bk.CONFIG_SOURCES if os.path.exists(s)]
        if sources:
            proc = system.run(RSYNC + ["-R", "--delete"] + sources + [target + "/"], env=env)
            if proc.returncode not in (0, RC_VANISHED):
                return False, _("{source} konnte nicht vollständig gesichert werden:\n").format(
                    source=_("Konfiguration")) + bk._tail(proc.stderr), total

    # Angaben zum Stand zuletzt: Ohne sie gilt ein Ordner nicht als Stand
    bk._save_json(os.path.join(work, META), {
        "job": job.name, "time": now.astimezone().isoformat(timespec="seconds"),
        "paths": paths, "dirs": dirs, **total})
    system.run(["sync", "-f", work])   # nur die Zielplatte abwarten, nicht alle
    os.rename(work, final)

    notes = []
    ids = [s["id"] for s in snapshots(job)]
    for sid in sorted(set(ids) - keep(ids, job.keep_daily, job.keep_weekly, job.keep_monthly) - {stamp}):
        proc = system.run(["rm", "-rf", os.path.join(job.location, sid)])
        if proc.returncode != 0:
            notes.append(_("Aufräumen alter Stände fehlgeschlagen: ") + bk._tail(proc.stderr, 3))
    message = _("{new} neue oder geänderte Dateien, +{new_bytes} (gesamt {files} Dateien, {size})").format(
        new=total["new"], new_bytes=bk.human_bytes(total["new_bytes"]), files=total["files"],
        size=bk.human_bytes(total["bytes"]))
    return True, "\n".join([message] + notes), total


def restore(job: BackupJob, system, snapshot_id: str, include: str, final_dir: str) -> tuple:
    """Kopiert `include` aus einem Stand nach `final_dir` (neuer Ordner). (ok, Ziel | Fehler)"""
    snap = next((s for s in snapshots(job) if s["id"] == snapshot_id), None)
    source = locate(job, snap, include.rstrip("/")) if snap else None
    if not source or not os.path.lexists(source):
        return False, _("'{include}' ist in diesem Stand nicht enthalten.").format(include=include)
    target = os.path.join(final_dir, os.path.basename(include.rstrip("/")))
    system.run(["mkdir", "-p", final_dir])
    proc = system.run(["cp", "-a", "-T", source, target])
    if proc.returncode != 0:
        system.run(["rm", "-rf", final_dir])
        return False, bk._tail(proc.stderr) or _("Kopieren fehlgeschlagen")
    return True, target


def verify(job: BackupJob, snap: dict, rng=None) -> tuple:
    """Stichprobe vollständig lesen und mit unveränderten Originalen vergleichen.

    Liefert (Dateien, Bytes, verglichen, [Fehler]).
    """
    base = os.path.join(job.location, snap["id"])
    files, origin = [], {}
    for root, name in snap.get("dirs", {}).items():
        top = os.path.join(base, name)
        for folder, _dirs, names in os.walk(top):
            for entry in names:
                path = os.path.join(folder, entry)
                if os.path.isfile(path) and not os.path.islink(path):
                    files.append({"path": path, "size": os.path.getsize(path)})
                    origin[path] = os.path.join(root, os.path.relpath(path, top))
    errors = []
    if len(files) < snap.get("files", 0):
        errors.append(_("Im Stand fehlen Dateien: {found} von {expected} vorhanden").format(
            found=len(files), expected=snap["files"]))
    sample = bk.pick_sample(files, [base], VERIFY_FILES, rng)
    compared = 0
    for f in sample:
        try:
            digest = bk._sha256(f["path"])
        except OSError as exc:
            errors.append(_("nicht lesbar: {path}").format(path=f["path"]) + f" ({exc.strerror})")
            continue
        original = origin[f["path"]]
        try:
            unchanged = (os.path.getsize(original) == f["size"]
                         and int(os.path.getmtime(original)) == int(os.path.getmtime(f["path"])))
            if not unchanged:
                continue
            same = bk._sha256(original) == digest
        except OSError:
            continue   # Original gelöscht oder verschoben
        compared += 1
        if not same:
            errors.append(_("Inhalt weicht vom Original ab: {path}").format(path=original))
    return len(sample), sum(f["size"] for f in sample), compared, errors
