"""Menü 4 (Global) und 5 (Windows-Sichtbarkeit)."""
from __future__ import annotations

from .. import help as HELP
from .. import validate
from ..model import ENCRYPTION, LOG_LEVELS, MIN_PROTOCOLS, SIGNING
from ..net import home_networks, interface_names
from ..render import global_options
from ..system import WSDD_PACKAGES
from .common import edit_options

RESTART_NOTE = ("Samba wird dafür neu gestartet; verbundene Rechner werden kurz getrennt.\n\n"
                "Fortfahren?")

PROTOCOL_LABEL = {
    "SMB2": "SMB2   Windows 7 und neuer (Standard)",
    "SMB3": "SMB3   Windows 8 / macOS / Linux",
    "SMB3_11": "SMB3.1.1  nur Windows 10/11, aktuelle macOS",
}
ENCRYPTION_LABEL = {
    "default": "Standard - Client entscheidet",
    "desired": "Bevorzugt - verschlüsseln, wenn der Client kann",
    "required": "Erzwungen - nur verschlüsselte SMB3-Verbindungen",
}
SIGNING_LABEL = {
    "default": "Standard - Client entscheidet",
    "mandatory": "Erzwungen - schützt vor Manipulation",
}
LOG_LABEL = {
    0: "0  nur Fehler (Standard)",
    1: "1  wichtige Ereignisse",
    2: "2  ausführlicher",
    3: "3  sehr ausführlich (zur Fehlersuche)",
}


def _onoff(flag: bool) -> str:
    return "an" if flag else "aus"


def _pick(app, text: str, labels: dict, current, title=None):
    """Radiolist über ein {wert: beschriftung}-Dict. Liefert den Wert oder None."""
    tags = {str(v): v for v in labels}
    choice = app.ui.radiolist(text, [(str(v), lbl, v == current) for v, lbl in labels.items()],
                              title=title)
    return tags.get(choice) if choice is not None else None


def _toggle(app, text: str, current: bool, title=None):
    return _pick(app, text, {True: "an", False: "aus"}, current, title)


def global_menu(app) -> None:
    sections = [
        ("Name", "Workgroup, Servername, Beschreibung", name_menu),
        ("Netzwerk", "NetBIOS, Schnittstellen, erlaubte Rechner", network_menu),
        ("Sicherheit", "Mindestprotokoll, Verschlüsselung, Signierung", security_menu),
        ("Kompatibilität", "macOS-Optimierung, Systemdateien blockieren", compat_menu),
        ("Protokoll", "Log-Level, Anmeldungen protokollieren", logging_menu),
        ("Weitere", "Eigene [global]-Optionen (option = wert)", extra_menu),
    ]
    actions = {tag: func for tag, _, func in sections}
    last = None
    while True:
        choice = app.ui.menu("Einstellungen, die für den ganzen Samba-Server gelten\n"
                             "(nicht für einzelne Shares).", [(t, d) for t, d, _ in sections],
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
            ("Workgroup", g.workgroup),
            ("Servername", g.netbios_name or "(Hostname des Pi)"),
            ("Beschreibung", g.server_string),
        ]
        choice = ui.menu("Name des Servers: so erscheint der Pi im Windows-Netzwerk.",
                         items, default=last, title="Global - Name", help=HELP.GLOBAL_NAME)
        if choice is None:
            return
        last = choice
        if choice == "Workgroup":
            value = ui.ask_valid("Arbeitsgruppe (Windows-Standard: WORKGROUP):",
                                 validate.workgroup, g.workgroup)
            if value is not None and value != g.workgroup:
                g.workgroup = value
                app.commit(restart_nmbd=True)
        elif choice == "Servername":
            value = ui.ask_valid("Servername unter Windows (max. 15 Zeichen).\n"
                                 "Leer lassen = Hostname des Pi verwenden:",
                                 validate.netbios_name, g.netbios_name)
            if value is not None and value != g.netbios_name:
                g.netbios_name = value
                app.commit(restart_nmbd=True)
        elif choice == "Beschreibung":
            value = ui.ask_valid("Serverbeschreibung (%h = Hostname):",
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
            ("NetBIOS", "aus (nur Port 445)" if g.disable_netbios else "an (Standard)"),
            ("Schnittstellen", " ".join(g.interfaces) or "alle"),
            ("Zugriff", " ".join(g.hosts_allow) or "alle Rechner"),
        ]
        choice = ui.menu("Netzwerk: worüber und von welchen Rechnern Samba\n"
                         "erreichbar ist.", items, default=last, title="Global - Netzwerk",
                         help=HELP.GLOBAL_NETWORK)
        if choice is None:
            return
        last = choice
        if choice == "NetBIOS":
            netbios(app)
        elif choice == "Schnittstellen":
            interfaces(app)
        elif choice == "Zugriff":
            hosts_allow(app)


