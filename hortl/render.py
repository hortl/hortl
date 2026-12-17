# SPDX-License-Identifier: GPL-3.0-or-later
"""Erzeugt den Text der smb.conf aus der Konfiguration (ohne Seiteneffekte)."""
from __future__ import annotations

from .model import SMBDATA, WRITE, Config, Share

HEADER = """\
# ---------------------------------------------------------------------------
# Verwaltet von hortl - manuelle Änderungen werden überschrieben!
# Konfiguration ändern:  sudo hortl
# Eigene Zusatzoptionen: /etc/samba/hortl.local.conf
# ---------------------------------------------------------------------------
"""

# Feste Optionsblöcke (werden auch vom Import wiedererkannt).
MACOS_OPTIONS = {
    "vfs objects": "fruit streams_xattr",
    "fruit:metadata": "stream",
    "fruit:model": "MacSamba",
    "fruit:posix_rename": "yes",
    "fruit:veto_appledouble": "no",
    "fruit:nfs_aces": "no",
    "fruit:wipe_intentionally_left_blank_rfork": "yes",
    "fruit:delete_empty_adfiles": "yes",
}
VETO_OPTIONS = {
    "veto files": "/._*/.DS_Store/Thumbs.db/",
    "delete veto files": "yes",
}
LOCALHOST = ("127.0.0.1", "::1")


def _fmt_principal(principal: str) -> str:
    return f'"{principal}"' if " " in principal else principal


def _fmt_list(principals) -> str:
    return " ".join(_fmt_principal(p) for p in principals)


def _yes(flag: bool) -> str:
    return "yes" if flag else "no"


def global_options(cfg: Config) -> list:
    """Von hortl gesetzte [global]-Optionen (ohne eigene Zusätze)."""
    g = cfg.globals
    has_guest = any(s.guest for s in cfg.shares)
    opts = [("workgroup", g.workgroup)]
    if g.netbios_name:
        opts.append(("netbios name", g.netbios_name))
    opts += [
        ("server string", g.server_string),
        ("server role", "standalone server"),
        ("passdb backend", "tdbsam"),
    ]
    # Netzwerk
    if g.disable_netbios:
        opts += [("disable netbios", "yes"), ("smb ports", "445")]
    if g.interfaces:
        opts += [("interfaces", " ".join(["lo"] + list(g.interfaces))),
                 ("bind interfaces only", "yes")]
    if g.hosts_allow:
        allowed = list(LOCALHOST) + [h for h in g.hosts_allow if h not in LOCALHOST]
        opts += [("hosts allow", " ".join(allowed)), ("hosts deny", "ALL")]
    # Sicherheit
    opts.append(("server min protocol", g.min_protocol))
    if g.encryption != "default":
        opts.append(("server smb encrypt", g.encryption))
    if g.signing != "default":
        opts.append(("server signing", g.signing))
    opts += [
        ("map to guest", "Bad User" if has_guest else "Never"),
        ("guest account", "nobody"),
        # Drucker
        ("load printers", "no"),
        ("printing", "bsd"),
        ("printcap name", "/dev/null"),
        ("disable spoolss", "yes"),
    ]
    # Kompatibilität
    if g.macos:
        opts += list(MACOS_OPTIONS.items())
    if g.veto_junk:
        opts += list(VETO_OPTIONS.items())
    # Protokoll
    opts += [
        ("log file", "/var/log/samba/log.%m"),
        ("max log size", "1000"),
        ("logging", "file"),
    ]
    if g.log_level or g.auth_log:
        opts.append(("log level", f"{g.log_level}" + (" auth_audit:3" if g.auth_log else "")))
    return opts


def render_global(cfg: Config, include_path: str | None) -> list:
    opts = global_options(cfg) + list(cfg.globals.extra.items())
    if include_path:
        opts.append(("include", include_path))  # zuletzt: lokale Datei hat Vorrang
    return ["[global]"] + [f"   {k} = {v}" for k, v in opts]


def render_share(share: Share) -> list:
    writers = share.principals(WRITE)
    everyone = share.principals()  # lesen oder schreiben

    lines = [f"[{share.name}]"]

    def opt(key, value):
        lines.append(f"   {key} = {value}")

    if share.comment:
        opt("comment", share.comment)
    opt("path", share.path)
    opt("browseable", _yes(share.browseable))

    if share.guest:
        opt("guest ok", "yes")
        opt("read only", _yes(not share.guest_write))
        if not share.guest_write and writers:
            opt("write list", _fmt_list(writers))
        mode_file, mode_dir = "0664", "2775"
    else:
        if not everyone:
            lines.append("   # Niemand ist berechtigt - Share ist deaktiviert.")
            opt("available", "no")
        else:
            opt("valid users", _fmt_list(everyone))
        opt("read only", "yes")
        if writers:
            opt("write list", _fmt_list(writers))
        mode_file, mode_dir = "0660", "2770"

    opt("force group", SMBDATA)
    opt("create mask", mode_file)
    opt("directory mask", mode_dir)

    for key, value in share.extra.items():
        opt(key, value)
    return lines


def render(cfg: Config, include_path: str | None = None) -> str:
    blocks = [render_global(cfg, include_path)]
    for share in sorted(cfg.shares, key=lambda s: s.name.casefold()):
        blocks.append(render_share(share))
    return HEADER + "\n" + "\n\n".join("\n".join(b) for b in blocks) + "\n"
