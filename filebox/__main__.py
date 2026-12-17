"""Einstiegspunkt: sudo filebox [--dry-run]"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile

from . import __version__
from . import backup as bk
from .app import App
from .backup import BackupPaths
from .banner import APP_NAME, BANNER_WIDTH, banner, subtitle
from .apply import ApplyError, Paths, apply, save_original
from .importer import import_config
from .model import Config
from .system import CommandError, System
from .ui import UI


def _lock(path: str):
    """Verhindert, dass zwei Instanzen gleichzeitig laufen."""
    import fcntl
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fh = open(path, "w")
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print(f"{APP_NAME} läuft bereits in einem anderen Terminal.", file=sys.stderr)
        sys.exit(1)
    return fh


def first_start(ui: UI, system: System, paths: Paths) -> Config | None:
    """Import der bestehenden Konfiguration (SPEC 5). None = abgebrochen."""
    conf_text = ""
    if os.path.exists(paths.smb_conf_source):
        conf_text = system.testparm_dump(paths.smb_conf_source)
        if conf_text is None:  # testparm nicht nutzbar -> Rohdatei lesen
            with open(paths.smb_conf_source, encoding="utf-8", errors="replace") as fh:
                conf_text = fh.read()
    cfg, report = import_config(conf_text, system.samba_users(), system.group_members)

    cols, rows = shutil.get_terminal_size((80, 24))
    art = banner(subtitle(__version__)) + "\n\n" \
        if cols >= BANNER_WIDTH + 12 and rows >= 44 else ""
    text = (art + f"Willkommen bei {APP_NAME}!\n\n"
            f"{APP_NAME} übernimmt ab jetzt die Verwaltung der smb.conf.\n"
            "Die bestehende Konfiguration wurde eingelesen:\n\n  - "
            + "\n  - ".join(report)
            + f"\n\nDas Original wird gesichert unter\n  {paths.original_backup}\n\n"
            "Jetzt übernehmen und die smb.conf neu erzeugen?")
    if not ui.yesno(text, yes="Übernehmen", no="Beenden", title="Erster Start"):
        return None
    save_original(paths)
    return cfg


def backup_cli(args, paths: Paths | None = None, bpaths: BackupPaths | None = None,
               system: System | None = None) -> int:
    """`filebox backup run <job>` (von systemd aufgerufen) und `backup status`."""
    paths = paths or Paths()
    bpaths = bpaths or BackupPaths()
    if not os.path.exists(paths.config_json):
        print(f"{APP_NAME} ist noch nicht eingerichtet (sudo filebox).", file=sys.stderr)
        return 1
    cfg = Config.load(paths.config_json)

    if args.action == "status":
        if not cfg.backup_jobs:
            print("Keine Sicherungen eingerichtet.")
        for job in cfg.backup_jobs:
            st = bk.load_status(bpaths, job.name) or {}
            result = "noch nie gelaufen" if not st else \
                f"{'OK' if st.get('ok') else 'FEHLER'} ({st.get('started', '?')})"
            state = f"täglich {job.time}" if job.enabled else "pausiert"
            print(f"{job.name:<12} {bk.job_label(job, bpaths):<14} {state:<15} {result}")
            if st and not st.get("ok"):
                print("             " + st.get("message", "").replace("\n", "\n             "))
        return 0

    job = cfg.find_job(args.job)
    if job is None:
        print(f"Keine Sicherung namens '{args.job}'.", file=sys.stderr)
        return 1
    if system is None:
        if os.geteuid() != 0:
            print("Bitte mit Root-Rechten starten.", file=sys.stderr)
            return 1
        system = System()
    ok, _message = bk.run_job(cfg, job, bpaths, system)
    return 0 if ok else 1


def apply_cli(paths: Paths | None = None, bpaths: BackupPaths | None = None,
              system: System | None = None) -> int:
    """`filebox apply`: smb.conf und Sicherungs-Timer neu erzeugen, ohne Menü."""
    paths = paths or Paths()
    bpaths = bpaths or BackupPaths()
    if not os.path.exists(paths.config_json):
        print(f"{APP_NAME} ist noch nicht eingerichtet (sudo filebox).", file=sys.stderr)
        return 1
    if system is None:
        if os.geteuid() != 0:
            print("Bitte mit Root-Rechten starten:  sudo filebox apply", file=sys.stderr)
            return 1
        system = System()
    cfg = Config.load(paths.config_json)
    try:
        warnings = apply(cfg, paths, system)
        bk.sync_units(cfg, bpaths, system)
    except (ApplyError, CommandError) as exc:
        print(f"Fehler: {exc}", file=sys.stderr)
        return 1
    if warnings:
        print("Hinweise von testparm:\n" + warnings)
    print(f"smb.conf neu erzeugt, {len(cfg.backup_jobs)} Sicherung(en) eingerichtet.")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="filebox",
        description=f"{APP_NAME}: Samba-Shares, -Benutzer und -Rechte im Stil von "
                    "raspi-config verwalten.")
    parser.add_argument("--dry-run", action="store_true",
                        help="Probelauf: nichts am System ändern, Befehle nur anzeigen")
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    commands = parser.add_subparsers(dest="command", metavar="BEFEHL")
    backup_parser = commands.add_parser("backup", help="Datensicherung (für systemd/Skripte)")
    backup_actions = backup_parser.add_subparsers(dest="action", metavar="AKTION")
    backup_actions.required = True
    run_parser = backup_actions.add_parser("run", help="eine Sicherung jetzt ausführen")
    run_parser.add_argument("job", help="Name der Sicherung")
    backup_actions.add_parser("status", help="Status aller Sicherungen anzeigen")
    commands.add_parser("apply", help="smb.conf und Sicherungs-Timer aus der Konfiguration "
                                      "neu erzeugen (z. B. nach einem Update)")
    args = parser.parse_args(argv)

    if args.command == "backup":
        return backup_cli(args)
    if args.command == "apply":
        return apply_cli()

    if not shutil.which("whiptail"):
        print("whiptail fehlt: sudo apt install whiptail", file=sys.stderr)
        return 1
    if not shutil.which("testparm"):
        print("Samba ist nicht installiert: sudo apt install samba", file=sys.stderr)
        return 1
    if not args.dry_run and os.geteuid() != 0:
        print("Bitte mit Root-Rechten starten:  sudo filebox", file=sys.stderr)
        return 1

    if args.dry_run:
        base = os.path.join(tempfile.gettempdir(), f"filebox-dryrun-{os.getuid()}")
        paths = Paths.for_dry_run(base)
        bpaths = BackupPaths.for_dry_run(base)
    else:
        paths = Paths()
        bpaths = BackupPaths()
    system = System(dry_run=args.dry_run)
    ui = UI(title=APP_NAME, backtitle=f"{APP_NAME} {__version__}"
            + ("  [PROBELAUF - keine Änderungen am System]" if args.dry_run else ""))
    lock = _lock(paths.lock_file)

    try:
        if os.path.exists(paths.config_json):
            cfg = Config.load(paths.config_json)
            app = App(ui, system, paths, cfg, bpaths)
        else:
            cfg = first_start(ui, system, paths)
            if cfg is None:
                return 0
            app = App(ui, system, paths, cfg, bpaths)
            if not app.commit():
                return 1
        app.run()
    except KeyboardInterrupt:
        pass
    finally:
        lock.close()
        os.system("clear")

    if args.dry_run:
        print(banner(subtitle(__version__)) + "\n")
        print("Probelauf beendet. Es wurde nichts am System geändert.\n")
        print(f"Erzeugte smb.conf: {paths.smb_conf}")
        if system.log:
            print("\nDiese Befehle wären ausgeführt worden:")
            for cmd in system.log:
                print("  " + cmd)
    return 0


if __name__ == "__main__":
    sys.exit(main())
