# SPDX-License-Identifier: GPL-3.0-or-later
"""End-to-end test for CI: back up a share with real restic, delete and damage
files, restore them and compare checksums. Covers both job kinds:

- "usb":   restic repository on a mounted file system (/mnt/usb, a tmpfs in CI)
- "cloud": restic over rclone, with an rclone remote of type "local"

Called by tests/e2e/smoke.sh as root inside a disposable container, after
hortl has been installed and the share "Familie" (/srv/familie) exists.
"""
import hashlib
import os
import shutil
import subprocess
import sys

sys.path.insert(0, "/opt/hortl")

from hortl import backup as bk                       # noqa: E402
from hortl.model import BackupJob, Config            # noqa: E402
from hortl.system import System                      # noqa: E402

CONFIG = "/etc/hortl/config.json"
SHARE = "/srv/familie"
USB = "/mnt/usb"
CLOUD_DIR = "/srv/cloud-target"
PRISTINE = "/tmp/hortl-e2e-pristine"


def fail(msg):
    print(f"FAIL: {msg}", file=sys.stderr)
    sys.exit(1)


def step(msg):
    print(f"\n==> {msg}", flush=True)


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def tree(root):
    """{relative path: sha256} of all files below root."""
    out = {}
    for base, _dirs, files in os.walk(root):
        for name in files:
            full = os.path.join(base, name)
            out[os.path.relpath(full, root)] = sha(full)
    return out


def hortl(*args):
    proc = subprocess.run(["hortl", *args], capture_output=True, text=True)
    print(proc.stdout + proc.stderr)
    return proc.returncode


