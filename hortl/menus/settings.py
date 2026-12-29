# SPDX-License-Identifier: GPL-3.0-or-later
"""Menü 4 (Global) und 5 (Windows-Sichtbarkeit)."""
from __future__ import annotations

from ..i18n import _

from .. import help as HELP
from .. import validate
from ..model import ENCRYPTION, LOG_LEVELS, MIN_PROTOCOLS, SIGNING
from ..net import home_networks, interface_names
from ..render import global_options
from ..system import WSDD_PACKAGES
from .common import edit_options

RESTART_NOTE = (_("Samba wird dafür neu gestartet; verbundene Rechner werden kurz getrennt.\n\n"
                "Fortfahren?"))

PROTOCOL_LABEL = {
    "SMB2": _("SMB2   Windows 7 und neuer (Standard)"),
    "SMB3": "SMB3   Windows 8 / macOS / Linux",
    "SMB3_11": _("SMB3.1.1  nur Windows 10/11, aktuelle macOS"),
}
ENCRYPTION_LABEL = {
    "default": _("Standard - Client entscheidet"),
    "desired": _("Bevorzugt - verschlüsseln, wenn der Client kann"),
    "required": _("Erzwungen - nur verschlüsselte SMB3-Verbindungen"),
}
SIGNING_LABEL = {
    "default": _("Standard - Client entscheidet"),
    "mandatory": _("Erzwungen - schützt vor Manipulation"),
}
LOG_LABEL = {
    0: _("0  nur Fehler (Standard)"),
    1: _("1  wichtige Ereignisse"),
    2: _("2  ausführlicher"),
    3: _("3  sehr ausführlich (zur Fehlersuche)"),
}


def _onoff(flag: bool) -> str:
    return _("an") if flag else _("aus")


def _pick(app, text: str, labels: dict, current, title=None):
    """Radiolist über ein {wert: beschriftung}-Dict. Liefert den Wert oder None."""
    tags = {str(v): v for v in labels}
    choice = app.ui.radiolist(text, [(str(v), lbl, v == current) for v, lbl in labels.items()],
                              title=title)
    return tags.get(choice) if choice is not None else None


def _toggle(app, text: str, current: bool, title=None):
    return _pick(app, text, {True: _("an"), False: _("aus")}, current, title)


def global_menu(app) -> None:
    sections = [
        (_("Name"), _("Workgroup, Servername, Beschreibung"), name_menu),
        (_("Netzwerk"), _("NetBIOS, Schnittstellen, erlaubte Rechner"), network_menu),
        (_("Sicherheit"), _("Mindestprotokoll, Verschlüsselung, Signierung"), security_menu),
        (_("Kompatibilität"), _("macOS-Optimierung, Systemdateien blockieren"), compat_menu),
        (_("Protokoll"), _("Log-Level, Anmeldungen protokollieren"), logging_menu),
        (_("Weitere"), _("Eigene [global]-Optionen (option = wert)"), extra_menu),
    ]
    actions = {tag: func for tag, _x, func in sections}
    last = None
    while True:
        choice = app.ui.menu(_("Einstellungen, die für den ganzen Samba-Server gelten\n"
                             "(nicht für einzelne Shares)."), [(t, d) for t, d, _x in sections],
                             default=last, title="Global", help=HELP.GLOBAL)
        if choice is None:
            return
        last = choice
        actions[choice](app)


# ---------------------------------------------------------------------------
def name_menu(app) -> None:
    ui = app.ui
    last = None
    while True:
        g = app.cfg.globals
        items = [
            (_("Workgroup"), g.workgroup),
            (_("Servername"), g.netbios_name or _("(Hostname des Servers)")),
            (_("Beschreibung"), g.server_string),
        ]
        choice = ui.menu(_("Name des Servers: so erscheint er im Windows-Netzwerk."),
                         items, default=last, title=_("Global - Name"), help=HELP.GLOBAL_NAME)
        if choice is None:
            return
        last = choice
        if choice == _("Workgroup"):
            value = ui.ask_valid(_("Arbeitsgruppe (Windows-Standard: WORKGROUP):"),
                                 validate.workgroup, g.workgroup)
            if value is not None and value != g.workgroup:
                g.workgroup = value
                app.commit(restart_nmbd=True)
        elif choice == _("Servername"):
            value = ui.ask_valid(_("Servername unter Windows (max. 15 Zeichen).\n"
                                 "Leer lassen = Hostname des Servers verwenden:"),
                                 validate.netbios_name, g.netbios_name)
            if value is not None and value != g.netbios_name:
                g.netbios_name = value
                app.commit(restart_nmbd=True)
        elif choice == _("Beschreibung"):
            value = ui.ask_valid(_("Serverbeschreibung (%h = Hostname):"),
                                 validate.server_string, g.server_string)
            if value is not None and value != g.server_string:
                g.server_string = value
                app.commit()