def netbios(app) -> None:
    g = app.cfg.globals
    value = _pick(app,
                  "NetBIOS ist das alte Namens- und Suchprotokoll (Dienst nmbd, Ports 137-139).\n"
                  "Aktuelle Windows-Versionen brauchen es nicht; die Sichtbarkeit unter\n"
                  "'Netzwerk' übernimmt wsdd (Menü 5). Ausschalten reduziert die Angriffsfläche.",
                  {False: "an  - Standard, auch für sehr alte Geräte",
                   True: "aus - nur SMB über Port 445 (empfohlen)"},
                  g.disable_netbios, title="NetBIOS")
    if value is None or value == g.disable_netbios or not app.ui.yesno(RESTART_NOTE):
        return
    g.disable_netbios = value
    if not app.commit(restart=True):
        return
    if value:
        app.run_cmd(app.system.disable_service, "nmbd")
        if not any(app.system.package_installed(p) for p in WSDD_PACKAGES):
            app.ui.msgbox("NetBIOS ist aus.\n\nDamit der Pi trotzdem im Explorer unter "
                          "'Netzwerk' erscheint, installiere wsdd (Menü 5 Windows).")
    else:
        app.run_cmd(app.system.enable_service, "nmbd")


def interfaces(app) -> None:
    g = app.cfg.globals
    addrs = app.system.network_addresses()
    names = interface_names(addrs) + [i for i in g.interfaces if i not in interface_names(addrs)]
    if not names:
        app.ui.msgbox("Keine Netzwerkschnittstellen gefunden.")
        return
    items = [(n, " ".join(c for i, c in addrs if i == n) or "(keine Adresse)", n in g.interfaces)
             for n in names]
    chosen = app.ui.checklist(
        "Auf welchen Schnittstellen soll Samba erreichbar sein?\n"
        "Nichts ankreuzen = alle Schnittstellen (Standard).\n"
        "Beispiel: nur eth0 ankreuzen, damit Samba nicht über WLAN/VPN erreichbar ist.",
        items, title="Schnittstellen")
    if chosen is None or chosen == g.interfaces or not app.ui.yesno(RESTART_NOTE):
        return
    g.interfaces = chosen
    app.commit(restart=True)


