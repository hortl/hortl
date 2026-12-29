# SPDX-License-Identifier: GPL-3.0-or-later
"""Menü 8: Datenträger einbinden, vorbereiten, aushängen; Speicherplatz."""
from __future__ import annotations

from ..i18n import _

import json
import re

from .. import disks as dk
from .. import help as HELP
from ..model import SMBDATA


# ---- Daten holen -----------------------------------------------------------
def volumes(app) -> list:
    try:
        return dk.parse_lsblk(app.system.block_devices() or "")
    except (ValueError, json.JSONDecodeError, TypeError):
        return []


def mountpoints(app) -> list:
    return [m["target"] for m in (app.system.mounts() or [])] + ["/"]


def low_space_warning(app) -> str:
    """Kurze Warnzeile für das Hauptmenü oder ''."""
    full = dk.low_space(app.cfg, mountpoints(app))
    return _("(!) Wenig Speicherplatz: ") + ", ".join(full) if full else ""


def space_lines(app) -> list:
    """Belegung aller Einhängepunkte, auf denen Shares liegen (+ Systemplatte)."""
    mps = mountpoints(app)
    used = sorted({dk.mount_of(s.path, mps) for s in app.cfg.shares} | {"/"})
    lines = []
    for mp in used:
        info = dk.usage(mp)
        if info:
            mark = _("  <- WENIG PLATZ") if dk.percent_used(*info) >= dk.WARN_PERCENT else ""
            name = mp + (_("  (Systemplatte)") if mp == "/" else "")
            lines.append(f"  {name:<28} {dk.usage_text(*info)}{mark}")
    return lines


# ---- Übersicht ---------------------------------------------------------------
def overview(app, vols: list) -> str:
    lines = []
    for disk in [v for v in vols if v["type"] == "disk"]:
        tran = f" ({disk['tran']})" if disk["tran"] else ""
        head = f"{disk['path']}  {dk.human_size(disk['size'])}  {disk['model']}{tran}"
        lines.append(head.rstrip())
        parts = [v for v in vols if v["type"] == "part" and v["disk"] == disk["path"]]
        for vol in parts or [disk]:
            st = dk.state(vol)
            if st == "parted":
                continue
            lines.append(f"  {vol['path']:<16} {dk.describe(vol)}")
            lines.append(f"  {'':<16} -> {dk.STATE_LABEL[st]}")
            if vol["mountpoint"] and not vol["system"]:
                info = dk.usage(vol["mountpoint"])
                if info:
                    lines.append(f"  {'':<16}    {dk.usage_text(*info)}")
                shares, jobs = dk.users_of_mount(app.cfg, vol["mountpoint"])
                if shares:
                    lines.append(f"  {'':<16}    Shares: {', '.join(shares)}")
                if jobs:
                    lines.append(_("  {value:<16}    Sicherungen: {join}").format(value='', join=', '.join(jobs)))
        lines.append("")
    if not lines:
        lines = [_("Keine Datenträger gefunden (lsblk lieferte nichts)."), ""]
    lines += [_("Speicherplatz der Shares:")] + (space_lines(app) or [_("  (keine Angaben)")])
    return "\n".join(lines)


# ---- Einbinden ---------------------------------------------------------------
def _ntfs_driver(app) -> str | None:
    if app.system.fs_available("ntfs3"):
        return "ntfs3"
    if app.system.package_installed("ntfs-3g"):
        return "ntfs-3g"
    if app.ui.yesno(_("Für NTFS-Platten wird das Paket ntfs-3g benötigt.\n\nJetzt installieren?")):
        app.ui.infobox(_("Installiere ntfs-3g ..."))
        if app.run_cmd(app.system.apt_install, "ntfs-3g"):
            return "ntfs-3g"
    return None


