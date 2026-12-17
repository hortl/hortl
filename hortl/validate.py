# SPDX-License-Identifier: GPL-3.0-or-later
"""Validierungsregeln (SPEC Abschnitt 6).

Jede Funktion liefert None, wenn alles in Ordnung ist, sonst eine
deutschsprachige Fehlermeldung für den Dialog.
"""
from __future__ import annotations

from .i18n import _

import ipaddress
import posixpath
import re

from .model import SMBDATA, Config

RESERVED_SHARES = {"global", "homes", "printers", "print$", "ipc$"}
FORBIDDEN_SHARE_CHARS = set('\\/:*?"<>|[];=,+%')
FORBIDDEN_PATHS = ("/etc", "/boot", "/proc", "/sys", "/dev", "/usr",
                   "/bin", "/sbin", "/lib", "/root", "/run")
NAME_RE = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$")
NETBIOS_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,14}$")
MIN_PASSWORD = 8


def share_name(name: str, cfg: Config, current: str | None = None) -> str | None:
    if not name or not name.strip():
        return _("Bitte einen Namen eingeben.")
    if name != name.strip():
        return _("Der Name darf nicht mit Leerzeichen beginnen oder enden.")
    if len(name) > 80:
        return _("Der Name darf höchstens 80 Zeichen lang sein.")
    if name.startswith("-"):
        return _("Der Name darf nicht mit '-' beginnen.")
    if name.casefold() in RESERVED_SHARES:
        return _("'{name}' ist ein reservierter Name.").format(name=name)
    bad = sorted(set(name) & FORBIDDEN_SHARE_CHARS)
    if bad:
        return _("Nicht erlaubte Zeichen: ") + " ".join(bad)
    if any(not ch.isprintable() for ch in name):
        return _("Der Name enthält nicht druckbare Zeichen.")
    existing = cfg.find_share(name)
    if existing and (current is None or existing.name.casefold() != current.casefold()):
        return _("Ein Share '{name}' existiert bereits.").format(name=existing.name)
    return None


def normalize_path(path: str) -> str:
    path = path.strip()
    return posixpath.normpath(path) if path else path


def share_path(path: str) -> str | None:
    path = normalize_path(path)
    if not path:
        return _("Bitte einen Pfad eingeben.")
    if not path.startswith("/"):
        return _("Der Pfad muss absolut sein (mit / beginnen).")
    if path == "/" or path.startswith("//"):
        return _("Das Wurzelverzeichnis kann nicht freigegeben werden.")
    for forbidden in FORBIDDEN_PATHS:
        if path == forbidden or path.startswith(forbidden + "/"):
            return _("Systemverzeichnisse ({forbidden}) können nicht freigegeben werden.").format(forbidden=forbidden)
    if any(not ch.isprintable() for ch in path):
        return _("Der Pfad enthält nicht druckbare Zeichen.")
    return None


def user_name(name: str, cfg: Config) -> str | None:
    if not NAME_RE.match(name or ""):
        return (_("Ungültiger Benutzername. Erlaubt: Kleinbuchstaben, Ziffern, '_' und '-', "
                "beginnend mit Buchstabe oder '_', höchstens 32 Zeichen."))
    if cfg.find_user(name):
        return _("Der Benutzer '{name}' ist bereits eingerichtet.").format(name=name)
    return None


def group_name(name: str, cfg: Config) -> str | None:
    if not NAME_RE.match(name or ""):
        return (_("Ungültiger Gruppenname. Erlaubt: Kleinbuchstaben, Ziffern, '_' und '-', "
                "beginnend mit Buchstabe oder '_', höchstens 32 Zeichen."))
    if name == SMBDATA:
        return _("'{SMBDATA}' ist für hortl reserviert.").format(SMBDATA=SMBDATA)
    if cfg.find_group(name):
        return _("Die Gruppe '{name}' ist bereits eingerichtet.").format(name=name)
    return None


def password(first: str, second: str) -> str | None:
    if len(first) < MIN_PASSWORD:
        return _("Das Passwort muss mindestens {MIN_PASSWORD} Zeichen lang sein.").format(MIN_PASSWORD=MIN_PASSWORD)
    if first != second:
        return _("Die beiden Passwörter stimmen nicht überein.")
    if "\n" in first or "\r" in first:
        return _("Das Passwort darf keinen Zeilenumbruch enthalten.")
    return None


def workgroup(name: str) -> str | None:
    if not NETBIOS_RE.match(name or ""):
        return _("Erlaubt sind 1–15 Zeichen: Buchstaben, Ziffern und '-'.")
    return None


def netbios_name(name: str) -> str | None:
    if name == "":
        return None  # leer = Hostname verwenden
    return workgroup(name)


def server_string(text: str) -> str | None:
    if "\n" in text or len(text) > 100:
        return _("Höchstens 100 Zeichen, eine Zeile.")
    return None


_PREFIX_RE = re.compile(r"^(\d{1,3}\.){1,3}$")  # Samba-Kurzform, z. B. "192.168.1."


def host_entry(token: str) -> str | None:
    try:
        ipaddress.ip_network(token, strict=False)
        return None
    except ValueError:
        pass
    if _PREFIX_RE.match(token):
        return None
    return (_("'{token}' ist keine gültige Adresse bzw. kein Netz.\n"
              "Beispiele: 192.168.178.0/24, 192.168.178.25, 10.0.0., fd00::/8").format(token=token))


def hosts_list(text: str) -> str | None:
    tokens = text.replace(",", " ").split()
    if not tokens:
        return _("Bitte mindestens eine Adresse oder ein Netz angeben.")
    for token in tokens:
        error = host_entry(token)
        if error:
            return error
    return None


def option_line(line: str) -> str | None:
    """Prüft eine Eingabe der Form 'option = wert'."""
    if "=" not in line:
        return _("Format: option = wert   (z. B. disable netbios = yes)")
    key, value = (part.strip() for part in line.split("=", 1))
    if not key:
        return _("Der Optionsname fehlt.")
    if any(ch in key for ch in "[]#;?") or not key.isprintable():
        return _("Der Optionsname enthält ungültige Zeichen.")
    if not value.isprintable():
        return _("Der Wert enthält ungültige Zeichen.")
    return None


def parse_option_line(line: str) -> tuple:
    key, value = line.split("=", 1)
    return " ".join(key.split()).lower(), value.strip()
