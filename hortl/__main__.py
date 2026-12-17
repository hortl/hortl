# SPDX-License-Identifier: GPL-3.0-or-later
"""Einstiegspunkt: sudo hortl [--dry-run]"""
from __future__ import annotations

from .i18n import _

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
from . import about, i18n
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
        print(_("{APP_NAME} läuft bereits in einem anderen Terminal.").format(APP_NAME=APP_NAME), file=sys.stderr)
        sys.exit(1)
    return fh


def choose_language(ui: UI) -> None:
    """Erster Start: Sprache wählen. Bei einem Wechsel startet hortl neu."""
    if os.environ.get("HORTL_LANG"):
        return  # schon gewählt (oder bewusst vorgegeben)
    current = i18n.language()
    choice = ui.radiolist("Sprache / Language",
                          [(code, i18n.NAMES.get(code, code), code == current)
                           for code in i18n.available()],
                          title="hortl")
    if choice and choice != current:
        i18n.restart_in(choice)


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
    text = (art + _("Willkommen bei {APP_NAME}!\n"
                    "\n"
                    "{APP_NAME} übernimmt ab jetzt die Verwaltung der smb.conf.\n"
                    "Die bestehende Konfiguration wurde eingelesen:\n"
                    "\n"
                    "  - ").format(APP_NAME=APP_NAME)
            + "\n  - ".join(report)
            + _("\n"
                "\n"
                "Das Original wird gesichert unter\n"
                "  {original_backup}\n"
                "\n"
                "Jetzt übernehmen und die smb.conf neu erzeugen?").format(original_backup=paths.original_backup))
    if not ui.yesno(text, yes=_("Übernehmen"), no=_("Beenden"), title=_("Erster Start")):
        return None
    save_original(paths)
    cfg.language = i18n.language()
    cfg.accepted_terms = about.TERMS_VERSION
    return cfg


def backup_cli(args, paths: Paths | None = None, bpaths: BackupPaths | None = None,
               system: System | None = None) -> int:
    """`hortl backup run <job>` (von systemd aufgerufen), `backup verify <job>` und `backup status`."""
    paths = paths or Paths()
    bpaths = bpaths or BackupPaths()
    if not os.path.exists(paths.config_json):
        print(_("{APP_NAME} ist noch nicht eingerichtet (sudo hortl).").format(APP_NAME=APP_NAME), file=sys.stderr)
        return 1
    cfg = Config.load(paths.config_json)

    if args.action == "status":
        if not cfg.backup_jobs:
            print(_("Keine Sicherungen eingerichtet."))
        for job in cfg.backup_jobs:
            st = bk.load_status(bpaths, job.name) or {}
            result = _("noch nie gelaufen") if not st else \
                f"{'OK' if st.get('ok') else _('FEHLER')} ({st.get('started', '?')})"
            state = _("täglich {time}").format(time=job.time) if job.enabled else _("pausiert")
            print(f"{job.name:<12} {bk.job_label(job, bpaths):<14} {state:<15} {result}")
            if st and not st.get("ok"):
                print("             " + st.get("message", "").replace("\n", "\n             "))
            vf = bk.load_verify(bpaths, job.name)
            if vf:
                print("             " + _("Letzter Test: {time} {result}").format(
                    time=vf.get("time", "?"), result="OK" if vf.get("ok") else _("FEHLER")))
        return 0

    job = cfg.find_job(args.job)
    if job is None:
        print(_("Keine Sicherung namens '{job}'.").format(job=args.job), file=sys.stderr)
        return 1
    if system is None:
        if os.geteuid() != 0:
            print(_("Bitte mit Root-Rechten starten."), file=sys.stderr)
            return 1
        system = System()
    if args.action == "verify":
        ok, message = bk.verify_sample(cfg, job, bpaths, system)
        print(("OK: " if ok else _("FEHLER: ")) + message)
        return 0 if ok else 1
    ok, _message = bk.run_job(cfg, job, bpaths, system)
    return 0 if ok else 1