def mount_volume(app, vol: dict) -> str | None:
    """Trägt den Datenträger in /etc/fstab ein und hängt ihn ein. Liefert den Ordner."""
    ui, system = app.ui, app.system
    if not vol["uuid"]:
        ui.msgbox(_("{vol} hat keine UUID und kann nicht sicher eingebunden werden.").format(vol=vol['path']))
        return None
    fstab = system.read_fstab()
    for source, target, _x in dk.fstab_entries(fstab):
        if source == f"UUID={vol['uuid']}":
            if not ui.yesno(_("{vol} steht bereits in /etc/fstab (Ordner {target}).\n"
                              "\n"
                              "Jetzt dort einhängen?").format(vol=vol['path'], target=target)):
                return None
            proc = system.mount(target)
            if proc.returncode != 0:
                ui.msgbox(_("Einhängen fehlgeschlagen:\n"
                            "\n"
                            "{strip}").format(strip=(proc.stderr or proc.stdout).strip()),
                          title=_("Fehler"))
                return None
            ui.msgbox(_("{vol} ist unter {target} eingehängt.").format(vol=vol['path'], target=target))
            return target

    taken = set(dk.fstab_targets(fstab)) | set(mountpoints(app))
    target = ui.ask_valid(
        _("{vol}  {describe}\n"
          "\n"
          "In welchem Ordner soll die Platte erscheinen?\n"
          "(Shares legst du danach als Unterordner an, z. B. /mnt/daten/fotos.)").format(vol=vol['path'], describe=dk.describe(vol)),
        lambda p: dk.check_mountpoint(p, taken), dk.suggest_mountpoint(vol, taken),
        title=_("Einbinden"))
    if target is None:
        return None
    target = target.strip()

    fstype, driver = vol["fstype"], "ntfs3"
    if fstype in dk.FOREIGN_FS:
        if not ui.yesno(
                _("{fstype} ist ein Windows-/Mac-Dateisystem ohne Linux-Rechte.\n"
                  "\n"
                  "Das funktioniert: Samba regelt weiterhin, wer was darf. Aber\n"
                  " - Ordnerrechte pro Share entfallen (alles gehört der Gruppe smbdata),\n"
                  " - Programme (z. B. Docker) haben eingeschränkte Möglichkeiten,\n"
                  " - bei Stromausfall ist Datenverlust wahrscheinlicher.\n"
                  "\n"
                  "Für eine Platte, die dauerhaft am Server bleibt, ist ext4 besser\n"
                  "(Vorbereiten - löscht aber alle Daten).\n"
                  "\n"
                  "Trotzdem so einbinden?").format(fstype=fstype),
                title=_("Einbinden")):
            return None
        if fstype == "ntfs":
            driver = _ntfs_driver(app)
            if driver is None:
                return None
        elif not system.fs_available(fstype):
            ui.msgbox(_("Der Kernel unterstützt {fstype} nicht.").format(fstype=fstype), title=_("Fehler"))
            return None

    if not app.run_cmd(system.ensure_group, SMBDATA):
        return None
    gid = system.group_gid(SMBDATA)
    if gid is None:
        gid = 0 if system.dry_run else None
    if gid is None:
        ui.msgbox(_("Die Gruppe {SMBDATA} fehlt.").format(SMBDATA=SMBDATA), title=_("Fehler"))
        return None

    line = dk.fstab_line(vol["uuid"], target, fstype, gid, driver)
    if not ui.yesno(_("{vol} wird dauerhaft unter {target} eingebunden -\n"
                      "auch nach jedem Neustart. Fehlt die Platte einmal, startet\n"
                      "der Server trotzdem normal (Option nofail).\n"
                      "\n"
                      "Neue Zeile in /etc/fstab:\n"
                      "{line}\n"
                      "\n"
                      "(Sicherung der alten Datei: /etc/fstab.hortl.bak)").format(vol=vol['path'], target=target, line=line),
                    title=_("Einbinden")):
        return None

    if not app.run_cmd(system.make_dir, target):
        return None
    note = _("Datenträger {value}").format(value=vol['label'] or vol['path'])
    if not app.run_cmd(system.write_fstab, dk.fstab_add(fstab, line, note)):
        return None
    proc = system.mount(target)
    if proc.returncode != 0:
        app.run_cmd(system.write_fstab, fstab)   # alten Stand zurück
        ui.msgbox(_("Einhängen fehlgeschlagen - /etc/fstab wurde wiederhergestellt.\n\n")
                  + (proc.stderr or proc.stdout or "").strip(), title=_("Fehler"))
        return None
    ui.msgbox(_("{vol} ist jetzt unter {target} eingebunden.").format(vol=vol['path'], target=target), title=_("Einbinden"))
    return target