def hosts_allow(app) -> None:
    g = app.cfg.globals
    nets = home_networks(app.system.network_addresses())
    current = "alle" if not g.hosts_allow else "heimnetz" if g.hosts_allow == nets else "eigene"
    choice = app.ui.radiolist(
        "Welche Rechner dürfen sich mit Samba verbinden?\n"
        "(Der Pi selbst ist immer erlaubt.)",
        [("alle", "Alle Rechner (keine Einschränkung)", current == "alle"),
         ("heimnetz", "Nur Heimnetz: " + (" ".join(nets) or "(nicht erkannt)"),
          current == "heimnetz"),
         ("eigene", "Eigene Liste von Adressen/Netzen", current == "eigene")],
        title="Zugriff")
    if choice is None:
        return
    if choice == "alle":
        new = []
    elif choice == "heimnetz":
        if not nets:
            app.ui.msgbox("Es konnte kein Heimnetz erkannt werden. Bitte 'Eigene Liste' verwenden.")
            return
        new = nets
        app.ui.msgbox("Erlaubt werden: " + " ".join(nets) + "\n\nÖffentliche IPv6-Adressen "
                      "sind nicht enthalten (der Provider wechselt sie). Verbindet sich ein "
                      "Windows-Rechner darüber, ergänze sein Netz über 'Eigene Liste'.")
    else:
        text = app.ui.ask_valid("Erlaubte Adressen/Netze, durch Leerzeichen getrennt:\n"
                                "z. B. 192.168.178.0/24 fe80::/10",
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
            ("Mindestprotokoll", PROTOCOL_LABEL[g.min_protocol].split("  ")[0]),
            ("Verschlüsselung", ENCRYPTION_LABEL[g.encryption].split(" - ")[0]),
            ("Signierung", SIGNING_LABEL[g.signing].split(" - ")[0]),
        ]
        choice = ui.menu("Sicherheit: Mindestversion und Schutz der Verbindungen.\n"
                         "(SMB1 ist immer abgeschaltet.)", items, default=last,
                         title="Global - Sicherheit", help=HELP.GLOBAL_SECURITY)
        if choice is None:
            return
        last = choice
        if choice == "Mindestprotokoll":
            value = _pick(app, "Älteste erlaubte SMB-Version.\nÄltere Geräte "
                          "(Mediaplayer, Drucker/Scanner) können dann ggf. nicht mehr zugreifen.",
                          {p: PROTOCOL_LABEL[p] for p in MIN_PROTOCOLS}, g.min_protocol)
            if value is not None and value != g.min_protocol:
                g.min_protocol = value
                app.commit()
        elif choice == "Verschlüsselung":
            value = _pick(app, "Verschlüsselung der Datenübertragung (SMB3).\n"
                          "Achtung: kostet auf dem Pi spürbar Leistung (v. a. Pi 4 und älter).",
                          {e: ENCRYPTION_LABEL[e] for e in ENCRYPTION}, g.encryption)
            if value is not None and value != g.encryption:
                g.encryption = value
                app.commit()
        elif choice == "Signierung":
            value = _pick(app, "Signierung schützt vor manipulierten Datenpaketen.\n"
                          "Kostet etwas Leistung; Windows 11 signiert ohnehin.",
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
            ("macOS", _onoff(g.macos) + "  - Optimierung für Mac-Rechner"),
            ("Systemdateien", _onoff(g.veto_junk) + "  - ._*, .DS_Store, Thumbs.db blockieren"),
        ]
        choice = ui.menu("Kompatibilität: Anpassungen für Mac- und Windows-Rechner.",
                         items, default=last, title="Global - Kompatibilität",
                         help=HELP.GLOBAL_COMPAT)
        if choice is None:
            return
        last = choice
        if choice == "macOS":
            value = _toggle(app, "macOS-Optimierung (vfs_fruit):\n"
                            "Schnellere Ordneransichten, korrekte Mac-Metadaten, Finder-Symbol.\n"
                            "Benötigt ein Dateisystem mit erweiterten Attributen (z. B. ext4, "
                            "nicht exFAT/NTFS).", g.macos)
            if value is None or value == g.macos:
                continue
            if value and not _ensure_fruit(app):
                continue
            g.macos = value
            app.commit(restart=True)
        elif choice == "Systemdateien":
            value = _toggle(app, "Versteckte Hilfsdateien von macOS (._*, .DS_Store) und Windows "
                            "(Thumbs.db) auf den Shares verhindern?\n"
                            "Bereits vorhandene Dateien dieser Art werden nicht gelöscht.",
                            g.veto_junk)
            if value is not None and value != g.veto_junk:
                g.veto_junk = value
                app.commit()


def _ensure_fruit(app) -> bool:
    if app.system.vfs_module_present("fruit"):
        return True
    pkg = "samba-vfs-modules"
    if app.system.package_available(pkg):
        if app.ui.yesno(f"Das Samba-Modul 'fruit' fehlt. Es ist im Paket '{pkg}' enthalten.\n\n"
                        "Jetzt installieren?"):
            return app.run_cmd(app.system.apt_install, pkg)
        return False
    return app.ui.yesno("Das Samba-Modul 'fruit' wurde nicht gefunden.\n\n"
                        "Trotzdem aktivieren?", default_no=True)


