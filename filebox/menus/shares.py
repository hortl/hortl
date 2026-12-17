"""Menü 1: Shares."""
from __future__ import annotations

import os

from .. import help as HELP
from .. import validate
from ..model import ALL_USERS, LEVELS, Share
from ..render import render_share
from .common import (LEVEL_LABEL, edit_options, principal_label, principal_tag,
                     share_summary, tag_principal, on_root_fs)

NEW = "+"


def menu(app) -> None:
    last = None
    while True:
        items = [(s.name, share_summary(s))
                 for s in sorted(app.cfg.shares, key=lambda s: s.name.casefold())]
        items.append((NEW, "Neuen Share anlegen"))
        choice = app.ui.menu("Shares sind freigegebene Ordner, die unter Windows als\n"
                             "\\\\<pi-name>\\<share> erscheinen. Share wählen = bearbeiten.",
                             items, default=last, title="Shares", help=HELP.SHARES)
        if choice is None:
            return
        last = choice
        if choice == NEW:
            create(app)
        else:
            edit(app, choice)


# ---------------------------------------------------------------------------
def ask_path(app, init: str) -> str | None:
    while True:
        path = app.ui.ask_valid("Pfad des Ordners auf dem Pi:", validate.share_path, init)
        if path is None:
            return None
        path = validate.normalize_path(path)
        if on_root_fs(app, path) and not app.ui.yesno(
                f"{path} liegt auf der Systemplatte (SD-Karte).\n\n"
                "Für Daten wird eine USB-Platte/SSD empfohlen, z. B. unter /srv oder /mnt.\n\n"
                "Trotzdem verwenden?", default_no=True):
            init = path
            continue
        return path


def ask_type(app, share: Share) -> bool:
    """Fragt privat/öffentlich. False = abgebrochen."""
    current = "oeffentlich-rw" if share.guest and share.guest_write else \
        "oeffentlich" if share.guest else "privat"
    choice = app.ui.radiolist(
        "Wer darf auf den Share zugreifen?",
        [("privat", "Nur berechtigte Benutzer mit Passwort", current == "privat"),
         ("oeffentlich", "Gäste ohne Passwort dürfen lesen", current == "oeffentlich"),
         ("oeffentlich-rw", "Gäste ohne Passwort dürfen lesen + schreiben",
          current == "oeffentlich-rw")],
        title="Typ")
    if choice is None:
        return False
    share.guest = choice != "privat"
    share.guest_write = choice == "oeffentlich-rw"
    return True


def edit_access(app, share: Share) -> dict | None:
    """Rechte-Dialog. Liefert das neue access-Dict oder None (abgebrochen)."""
    access = dict(share.access)
    principals = [ALL_USERS]
    principals += ["@" + g.name for g in sorted(app.cfg.groups, key=lambda g: g.name)]
    principals += [u.name for u in sorted(app.cfg.users, key=lambda u: u.name)]
    principals += [p for p in access if p not in principals]  # z. B. importierte
    done = "OK"
    last = None
    while True:
        head = (f"Rechte für [{share.name}] - Eintrag wählen, um seine Stufe\n"
                "zu ändern (kein Zugriff / lesen / lesen + schreiben).")
        if share.guest:
            head += ("\nGäste: " + ("lesen + schreiben" if share.guest_write else "lesen"))
        items = [(principal_tag(p), f"{principal_label(p):<28} {LEVEL_LABEL[access.get(p)]}")
                 for p in principals]
        items.append((done, ">> Rechte speichern"))
        choice = app.ui.menu(head, items, default=last, cancel="Abbrechen", title="Rechte",
                             help=HELP.ACCESS)
        if choice is None:
            return None
        if choice == done:
            return access
        last = choice
        principal = tag_principal(choice)
        current = access.get(principal)
        level = app.ui.radiolist(
            f"Zugriff für {principal_label(principal)} auf [{share.name}]:",
            [("none", LEVEL_LABEL[None], current is None)]
            + [(lvl, LEVEL_LABEL[lvl], current == lvl) for lvl in LEVELS],
            title="Rechte")
        if level is None:
            continue
        if level == "none":
            access.pop(principal, None)
        else:
            access[principal] = level


def prepare_dir(app, share: Share, ask_recursive: bool = True) -> None:
    """Ordner anlegen bzw. Rechte setzen (SPEC 4.3)."""
    path = share.path
    if not os.path.isdir(path):
        if not app.ui.yesno(f"Der Ordner {path} existiert nicht.\n\nJetzt anlegen?"):
            app.ui.msgbox(f"Hinweis: Solange {path} fehlt, ist der Share nicht nutzbar.")
            return
        app.run_cmd(app.system.prepare_dir, path, share.guest)
        return
    recursive = False
    if ask_recursive:
        try:
            has_content = any(os.scandir(path))
        except OSError:
            has_content = False
        if has_content:
            recursive = app.ui.yesno(
                f"{path} enthält bereits Dateien.\n\n"
                "Rechte aller enthaltenen Dateien und Ordner anpassen, damit die "
                "berechtigten Benutzer darauf zugreifen können?\n"
                "(Gruppe smbdata, Gruppe darf lesen/schreiben)")
    app.run_cmd(app.system.prepare_dir, path, share.guest, recursive)