def offer_share(app, target: str) -> None:
    if app.ui.yesno(_("Jetzt einen Share auf der Platte anlegen?\n"
                      "\n"
                      "Er erhält einen Unterordner von {target}.").format(target=target)):
        from . import shares
        shares.create(app, base=target)


def mount_menu(app) -> None:
    ui = app.ui
    vols = volumes(app)
    ready = [v for v in vols if dk.state(v) == "ready"]
    if not ready:
        empty = [v["path"] for v in vols if dk.state(v) == "empty" and not v["system_disk"]]
        on_system = [v["path"] for v in vols if dk.state(v) == "empty" and v["system_disk"]
                     and v["type"] == "part"]
        if on_system:
            ui.msgbox(_("Auf der Systemplatte gibt es eine Partition ohne Dateisystem:\n"
                        "  {join}\n"
                        "\n"
                        "Die Systemplatte formatiert hortl aus Sicherheitsgründen nie selbst.\n"
                        "Einmalig im Terminal (prüfe den Namen genau!):\n"
                        "  sudo mkfs.ext4 -m 0 -L daten {on_system}\n"
                        "\n"
                        "Danach hier 'Einbinden' wählen.").format(join=', '.join(on_system), on_system=on_system[0]), title=_("Einbinden"))
        elif empty:
            ui.msgbox(_("Keine Platte mit Dateisystem gefunden.\n"
                        "\n"
                        "Leer: {join} - zuerst unter 'Vorbereiten' formatieren.").format(join=', '.join(empty)))
        else:
            ui.msgbox(_("Keine einbindbare Platte gefunden.\n\n"
                      "USB-Platte anschließen, ein paar Sekunden warten und erneut "
                      "versuchen. Bereits eingebundene Platten zeigt die Übersicht."))
        return
    choice = ui.menu(_("Welche Platte einbinden?\nNur Platten mit Dateisystem, die noch "
                     "nirgends eingehängt sind."),
                     [(v["path"], dk.describe(v)) for v in ready], title=_("Einbinden"),
                     help=HELP.DISK_MOUNT)
    if choice is None:
        return
    target = mount_volume(app, next(v for v in ready if v["path"] == choice))
    if target:
        offer_share(app, target)


# ---- Vorbereiten (formatieren) ----------------------------------------------
def format_candidates(vols: list) -> list:
    """Ganze Platten, die weder Systemplatte sind noch eingehängte Teile haben."""
    mounted = {v["disk"] for v in vols if v["mountpoint"]}
    return [v for v in vols if v["type"] == "disk" and not v["system"]
            and v["path"] not in mounted]