# ---------------------------------------------------------------------------
def logging_menu(app) -> None:
    ui = app.ui
    last = None
    while True:
        g = app.cfg.globals
        items = [
            ("Log-Level", LOG_LABEL.get(g.log_level, str(g.log_level))),
            ("Anmeldungen", _onoff(g.auth_log) + "  - erfolgreiche/fehlgeschlagene protokollieren"),
            ("Anzeigen", "Protokollierte Anmeldungen anzeigen"),
        ]
        choice = ui.menu("Protokoll: was Samba aufzeichnet (/var/log/samba/).",
                         items, default=last, title="Global - Protokoll",
                         help=HELP.GLOBAL_LOGGING)
        if choice is None:
            return
        last = choice
        if choice == "Log-Level":
            value = _pick(app, "Wie ausführlich soll Samba protokollieren?",
                          {lvl: LOG_LABEL[lvl] for lvl in LOG_LEVELS}, g.log_level)
            if value is not None and value != g.log_level:
                g.log_level = value
                app.commit()
        elif choice == "Anmeldungen":
            value = _toggle(app, "Jede Anmeldung (Benutzer, Ergebnis, Rechner) protokollieren?\n"
                            "So erkennst du z. B. falsche Passwörter oder fremde Zugriffsversuche.",
                            g.auth_log)
            if value is not None and value != g.auth_log:
                g.auth_log = value
                app.commit()
        elif choice == "Anzeigen":
            show_auth_log(app)


def show_auth_log(app) -> None:
    if not app.cfg.globals.auth_log:
        app.ui.msgbox("Das Protokollieren von Anmeldungen ist ausgeschaltet.\n"
                      "Einschalten unter: 4 Global -> Protokoll -> Anmeldungen.")
        return
    lines = app.system.auth_log()
    app.ui.textbox("Zeitpunkt                   Ergebnis         Benutzer         Rechner\n"
                   + "\n".join(lines or ["(noch keine Anmeldungen protokolliert)"]),
                   title="Anmeldungen")


# ---------------------------------------------------------------------------
def extra_menu(app) -> None:
    g = app.cfg.globals
    managed = {key for key, _ in global_options(app.cfg)}
    new = edit_options(app, g.extra, "Eigene [global]-Optionen", managed)
    if new is None or new == g.extra:
        return
    g.extra = new
    restart = app.ui.yesno("Samba neu starten, damit alle Optionen sicher wirken?\n"
                           "(Verbundene Rechner werden kurz getrennt.)\n\n"
                           "Nein = nur neu laden.", default_no=True)
    app.commit(restart=restart)


# ---------------------------------------------------------------------------
def _installed_wsdd(app):
    return next((p for p in WSDD_PACKAGES if app.system.package_installed(p)), None)


def wsdd_menu(app) -> None:
    ui = app.ui
    pkg = _installed_wsdd(app)
    if pkg:
        if app.system.service_active(pkg):
            ui.msgbox(f"{pkg} ist installiert und aktiv.\n\n"
                      "Der Pi erscheint im Windows-Explorer unter 'Netzwerk'.\n"
                      "(Es kann nach dem Start einige Minuten dauern.)", title="Windows")
            return
        if ui.yesno(f"{pkg} ist installiert, läuft aber nicht.\n\nJetzt aktivieren und starten?"):
            if app.run_cmd(app.system.enable_service, pkg):
                ui.msgbox(f"{pkg} läuft. Der Pi erscheint gleich unter 'Netzwerk'.")
        return

    candidate = next((p for p in WSDD_PACKAGES if app.system.package_available(p)), None)
    if candidate is None:
        ui.msgbox("Weder wsdd2 noch wsdd sind in den Paketquellen verfügbar.\n"
                  "Ggf. vorher 'sudo apt update' ausführen.\n\n"
                  "Ohne wsdd ist der Pi unter Windows weiterhin über \\\\<pi-name>\\<share> "
                  "erreichbar, erscheint aber nicht unter 'Netzwerk'.", title="Windows")
        return
    if not ui.yesno("Damit der Pi im Windows-Explorer unter 'Netzwerk' erscheint, "
                    f"wird der Dienst '{candidate}' benötigt.\n\nJetzt installieren?",
                    title="Windows"):
        return
    ui.msgbox(f"{candidate} wird installiert. Das kann einen Moment dauern …")
    if app.run_cmd(app.system.apt_install, candidate) and \
            app.run_cmd(app.system.enable_service, candidate):
        ui.msgbox(f"{candidate} ist installiert und läuft.\n"
                  "Der Pi erscheint gleich unter 'Netzwerk'.", title="Windows")