# ---------------------------------------------------------------------------
def create(app, base: str | None = None) -> None:
    ui = app.ui
    name = ui.ask_valid("Name des neuen Shares\n(so erscheint er unter Windows, z. B. \\\\pi\\daten):",
                        lambda n: validate.share_name(n, app.cfg), title="Neuer Share")
    if name is None:
        return
    if base is None:
        # Vorschlag: erste eingebundene Datenplatte, sonst /srv
        mounts = [m["target"] for m in (app.system.mounts() or [])
                  if isinstance(m, dict) and m.get("target", "").startswith(("/mnt/", "/media/"))]
        base = mounts[0] if mounts else "/srv"
    path = ask_path(app, f"{base.rstrip('/')}/{name.lower().replace(' ', '_')}")
    if path is None:
        return
    comment = ui.inputbox("Beschreibung (optional):", "", title="Neuer Share")
    if comment is None:
        return
    share = Share(name=name, path=path, comment=comment)
    if not ask_type(app, share):
        return
    if not app.cfg.users:
        if not share.guest:
            ui.msgbox("Es gibt noch keine Samba-Benutzer.\n\nDer Share wird angelegt; "
                      "Rechte vergibst du, sobald Benutzer existieren (Menü 2).")
    else:
        access = edit_access(app, share)
        if access is None:
            return
        share.access = access
    app.cfg.shares.append(share)
    if app.commit():
        prepare_dir(app, share)
        ui.msgbox(f"Share [{share.name}] ist eingerichtet.\n\n"
                  f"Unter Windows: \\\\{app.cfg.globals.netbios_name or '<pi-name>'}\\{share.name}")


def edit(app, name: str) -> None:
    ui = app.ui
    last = None
    while True:
        share = app.cfg.find_share(name)
        if share is None:
            return
        items = [
            ("Rechte", f"{len(share.access)} Berechtigte"),
            ("Typ", "öffentlich" if share.guest else "privat"),
            ("Beschreibung", share.comment or "(leer)"),
            ("Pfad", share.path),
            ("Name", share.name),
            ("Sichtbarkeit", "im Explorer sichtbar" if share.browseable else "versteckt"),
            ("Zusatzoptionen", f"{len(share.extra)} eigene Option(en)" if share.extra
             else "eigene Optionen (option = wert)"),
            ("Ordnerrechte", "Rechte des Ordners neu setzen"),
            ("Löschen", "Freigabe entfernen (Daten bleiben erhalten)"),
        ]
        choice = ui.menu(f"Share [{share.name}]  {share.path}\n"
                         "Rechte, Typ, Pfad und weitere Eigenschaften ändern.",
                         items, default=last, title="Share bearbeiten", help=HELP.SHARE_EDIT)
        if choice is None:
            return
        last = choice

        if choice == "Rechte":
            access = edit_access(app, share)
            if access is not None and access != share.access:
                share.access = access
                app.commit()
        elif choice == "Typ":
            was_guest = share.guest
            if ask_type(app, share):
                if app.commit() and share.guest != was_guest and os.path.isdir(share.path):
                    app.run_cmd(app.system.prepare_dir, share.path, share.guest)
        elif choice == "Beschreibung":
            text = ui.inputbox("Beschreibung:", share.comment)
            if text is not None and text != share.comment:
                share.comment = text
                app.commit()
        elif choice == "Pfad":
            path = ask_path(app, share.path)
            if path is not None and path != share.path:
                share.path = path
                if app.commit():
                    prepare_dir(app, share)
        elif choice == "Name":
            new = ui.ask_valid("Neuer Name:",
                               lambda n: validate.share_name(n, app.cfg, current=share.name),
                               share.name)
            if new is not None and new != share.name:
                share.name = new
                if app.commit():
                    name = new
        elif choice == "Sichtbarkeit":
            visible = ui.radiolist(
                "Soll der Share im Windows-Explorer sichtbar sein?\n"
                "(Versteckte Shares sind nur über \\\\pi\\name erreichbar.)",
                [("sichtbar", "im Explorer anzeigen", share.browseable),
                 ("versteckt", "nicht anzeigen", not share.browseable)])
            if visible is not None and (visible == "sichtbar") != share.browseable:
                share.browseable = visible == "sichtbar"
                app.commit()
        elif choice == "Zusatzoptionen":
            managed = {line.split("=", 1)[0].strip()
                       for line in render_share(Share(share.name, share.path))[1:] if "=" in line}
            managed |= {"valid users", "write list", "read list", "guest ok", "comment"}
            new = edit_options(app, share.extra, f"Optionen für [{share.name}]", managed)
            if new is not None and new != share.extra:
                share.extra = new
                app.commit()
        elif choice == "Ordnerrechte":
            prepare_dir(app, share)
        elif choice == "Löschen":
            if ui.yesno(f"Freigabe [{share.name}] wirklich entfernen?\n\n"
                        f"Der Ordner {share.path} und alle Dateien darin bleiben erhalten.",
                        default_no=True):
                app.cfg.shares = [s for s in app.cfg.shares if s is not share]
                app.commit()
                return
