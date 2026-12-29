# SPDX-License-Identifier: GPL-3.0-or-later
"""Menü 1: Shares."""
from __future__ import annotations

from ..i18n import _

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
        items.append((NEW, _("Neuen Share anlegen")))
        choice = app.ui.menu(_("Shares sind freigegebene Ordner, die unter Windows als\n"
                             "\\\\<server>\\<share> erscheinen. Share wählen = bearbeiten."),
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
        path = app.ui.ask_valid(_("Pfad des Ordners auf dem Server:"), validate.share_path, init)
        if path is None:
            return None
        path = validate.normalize_path(path)
        if on_root_fs(app, path) and not app.ui.yesno(
                _("{path} liegt auf der Systemplatte.\n"
                  "\n"
                  "Für Daten wird eine USB-Platte/SSD empfohlen, z. B. unter /srv oder /mnt.\n"
                  "\n"
                  "Trotzdem verwenden?").format(path=path), default_no=True):
            init = path
            continue
        return path


def ask_type(app, share: Share) -> bool:
    """Fragt privat/öffentlich. False = abgebrochen."""
    current = "oeffentlich-rw" if share.guest and share.guest_write else \
        "oeffentlich" if share.guest else _("privat")
    choice = app.ui.radiolist(
        _("Wer darf auf den Share zugreifen?"),
        [(_("privat"), _("Nur berechtigte Benutzer mit Passwort"), current == _("privat")),
         ("oeffentlich", _("Gäste ohne Passwort dürfen lesen"), current == "oeffentlich"),
         ("oeffentlich-rw", _("Gäste ohne Passwort dürfen lesen + schreiben"),
          current == "oeffentlich-rw")],
        title=_("Typ"))
    if choice is None:
        return False
    share.guest = choice != _("privat")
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
        head = (_("Rechte für [{name}] - Eintrag wählen, um seine Stufe\n"
                  "zu ändern (kein Zugriff / lesen / lesen + schreiben).").format(name=share.name))
        if share.guest:
            head += (_("\nGäste: ") + (_("lesen + schreiben") if share.guest_write else _("lesen")))
        items = [(principal_tag(p), f"{principal_label(p):<28} {LEVEL_LABEL[access.get(p)]}")
                 for p in principals]
        items.append((done, _(">> Rechte speichern")))
        choice = app.ui.menu(head, items, default=last, cancel=_("Abbrechen"), title=_("Rechte"),
                             help=HELP.ACCESS)
        if choice is None:
            return None
        if choice == done:
            return access
        last = choice
        principal = tag_principal(choice)
        current = access.get(principal)
        level = app.ui.radiolist(
            _("Zugriff für {principal_label} auf [{name}]:").format(principal_label=principal_label(principal), name=share.name),
            [("none", LEVEL_LABEL[None], current is None)]
            + [(lvl, LEVEL_LABEL[lvl], current == lvl) for lvl in LEVELS],
            title=_("Rechte"))
        if level is None:
            continue
        if level == "none":
            access.pop(principal, None)
        else:
            access[principal] = level


def prepare_dir(app, share: Share, ask_recursive: bool = True) -> None:
    """Ordner anlegen bzw. Rechte setzen (SPEC 4.3)."""
    if app.cfg.in_backup(share.path):
        app.ui.msgbox(_("{path} gehört zu einer Datensicherung. Die Rechte bleiben unverändert, der Share ist nur lesbar.").format(path=share.path))
        return
    path = share.path
    if not os.path.isdir(path):
        if not app.ui.yesno(_("Der Ordner {path} existiert nicht.\n"
                              "\n"
                              "Jetzt anlegen?").format(path=path)):
            app.ui.msgbox(_("Hinweis: Solange {path} fehlt, ist der Share nicht nutzbar.").format(path=path))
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
                _("{path} enthält bereits Dateien.\n"
                  "\n"
                  "Rechte aller enthaltenen Dateien und Ordner anpassen, damit die berechtigten Benutzer darauf zugreifen können?\n"
                  "(Gruppe smbdata, Gruppe darf lesen/schreiben)").format(path=path))
    app.run_cmd(app.system.prepare_dir, path, share.guest, recursive)