# ---------------------------------------------------------------------------
def network_menu(app) -> None:
    ui = app.ui
    last = None
    while True:
        g = app.cfg.globals
        items = [
            ("NetBIOS", _("aus (nur Port 445)") if g.disable_netbios else _("an (Standard)")),
            (_("Schnittstellen"), " ".join(g.interfaces) or _("alle")),
            (_("Zugriff"), " ".join(g.hosts_allow) or _("alle Rechner")),
        ]
        choice = ui.menu(_("Netzwerk: worüber und von welchen Rechnern Samba\n"
                         "erreichbar ist."), items, default=last, title=_("Global - Netzwerk"),
                         help=HELP.GLOBAL_NETWORK)
        if choice is None:
            return
        last = choice
        if choice == "NetBIOS":
            netbios(app)
        elif choice == _("Schnittstellen"):
            interfaces(app)
        elif choice == _("Zugriff"):
            hosts_allow(app)


def netbios(app) -> None:
    g = app.cfg.globals
    value = _pick(app,
                  _("NetBIOS ist das alte Namens- und Suchprotokoll (Dienst nmbd, Ports 137-139).\n"
                  "Aktuelle Windows-Versionen brauchen es nicht; die Sichtbarkeit unter\n"
                  "'Netzwerk' übernimmt wsdd (Menü 5). Ausschalten reduziert die Angriffsfläche."),
                  {False: _("an  - Standard, auch für sehr alte Geräte"),
                   True: _("aus - nur SMB über Port 445 (empfohlen)")},
                  g.disable_netbios, title="NetBIOS")
    if value is None or value == g.disable_netbios or not app.ui.yesno(RESTART_NOTE):
        return
    g.disable_netbios = value
    if not app.commit(restart=True):
        return
    if value:
        app.run_cmd(app.system.disable_service, "nmbd")
        if not any(app.system.package_installed(p) for p in WSDD_PACKAGES):
            app.ui.msgbox(_("NetBIOS ist aus.\n\nDamit der Server trotzdem im Explorer unter "
                          "'Netzwerk' erscheint, installiere wsdd (Menü 5 Windows)."))
    else:
        app.run_cmd(app.system.enable_service, "nmbd")


def interfaces(app) -> None:
    g = app.cfg.globals
    addrs = app.system.network_addresses()
    names = interface_names(addrs) + [i for i in g.interfaces if i not in interface_names(addrs)]
    if not names:
        app.ui.msgbox(_("Keine Netzwerkschnittstellen gefunden."))
        return
    items = [(n, " ".join(c for i, c in addrs if i == n) or _("(keine Adresse)"), n in g.interfaces)
             for n in names]
    chosen = app.ui.checklist(
        _("Auf welchen Schnittstellen soll Samba erreichbar sein?\n"
        "Nichts ankreuzen = alle Schnittstellen (Standard).\n"
        "Beispiel: nur eth0 ankreuzen, damit Samba nicht über WLAN/VPN erreichbar ist."),
        items, title=_("Schnittstellen"))
    if chosen is None or chosen == g.interfaces or not app.ui.yesno(RESTART_NOTE):
        return
    g.interfaces = chosen
    app.commit(restart=True)


def hosts_allow(app) -> None:
    g = app.cfg.globals
    nets = home_networks(app.system.network_addresses())
    current = _("alle") if not g.hosts_allow else "heimnetz" if g.hosts_allow == nets else "eigene"
    choice = app.ui.radiolist(
        _("Welche Rechner dürfen sich mit Samba verbinden?\n"
        "(Der Server selbst ist immer erlaubt.)"),
        [(_("alle"), _("Alle Rechner (keine Einschränkung)"), current == _("alle")),
         ("heimnetz", _("Nur Heimnetz: ") + (" ".join(nets) or _("(nicht erkannt)")),
          current == "heimnetz"),
         ("eigene", _("Eigene Liste von Adressen/Netzen"), current == "eigene")],
        title=_("Zugriff"))
    if choice is None:
        return
    if choice == _("alle"):
        new = []
    elif choice == "heimnetz":
        if not nets:
            app.ui.msgbox(_("Es konnte kein Heimnetz erkannt werden. Bitte 'Eigene Liste' verwenden."))
            return
        new = nets
        app.ui.msgbox(_("Erlaubt werden: ") + " ".join(nets) + _("\n\nÖffentliche IPv6-Adressen "
                      "sind nicht enthalten (der Provider wechselt sie). Verbindet sich ein "
                      "Windows-Rechner darüber, ergänze sein Netz über 'Eigene Liste'."))
    else:
        text = app.ui.ask_valid(_("Erlaubte Adressen/Netze, durch Leerzeichen getrennt:\n"
                                "z. B. 192.168.178.0/24 fe80::/10"),
                                validate.hosts_list, " ".join(g.hosts_allow or nets))
        if text is None:
            return
        new = text.replace(",", " ").split()
    if new != g.hosts_allow:
        g.hosts_allow = new
        app.commit()