def main():
    if os.geteuid() != 0 or not (os.path.exists("/.dockerenv") or os.environ.get("CI")):
        fail("run as root inside a CI container only")
    if not os.path.ismount(USB):
        fail(f"{USB} must be a mount point (container option --tmpfs {USB})")

    bp = bk.BackupPaths()
    system = System()

    step("Test data in the share")
    os.makedirs(f"{SHARE}/Fotos/Urlaub 2026", exist_ok=True)
    with open(f"{SHARE}/Brief.txt", "w", encoding="utf-8") as fh:
        fh.write("Liebe Grüße aus Köln – äöüß\n")
    with open(f"{SHARE}/Fotos/Urlaub 2026/Strand ä.jpg", "wb") as fh:
        fh.write(os.urandom(3 * 1024 * 1024))
    with open(f"{SHARE}/Fotos/leer.txt", "w"):
        pass
    original = tree(SHARE)
    shutil.rmtree(PRISTINE, ignore_errors=True)
    shutil.copytree(SHARE, PRISTINE)
    print(f"{len(original)} files")

    step("Backup jobs: USB and cloud (rclone local remote)")
    os.makedirs(CLOUD_DIR, exist_ok=True)
    if "lokal" not in dict(bk.remotes(bp)):
        bk.add_remote(bp, system, "lokal", {"type": "local"})
    cfg = Config.load(CONFIG)
    cfg.backup_jobs = [
        BackupJob(name="usb", kind="usb", location=f"{USB}/hortl-backup"),
        BackupJob(name="cloud", kind="cloud", remote="lokal", location=f"{CLOUD_DIR}/hortl"),
    ]
    cfg.save(CONFIG)
    for job in cfg.backup_jobs:
        bk.ensure_key(job, bp, system)
        state, msg = bk.init_repository(job, bp, system)
        if state != "created":
            fail(f"init {job.name}: {state} {msg}")
        if os.stat(bp.key_file(job.name)).st_mode & 0o077:
            fail(f"key file {job.name} is readable by others")
    if hortl("apply") != 0:
        fail("hortl apply with backup jobs")

    step("hortl backup run (as systemd would call it)")
    for job in cfg.backup_jobs:
        if hortl("backup", "run", job.name) != 0:
            fail(f"backup run {job.name}")
        status = bk.load_status(bp, job.name) or {}
        if not status.get("ok"):
            fail(f"status of {job.name} not ok: {status}")
    if hortl("backup", "status") != 0:
        fail("backup status")

    step("Second run only adds changes")
    with open(f"{SHARE}/Neu.txt", "w", encoding="utf-8") as fh:
        fh.write("neu\n")
    if hortl("backup", "run", "usb") != 0:
        fail("second backup run")
    if not bk.load_status(bp, "usb")["summary"].get("files_new"):
        fail("second run should report the new file")

    for job in cfg.backup_jobs:
        step(f"Restore from '{job.name}'")
        snaps = bk.list_snapshots(job, bp, system)
        if not snaps:
            fail(f"no snapshots in {job.name}")
        snap = snaps[-1]["short_id"]          # oldest = state of `original`

        # Disaster: folder deleted, file overwritten
        shutil.rmtree(f"{SHARE}/Fotos")
        with open(f"{SHARE}/Brief.txt", "w") as fh:
            fh.write("kaputt\n")

        target = f"{SHARE}/Wiederhergestellt-{job.name}"
        for include in (f"{SHARE}/Fotos", f"{SHARE}/Brief.txt"):
            ok, result = bk.restore(job, bp, system, snap, include, SHARE, target)
            if not ok:
                fail(f"restore {include}: {result}")
        restored = tree(target)
        expected = {k: v for k, v in original.items()
                    if k.startswith("Fotos/") or k == "Brief.txt"}
        if restored != expected:
            fail(f"restored files differ:\n expected {expected}\n got      {restored}")
        if open(f"{SHARE}/Brief.txt").read() != "kaputt\n":
            fail("restore must not overwrite the existing file")
        if any(n.startswith(".hortl-restore-") for n in os.listdir(SHARE)):
            fail("temporary restore folder left behind")
        print(f"{len(restored)} files restored, checksums match")

        # Undo the disaster for the next job (from the pristine copy, not from restic)
        shutil.rmtree(target)
        shutil.copytree(f"{PRISTINE}/Fotos", f"{SHARE}/Fotos")
        shutil.copy2(f"{PRISTINE}/Brief.txt", f"{SHARE}/Brief.txt")

    step("Configuration is part of the backup")
    job = cfg.backup_jobs[0]
    proc = subprocess.run(["restic", "ls", "latest", "/etc/hortl/config.json"],
                          env={**os.environ, **bk.restic_env(job, bp)},
                          capture_output=True, text=True)
    if "/etc/hortl/config.json" not in proc.stdout:
        fail("config.json missing in snapshot: " + proc.stderr)

    step("Repository integrity (restic check)")
    for job in cfg.backup_jobs:
        proc = subprocess.run(["restic", "check"], env={**os.environ, **bk.restic_env(job, bp)},
                              capture_output=True, text=True)
        if proc.returncode != 0:
            fail(f"restic check {job.name}: {proc.stderr}")

    step("Wrong key is detected, not overwritten")
    job = cfg.backup_jobs[0]
    key = bk.read_key(job, bp)
    bk.set_key(job, bp, system, "falscher-schluessel")
    state, _msg = bk.init_repository(job, bp, system)
    bk.set_key(job, bp, system, key)
    if state != "wrong_key":
        fail(f"wrong key should be detected, got {state}")
    if hortl("backup", "run", "usb") != 0:
        fail("backup after restoring the right key")

    step("hortl backup verify (test restore)")
    for job in cfg.backup_jobs:
        if hortl("backup", "verify", job.name) != 0:
            fail(f"verify {job.name}")
        vf = bk.load_verify(bp, job.name) or {}
        if not vf.get("ok") or not vf.get("compared"):
            fail(f"verify {job.name} should compare files with originals: {vf}")
    if any(n.startswith("verify-") and not n.endswith(".json") for n in os.listdir(bp.state_dir)):
        fail("verify left its scratch folder behind")

    step("Damaged repository is detected by verify")
    data_dir = f"{USB}/hortl-backup/data"
    packs = [os.path.join(b, n) for b, _d, names in os.walk(data_dir) for n in names]
    if not packs:
        fail("no data packs found")
    for pack in packs:
        os.chmod(pack, 0o644)
        size = os.path.getsize(pack)
        with open(pack, "r+b") as fh:          # every blob broken, size unchanged
            fh.write(b"\x00" * size)
    if hortl("backup", "verify", "usb") == 0:
        fail("verify must fail on a damaged repository")
    if (bk.load_verify(bp, "usb") or {}).get("ok"):
        fail("verify status must report the failure")

    step("Missing USB disk is refused")
    # A location that is not on a mounted disk would end up on the SD card
    cfg = Config.load(CONFIG)
    cfg.find_job("usb").location = "/srv/no-usb-disk/hortl-backup"
    cfg.save(CONFIG)
    if hortl("backup", "run", "usb") == 0:
        fail("backup must fail when the USB disk is not mounted")
    if (bk.load_status(bp, "usb") or {}).get("ok"):
        fail("status must report the failed backup")
    if os.path.exists("/srv/no-usb-disk"):
        fail("nothing may be written when the disk is missing")

    print("\nBACKUP/RESTORE CHECKS PASSED")


if __name__ == "__main__":
    main()