# ---------------------------------------------------------------------------
def create(app, base: str | None = None) -> None:
    ui = app.ui
    name = ui.ask_valid(_("Name des neuen Shares\n(so erscheint er unter Windows, z. B. \\\\server\\daten):"),
                        lambda n: validate.share_name(n, app.cfg), title=_("Neuer Share"))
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
    comment = ui.inputbox(_("Beschreibung (optional):"), "", title=_("Neuer Share"))
    if comment is None:
        return
    share = Share(name=name, path=path, comment=comment)
    if not ask_type(app, share):
        return
    if not app.cfg.users:
        if not share.guest:
            ui.msgbox(_("Es gibt noch keine Samba-Benutzer.\n\nDer Share wird angelegt; "
                      "Rechte vergibst du, sobald Benutzer existieren (Menü 2)."))
    else:
        access = edit_access(app, share)
        if access is None:
            return
        share.access = access
    app.cfg.shares.append(share)
    if app.commit():
        prepare_dir(app, share)
        ui.msgbox(_("Share [{name}] ist eingerichtet.\n"
                    "\n"
                    "Unter Windows: \\\\{value}\\{name}").format(name=share.name, value=app.cfg.globals.netbios_name or '<server>'))


def edit(app, name: str) -> None:
    ui = app.ui
    last = None
    while True:
        share = app.cfg.find_share(name)
        if share is None:
            return
        items = [
            (_("Rechte"), _("{n} Berechtigte").format(n=len(share.access))),
            (_("Typ"), _("öffentlich") if share.guest else _("privat")),
            (_("Beschreibung"), share.comment or _("(leer)")),
            (_("Pfad"), share.path),
            (_("Name"), share.name),
            (_("Sichtbarkeit"), _("im Explorer sichtbar") if share.browseable else "versteckt"),
            (_("Zusatzoptionen"), _("{n_extra} eigene Option(en)").format(n_extra=len(share.extra)) if share.extra
             else _("eigene Optionen (option = wert)")),
            (_("Ordnerrechte"), _("Rechte des Ordners neu setzen")),
            (_("Löschen"), _("Freigabe entfernen (Daten bleiben erhalten)")),
        ]
        choice = ui.menu(_("Share [{name}]  {path}\n"
                           "Rechte, Typ, Pfad und weitere Eigenschaften ändern.").format(name=share.name, path=share.path),
                         items, default=last, title=_("Share bearbeiten"), help=HELP.SHARE_EDIT)
        if choice is None:
            return
        last = choice

        if choice == _("Rechte"):
            access = edit_access(app, share)
            if access is not None and access != share.access:
                share.access = access
                app.commit()
        elif choice == _("Typ"):
            was_guest = share.guest
            if ask_type(app, share):
                if (app.commit() and share.guest != was_guest and os.path.isdir(share.path)
                        and not app.cfg.in_backup(share.path)):
                    app.run_cmd(app.system.prepare_dir, share.path, share.guest)
        elif choice == _("Beschreibung"):
            text = ui.inputbox(_("Beschreibung:"), share.comment)
            if text is not None and text != share.comment:
                share.comment = text
                app.commit()
        elif choice == _("Pfad"):
            path = ask_path(app, share.path)
            if path is not None and path != share.path:
                share.path = path
                if app.commit():
                    prepare_dir(app, share)
        elif choice == _("Name"):
            new = ui.ask_valid(_("Neuer Name:"),
                               lambda n: validate.share_name(n, app.cfg, current=share.name),
                               share.name)
            if new is not None and new != share.name:
                share.name = new
                if app.commit():
                    name = new
        elif choice == _("Sichtbarkeit"):
            visible = ui.radiolist(
                _("Soll der Share im Windows-Explorer sichtbar sein?\n"
                "(Versteckte Shares sind nur über \\\\server\\name erreichbar.)"),
                [("sichtbar", _("im Explorer anzeigen"), share.browseable),
                 ("versteckt", _("nicht anzeigen"), not share.browseable)])
            if visible is not None and (visible == "sichtbar") != share.browseable:
                share.browseable = visible == "sichtbar"
                app.commit()
        elif choice == _("Zusatzoptionen"):
            managed = {line.split("=", 1)[0].strip()
                       for line in render_share(Share(share.name, share.path))[1:] if "=" in line}
            managed |= {"valid users", "write list", "read list", "guest ok", "comment"}
            new = edit_options(app, share.extra, _("Optionen für [{name}]").format(name=share.name), managed)
            if new is not None and new != share.extra:
                share.extra = new
                app.commit()
        elif choice == _("Ordnerrechte"):
            prepare_dir(app, share)
        elif choice == _("Löschen"):
            if ui.yesno(_("Freigabe [{name}] wirklich entfernen?\n"
                          "\n"
                          "Der Ordner {path} und alle Dateien darin bleiben erhalten.").format(name=share.name, path=share.path),
                        default_no=True):
                app.cfg.shares = [s for s in app.cfg.shares if s is not share]
                app.commit()
                return