# ---------------------------------------------------------------------------
def security_menu(app) -> None:
    ui = app.ui
    last = None
    while True:
        g = app.cfg.globals
        items = [
            (_("Mindestprotokoll"), PROTOCOL_LABEL[g.min_protocol].split("  ")[0]),
            (_("Verschlüsselung"), ENCRYPTION_LABEL[g.encryption].split(" - ")[0]),
            (_("Signierung"), SIGNING_LABEL[g.signing].split(" - ")[0]),
        ]
        choice = ui.menu(_("Sicherheit: Mindestversion und Schutz der Verbindungen.\n"
                         "(SMB1 ist immer abgeschaltet.)"), items, default=last,
                         title=_("Global - Sicherheit"), help=HELP.GLOBAL_SECURITY)
        if choice is None:
            return
        last = choice
        if choice == _("Mindestprotokoll"):
            value = _pick(app, _("Älteste erlaubte SMB-Version.\nÄltere Geräte "
                          "(Mediaplayer, Drucker/Scanner) können dann ggf. nicht mehr zugreifen."),
                          {p: PROTOCOL_LABEL[p] for p in MIN_PROTOCOLS}, g.min_protocol)
            if value is not None and value != g.min_protocol:
                g.min_protocol = value
                app.commit()
        elif choice == _("Verschlüsselung"):
            value = _pick(app, _("Verschlüsselung der Datenübertragung (SMB3).\n"
                          "Achtung: kostet spürbar Leistung, vor allem auf kleinen Geräten (z. B. Raspberry Pi 4 und älter)."),
                          {e: ENCRYPTION_LABEL[e] for e in ENCRYPTION}, g.encryption)
            if value is not None and value != g.encryption:
                g.encryption = value
                app.commit()
        elif choice == _("Signierung"):
            value = _pick(app, _("Signierung schützt vor manipulierten Datenpaketen.\n"
                          "Kostet etwas Leistung; Windows 11 signiert ohnehin."),
                          {s: SIGNING_LABEL[s] for s in SIGNING}, g.signing)
            if value is not None and value != g.signing:
                g.signing = value
                app.commit()


# ---------------------------------------------------------------------------
def compat_menu(app) -> None:
    ui = app.ui
    last = None
    while True:
        g = app.cfg.globals
        items = [
            ("macOS", _onoff(g.macos) + _("  - Optimierung für Mac-Rechner")),
            (_("Systemdateien"), _onoff(g.veto_junk) + _("  - ._*, .DS_Store, Thumbs.db blockieren")),
        ]
        choice = ui.menu(_("Kompatibilität: Anpassungen für Mac- und Windows-Rechner."),
                         items, default=last, title=_("Global - Kompatibilität"),
                         help=HELP.GLOBAL_COMPAT)
        if choice is None:
            return
        last = choice
        if choice == "macOS":
            value = _toggle(app, _("macOS-Optimierung (vfs_fruit):\n"
                            "Schnellere Ordneransichten, korrekte Mac-Metadaten, Finder-Symbol.\n"
                            "Benötigt ein Dateisystem mit erweiterten Attributen (z. B. ext4, "
                            "nicht exFAT/NTFS)."), g.macos)
            if value is None or value == g.macos:
                continue
            if value and not _ensure_fruit(app):
                continue
            g.macos = value
            app.commit(restart=True)
        elif choice == _("Systemdateien"):
            value = _toggle(app, _("Versteckte Hilfsdateien von macOS (._*, .DS_Store) und Windows "
                            "(Thumbs.db) auf den Shares verhindern?\n"
                            "Bereits vorhandene Dateien dieser Art werden nicht gelöscht."),
                            g.veto_junk)
            if value is not None and value != g.veto_junk:
                g.veto_junk = value
                app.commit()


def _ensure_fruit(app) -> bool:
    if app.system.vfs_module_present("fruit"):
        return True
    pkg = "samba-vfs-modules"
    if app.system.package_available(pkg):
        if app.ui.yesno(_("Das Samba-Modul 'fruit' fehlt. Es ist im Paket '{pkg}' enthalten.\n"
                          "\n"
                          "Jetzt installieren?").format(pkg=pkg)):
            return app.run_cmd(app.system.apt_install, pkg)
        return False
    return app.ui.yesno(_("Das Samba-Modul 'fruit' wurde nicht gefunden.\n\n"
                        "Trotzdem aktivieren?"), default_no=True)