def format_menu(app) -> None:
    ui, system = app.ui, app.system
    vols = volumes(app)
    candidates = format_candidates(vols)
    if not candidates:
        ui.msgbox(_("Keine Platte zum Vorbereiten gefunden.\n\n"
                  "Die Systemplatte wird nie angeboten. Eingehängte Platten zuerst "
                  "unter 'Aushängen' entfernen."))
        return
    choice = ui.menu(_("Welche Platte vorbereiten?\nACHTUNG: Alle Daten darauf werden gelöscht!"),
                     [(v["path"], dk.describe(v)) for v in candidates], title=_("Vorbereiten"),
                     help=HELP.DISK_FORMAT)
    if choice is None:
        return
    disk = next(v for v in candidates if v["path"] == choice)
    parts = [v for v in vols if v["type"] == "part" and v["disk"] == disk["path"]]
    content = "\n".join(f"  {p['path']}  {dk.describe(p)}" for p in parts) or _("  (keine Partitionen)")
    usable = [p for p in parts if dk.state(p) == "ready"]
    if usable and not ui.yesno(
            _("{disk} ist bereits nutzbar:\n"
              "{content}\n"
              "\n"
              "Um die Platte mit ihren Daten zu verwenden, genügt  'Einbinden'  -\n"
              "dabei wird nichts gelöscht.\n"
              "\n"
              "'Vorbereiten' LÖSCHT dagegen alles. Trotzdem neu formatieren?").format(disk=disk['path'], content=content),
            yes=_("Formatieren"), no=_("Zurück"), default_no=True, title=_("Vorbereiten")):
        return

    fstype = ui.radiolist(_("Welches Dateisystem?"),
                          [(fs, desc, fs == "ext4") for fs, (desc, _x, _x) in dk.FORMAT_FS.items()],
                          title=_("Vorbereiten"))
    if fstype is None:
        return
    _x, tool, package = dk.FORMAT_FS[fstype]
    if not system.which(tool):
        if not ui.yesno(_("{tool} fehlt (Paket {package}). Jetzt installieren?").format(tool=tool, package=package)):
            return
        ui.infobox(_("Installiere {package} ...").format(package=package))
        if not app.run_cmd(system.apt_install, package):
            return
    label = ui.ask_valid(_("Name der Platte (Bezeichnung, z. B. daten):"),
                         lambda s: None if dk.LABEL_RE.match(s or "")
                         else _("1-11 Zeichen: Buchstaben, Ziffern, '-' und '_'."),
                         "daten", title=_("Vorbereiten"))
    if label is None:
        return
    answer = ui.inputbox(
        _("Zum Bestätigen unten  {disk}  eintippen (Abbrechen = nichts passiert).\n"
          "\n"
          "ALLE DATEN AUF {disk2} WERDEN UNWIDERRUFLICH GELÖSCHT!\n"
          "{disk2}  {describe}\n"
          "Inhalt:\n"
          "{content}\n"
          "Neu: eine Partition, {fstype}, Name \"{label}\".").format(disk=disk['name'], disk2=disk['path'], describe=dk.describe(disk), content=content, fstype=fstype, label=label),
        "", title=_("Vorbereiten - Bestätigung"))
    if answer is None or answer.strip() != disk["name"]:
        if answer is not None:
            ui.msgbox(_("Eingabe stimmt nicht überein - nichts wurde verändert."))
        return

    ui.infobox(_("{disk} wird vorbereitet ...").format(disk=disk['path']))
    part = dk.partition_path(disk["path"])
    if not (app.run_cmd(system.partition_disk, disk["path"])
            and app.run_cmd(system.make_fs, fstype, part, label)):
        return
    if system.dry_run:
        ui.msgbox(_("Probelauf: Die Platte wurde nicht verändert."))
        return
    new = next((v for v in volumes(app) if v["path"] == part), None)
    if new is None or not new["uuid"]:
        ui.msgbox(_("{part} wurde angelegt, ist aber noch nicht sichtbar. Bitte unter 'Einbinden' erneut versuchen.").format(part=part))
        return
    if ui.yesno(_("{part} ist bereit ({fstype}, \"{label}\").\n"
                  "\n"
                  "Jetzt einbinden?").format(part=part, fstype=fstype, label=label)):
        target = mount_volume(app, new)
        if target:
            offer_share(app, target)


# ---- Aushängen -------------------------------------------------------------
def _umount(app, target: str) -> bool:
    ui, system = app.ui, app.system
    proc = system.umount(target)
    if proc.returncode == 0:
        return True
    output = (proc.stderr or proc.stdout or "").strip()
    if re.search(r"busy|beschäftigt|in use", output, re.I) and ui.yesno(
            _("{target} wird noch verwendet (z. B. offene Dateien unter Windows).\n"
              "\n"
              "Samba kurz anhalten (verbundene Rechner werden getrennt) und erneut versuchen?").format(target=target), default_no=True):
        system.run(["systemctl", "stop", "smbd"])
        proc = system.umount(target)
        system.run(["systemctl", "start", "smbd"])
        if proc.returncode == 0:
            return True
        output = (proc.stderr or proc.stdout or "").strip()
    ui.msgbox(_("Aushängen fehlgeschlagen:\n"
                "\n"
                "{output}\n"
                "\n"
                "Läuft noch ein Programm oder eine Sicherung auf der Platte?").format(output=output), title=_("Fehler"))
    return False