def apply_cli(paths: Paths | None = None, bpaths: BackupPaths | None = None,
              system: System | None = None) -> int:
    """`hortl apply`: smb.conf und Sicherungs-Timer neu erzeugen, ohne Menü."""
    paths = paths or Paths()
    bpaths = bpaths or BackupPaths()
    if not os.path.exists(paths.config_json):
        print(_("{APP_NAME} ist noch nicht eingerichtet (sudo hortl).").format(APP_NAME=APP_NAME), file=sys.stderr)
        return 1
    if system is None:
        if os.geteuid() != 0:
            print(_("Bitte mit Root-Rechten starten:  sudo hortl apply"), file=sys.stderr)
            return 1
        system = System()
    cfg = Config.load(paths.config_json)
    try:
        warnings = apply(cfg, paths, system)
        bk.sync_units(cfg, bpaths, system)
    except (ApplyError, CommandError) as exc:
        print(_("Fehler: {exc}").format(exc=exc), file=sys.stderr)
        return 1
    if warnings:
        print(_("Hinweise von testparm:\n") + warnings)
    print(_("smb.conf neu erzeugt, {n_backup_jobs} Sicherung(en) eingerichtet.").format(n_backup_jobs=len(cfg.backup_jobs)))
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="hortl",
        description=_("{APP_NAME}: Samba-Shares, -Benutzer und -Rechte im Stil von raspi-config verwalten.").format(APP_NAME=APP_NAME))
    parser.add_argument("--dry-run", action="store_true",
                        help=_("Probelauf: nichts am System ändern, Befehle nur anzeigen"))
    parser.add_argument("--version", action="version",
                        version=f"{APP_NAME} {__version__}  ({about.LICENSE}, {about.WEBSITE})")
    commands = parser.add_subparsers(dest="command", metavar=_("BEFEHL"))
    backup_parser = commands.add_parser("backup", help=_("Datensicherung (für systemd/Skripte)"))
    backup_actions = backup_parser.add_subparsers(dest="action", metavar=_("AKTION"))
    backup_actions.required = True
    run_parser = backup_actions.add_parser("run", help=_("eine Sicherung jetzt ausführen"))
    run_parser.add_argument("job", help=_("Name der Sicherung"))
    backup_actions.add_parser("status", help=_("Status aller Sicherungen anzeigen"))
    verify_parser = backup_actions.add_parser(
        "verify", help=_("Probe-Wiederherstellung: Stichprobe zurückholen und prüfen"))
    verify_parser.add_argument("job", help=_("Name der Sicherung"))
    commands.add_parser("apply", help=_("smb.conf und Sicherungs-Timer aus der Konfiguration "
                                      "neu erzeugen (z. B. nach einem Update)"))
    args = parser.parse_args(argv)

    if args.command == "backup":
        return backup_cli(args)
    if args.command == "apply":
        return apply_cli()

    if not shutil.which("whiptail"):
        print(_("whiptail fehlt: sudo apt install whiptail"), file=sys.stderr)
        return 1
    if not shutil.which("testparm"):
        print(_("Samba ist nicht installiert: sudo apt install samba"), file=sys.stderr)
        return 1
    if not args.dry_run and os.geteuid() != 0:
        print(_("Bitte mit Root-Rechten starten:  sudo hortl"), file=sys.stderr)
        return 1

    if args.dry_run:
        base = os.path.join(tempfile.gettempdir(), f"hortl-dryrun-{os.getuid()}")
        paths = Paths.for_dry_run(base)
        bpaths = BackupPaths.for_dry_run(base)
    else:
        paths = Paths()
        bpaths = BackupPaths()
    system = System(dry_run=args.dry_run)
    ui = UI(title=APP_NAME, backtitle=f"{APP_NAME} {__version__}"
            + (_("  [PROBELAUF - keine Änderungen am System]") if args.dry_run else ""))
    lock = _lock(paths.lock_file)

    try:
        if os.path.exists(paths.config_json):
            cfg = Config.load(paths.config_json)
            if cfg.language in i18n.available() and cfg.language != i18n.language():
                lock.close()
                i18n.restart_in(cfg.language)
            app = App(ui, system, paths, cfg, bpaths)
            if cfg.accepted_terms != about.TERMS_VERSION:
                if not about.ask_terms(ui):
                    return 0
                cfg.accepted_terms = about.TERMS_VERSION
                app.save_config()
        else:
            choose_language(ui)
            if not about.ask_terms(ui):
                return 0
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
        print(_("Probelauf beendet. Es wurde nichts am System geändert.\n"))
        print(_("Erzeugte smb.conf: {path}").format(path=paths.smb_conf))
        if system.log:
            print(_("\nDiese Befehle wären ausgeführt worden:"))
            for cmd in system.log:
                print("  " + cmd)
    return 0


if __name__ == "__main__":
    sys.exit(main())