# ---------------------------------------------------------------------------
def logging_menu(app) -> None:
    ui = app.ui
    last = None
    while True:
        g = app.cfg.globals
        items = [
            ("Log-Level", LOG_LABEL.get(g.log_level, str(g.log_level))),
            (_("Anmeldungen"), _onoff(g.auth_log) + _("  - erfolgreiche/fehlgeschlagene protokollieren")),
            (_("Anzeigen"), _("Protokollierte Anmeldungen anzeigen")),
        ]
        choice = ui.menu(_("Protokoll: was Samba aufzeichnet (/var/log/samba/)."),
                         items, default=last, title=_("Global - Protokoll"),
                         help=HELP.GLOBAL_LOGGING)
        if choice is None:
            return
        last = choice
        if choice == "Log-Level":
            value = _pick(app, _("Wie ausführlich soll Samba protokollieren?"),
                          {lvl: LOG_LABEL[lvl] for lvl in LOG_LEVELS}, g.log_level)
            if value is not None and value != g.log_level:
                g.log_level = value
                app.commit()
        elif choice == _("Anmeldungen"):
            value = _toggle(app, _("Jede Anmeldung (Benutzer, Ergebnis, Rechner) protokollieren?\n"
                            "So erkennst du z. B. falsche Passwörter oder fremde Zugriffsversuche."),
                            g.auth_log)
            if value is not None and value != g.auth_log:
                g.auth_log = value
                app.commit()
        elif choice == _("Anzeigen"):
            show_auth_log(app)


def show_auth_log(app) -> None:
    if not app.cfg.globals.auth_log:
        app.ui.msgbox(_("Das Protokollieren von Anmeldungen ist ausgeschaltet.\n"
                      "Einschalten unter: 4 Global -> Protokoll -> Anmeldungen."))
        return
    lines = app.system.auth_log()
    app.ui.textbox(_("Zeitpunkt                   Ergebnis         Benutzer         Rechner\n")
                   + "\n".join(lines or [_("(noch keine Anmeldungen protokolliert)")]),
                   title=_("Anmeldungen"))


# ---------------------------------------------------------------------------
def extra_menu(app) -> None:
    g = app.cfg.globals
    managed = {key for key, _x in global_options(app.cfg)}
    new = edit_options(app, g.extra, _("Eigene [global]-Optionen"), managed)
    if new is None or new == g.extra:
        return
    g.extra = new
    restart = app.ui.yesno(_("Samba neu starten, damit alle Optionen sicher wirken?\n"
                           "(Verbundene Rechner werden kurz getrennt.)\n\n"
                           "Nein = nur neu laden."), default_no=True)
    app.commit(restart=restart)


# ---------------------------------------------------------------------------
def _installed_wsdd(app):
    return next((p for p in WSDD_PACKAGES if app.system.package_installed(p)), None)


def wsdd_menu(app) -> None:
    ui = app.ui
    pkg = _installed_wsdd(app)
    if pkg:
        if app.system.service_active(pkg):
            ui.msgbox(_("{pkg} ist installiert und aktiv.\n"
                        "\n"
                        "Der Server erscheint im Windows-Explorer unter 'Netzwerk'.\n"
                        "(Es kann nach dem Start einige Minuten dauern.)").format(pkg=pkg), title="Windows")
            return
        if ui.yesno(_("{pkg} ist installiert, läuft aber nicht.\n"
                      "\n"
                      "Jetzt aktivieren und starten?").format(pkg=pkg)):
            if app.run_cmd(app.system.enable_service, pkg):
                ui.msgbox(_("{pkg} läuft. Der Server erscheint gleich unter 'Netzwerk'.").format(pkg=pkg))
        return

    candidate = next((p for p in WSDD_PACKAGES if app.system.package_available(p)), None)
    if candidate is None:
        ui.msgbox(_("Weder wsdd2 noch wsdd sind in den Paketquellen verfügbar.\n"
                  "Ggf. vorher 'sudo apt update' ausführen.\n\n"
                  "Ohne wsdd ist der Server unter Windows weiterhin über \\\\<server>\\<share> "
                  "erreichbar, erscheint aber nicht unter 'Netzwerk'."), title="Windows")
        return
    if not ui.yesno(_("Damit der Server im Windows-Explorer unter 'Netzwerk' erscheint, wird der Dienst '{candidate}' benötigt.\n"
                      "\n"
                      "Jetzt installieren?").format(candidate=candidate),
                    title="Windows"):
        return
    ui.msgbox(_("{candidate} wird installiert. Das kann einen Moment dauern …").format(candidate=candidate))
    if app.run_cmd(app.system.apt_install, candidate) and \
            app.run_cmd(app.system.enable_service, candidate):
        ui.msgbox(_("{candidate} ist installiert und läuft.\n"
                    "Der Server erscheint gleich unter 'Netzwerk'.").format(candidate=candidate), title="Windows")