def unmount_menu(app) -> None:
    ui, system = app.ui, app.system
    vols = [v for v in volumes(app) if dk.state(v) == "mounted"]
    fstab = system.read_fstab()
    mounted = {v["mountpoint"] for v in vols}
    # Einträge aus hortl, deren Platte gerade fehlt
    orphans = []
    lines = fstab.splitlines()
    for i, line in enumerate(lines[1:], 1):
        if lines[i - 1].startswith(dk.FSTAB_MARK) and len(line.split()) >= 2 \
                and line.split()[1] not in mounted:
            orphans.append(line.split()[1])
    items = [(v["mountpoint"], f"{v['path']}  {dk.describe(v).split('  -> ')[0]}") for v in vols]
    items += [(t, _("Platte fehlt - nur Eintrag in /etc/fstab")) for t in orphans]
    if not items:
        ui.msgbox(_("Keine eingebundene Platte gefunden (die Systemplatte wird nie angeboten)."))
        return
    target = ui.menu(_("Welche Platte aushängen?"), items, title=_("Aushängen"),
                     help=HELP.DISK_UNMOUNT)
    if target is None:
        return
    shares, jobs = dk.users_of_mount(app.cfg, target)
    warn = ""
    if shares:
        warn += _("\n"
                  "Diese Shares sind danach nicht erreichbar: {join}").format(join=', '.join(shares))
    if jobs:
        warn += _("\n"
                  "Diese Sicherungen schlagen dann fehl: {join}").format(join=', '.join(jobs))
    if target in orphans:
        action = "dauerhaft"
        if not ui.yesno(_("Eintrag für {target} aus /etc/fstab entfernen?{warn}").format(target=target, warn=warn), default_no=True):
            return
    else:
        action = ui.radiolist(
            _("{target} aushängen.{warn}").format(target=target, warn=warn),
            [(_("jetzt"), _("Sicher entfernen - kommt beim nächsten Start wieder"), True),
             ("dauerhaft", _("Aushängen und nicht mehr automatisch einbinden"), False)],
            title=_("Aushängen"))
        if action is None:
            return
        if not _umount(app, target):
            return
    if action == "dauerhaft":
        new, removed = dk.fstab_remove(system.read_fstab(), target)
        if removed:
            app.run_cmd(system.write_fstab, new)
    text = _("{target} ist ausgehängt. Die Platte kann jetzt abgezogen werden.").format(target=target)
    if action == "dauerhaft":
        text += _("\nSie wird nicht mehr automatisch eingebunden.")
    else:
        text += _("\nBeim nächsten Start wird sie wieder eingebunden.")
    ui.msgbox(text + _("\n\nDaten auf der Platte bleiben unverändert."), title=_("Aushängen"))


# ---- Belegung ----------------------------------------------------------------
def share_usage(app) -> str:
    app.ui.infobox(_("Belegung wird berechnet - bei vielen Dateien dauert das etwas ..."))
    lines = [_("Platz, den jeder Share belegt:"), ""]
    for share in sorted(app.cfg.shares, key=lambda s: s.name.casefold()):
        size = app.system.dir_size(share.path)
        shown = dk.human_size(size) if size is not None else _("Ordner fehlt / nicht lesbar")
        lines.append(f"  [{share.name}]".ljust(22) + f"{shown:>12}   {share.path}")
    if not app.cfg.shares:
        lines.append(_("  (keine Shares)"))
    lines += ["", _("Freier Platz:")] + (space_lines(app) or [_("  (keine Angaben)")])
    return "\n".join(lines)


# ---- Menü --------------------------------------------------------------------
def menu(app) -> None:
    ui = app.ui
    last = None
    while True:
        head = _("Datenträger: USB-Platten und SSDs für die Shares einbinden.")
        warning = low_space_warning(app)
        if warning:
            head += "\n" + warning
        choice = ui.menu(head, [
            (_("Übersicht"), _("Alle Platten, Speicherplatz, was darauf liegt")),
            (_("Einbinden"), _("Platte dauerhaft einhängen, z. B. unter /mnt/daten")),
            (_("Vorbereiten"), _("Neue Platte formatieren (LÖSCHT alle Daten)")),
            (_("Aushängen"), _("Platte sicher entfernen / Einbindung aufheben")),
            (_("Belegung"), _("Wie viel Platz jeder Share braucht")),
        ], default=last, title=_("Datenträger"), help=HELP.DISKS)
        if choice is None:
            return
        last = choice
        if choice == _("Übersicht"):
            ui.textbox(overview(app, volumes(app)), title=_("Datenträger"))
        elif choice == _("Einbinden"):
            mount_menu(app)
        elif choice == _("Vorbereiten"):
            format_menu(app)
        elif choice == _("Aushängen"):
            unmount_menu(app)
        elif choice == _("Belegung"):
            ui.textbox(share_usage(app), title=_("Belegung"))
