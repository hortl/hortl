# SPDX-License-Identifier: GPL-3.0-or-later
"""Import einer bestehenden smb.conf beim ersten Start (SPEC Abschnitt 5)."""
from __future__ import annotations

from .i18n import _

import shlex
from typing import Callable

from .model import ALL_USERS, READ, SMBDATA, WRITE, Config, Globals, Group, Share, User
from .render import MACOS_OPTIONS, VETO_OPTIONS

IGNORED_SECTIONS = {"global", "homes", "printers", "print$"}

# Optionen, die hortl selbst setzt (werden beim Import verworfen).
MANAGED_BY_TOOL = {
    "force group", "create mask", "create mode", "directory mask",
    "directory mode", "force create mode", "force directory mode",
}
# Optionen, die in das Datenmodell übernommen werden.
CONSUMED = {
    "path", "comment", "browseable", "browsable", "read only", "writable",
    "writeable", "write ok", "guest ok", "public", "valid users",
    "read list", "write list",
}

TRUE_VALUES = {"yes", "true", "1", "on"}


def _norm_key(key: str) -> str:
    return " ".join(key.split()).lower()


def parse_smbconf(text: str) -> list:
    """Liefert [(abschnitt, {option: wert})] in Dateireihenfolge."""
    sections = []
    current = None
    pending = ""
    for raw in text.splitlines():
        line = pending + raw.strip()
        pending = ""
        if line.endswith("\\"):
            pending = line[:-1] + " "
            continue
        if not line or line[0] in "#;":
            continue
        if line.startswith("[") and "]" in line:
            current = (line[1:line.index("]")].strip(), {})
            sections.append(current)
            continue
        if "=" in line and current is not None:
            key, value = line.split("=", 1)
            current[1][_norm_key(key)] = value.strip()
    return sections


def split_list(value: str) -> list:
    """Samba-Listen: durch Leerzeichen oder Komma getrennt, Anführungszeichen erlaubt."""
    try:
        lexer = shlex.shlex(value, posix=True)
        lexer.whitespace += ","
        lexer.whitespace_split = True
        return [tok for tok in lexer if tok]
    except ValueError:
        return [tok for tok in value.replace(",", " ").split() if tok]


def norm_principal(token: str) -> str:
    """'+gruppe', '&gruppe', '@gruppe', '+&gruppe' -> '@gruppe'."""
    stripped = token.lstrip("@+&")
    return "@" + stripped if stripped != token else token


def to_bool(value: str) -> bool:
    return value.strip().lower() in TRUE_VALUES


def _read_only(opts: dict) -> bool:
    if "read only" in opts:
        return to_bool(opts["read only"])
    for key in ("writable", "writeable", "write ok"):
        if key in opts:
            return not to_bool(opts[key])
    return True  # Samba-Standard


def _principals(opts: dict, key: str) -> list:
    return [norm_principal(t) for t in split_list(opts.get(key, ""))]


def import_share(name: str, opts: dict) -> tuple:
    """Wandelt einen smb.conf-Abschnitt in einen Share. Liefert (share, verworfene Optionen)."""
    read_only = _read_only(opts)
    guest = to_bool(opts.get("guest ok", opts.get("public", "no")))
    browseable = to_bool(opts.get("browseable", opts.get("browsable", "yes")))
    write_list = _principals(opts, "write list")
    read_list = _principals(opts, "read list")
    valid = _principals(opts, "valid users")

    share = Share(
        name=name,
        path=opts.get("path", ""),
        comment=opts.get("comment", ""),
        browseable=browseable,
        guest=guest,
        guest_write=guest and not read_only,
    )

    extra = {}
    dropped = []
    for key, value in opts.items():
        if key in CONSUMED:
            continue
        if key in MANAGED_BY_TOOL:
            dropped.append(key)
            continue
        extra[key] = value

    default_level = READ if read_only else WRITE
    if guest:
        for p in write_list:
            share.access[p] = WRITE
        if valid:
            extra["valid users"] = opts["valid users"]
    else:
        holders = valid if valid else [ALL_USERS]
        for p in holders:
            share.access[p] = default_level
        for p in read_list:
            if p in share.access:
                share.access[p] = READ
        for p in write_list:
            if p in share.access or not valid:
                share.access[p] = WRITE
    share.extra = extra
    return share, dropped


# [global]-Optionen, die hortl selbst setzt bzw. die (wie die Debian-Vorgaben
# für PAM/Passwort-Sync) bewusst nicht übernommen werden.
GLOBAL_IGNORED = {
    "workgroup", "netbios name", "server string", "server role", "passdb backend",
    "security", "map to guest", "guest account", "load printers", "printing",
    "printcap name", "disable spoolss", "log file", "max log size", "logging",
    "include", "obey pam restrictions", "pam password change", "passwd chat",
    "passwd program", "unix password sync", "usershare allow guests",
    "panic action", "dns proxy",
}


def _min_protocol(value: str) -> str:
    v = value.strip().upper()
    if v == "SMB3_11":
        return "SMB3_11"
    if v.startswith("SMB3"):
        return "SMB3"
    return "SMB2"  # SMB2_xx, aber auch NT1/LANMAN: SMB1 bleibt aus


def import_globals(opts: dict, g: Globals, report: list) -> None:
    opts = dict(opts)
    consumed = set()

    def take(key, default=None):
        consumed.add(key)
        return opts.get(key, default)

    g.workgroup = opts.get("workgroup", g.workgroup)
    g.netbios_name = opts.get("netbios name", g.netbios_name)
    g.server_string = opts.get("server string", g.server_string)

    # Netzwerk
    g.disable_netbios = to_bool(take("disable netbios", "no"))
    if g.disable_netbios and take("smb ports", "").strip() not in ("", "445"):
        consumed.discard("smb ports")
    if to_bool(take("bind interfaces only", "no")) and "interfaces" in opts:
        consumed.add("interfaces")
        g.interfaces = [t for t in split_list(opts["interfaces"])
                        if t not in ("lo", "127.0.0.1", "::1", "127.0.0.0/8")]
    else:
        consumed.discard("bind interfaces only")
    if "hosts allow" in opts:
        consumed.add("hosts allow")
        g.hosts_allow = [t for t in split_list(opts["hosts allow"])
                         if t not in ("127.0.0.1", "::1", "localhost")]
        if opts.get("hosts deny", "").strip().upper() in ("ALL", "0.0.0.0/0"):
            consumed.add("hosts deny")

    # Sicherheit
    for key in ("server min protocol", "min protocol"):
        if key in opts:
            if opts[key].strip().upper() not in ("SMB2_02", "SMB2_10", "SMB2", "SMB3",
                                                 "SMB3_00", "SMB3_02", "SMB3_11"):
                report.append(_("Mindestprotokoll '{opts}' ersetzt durch SMB2 (SMB1 bleibt aus)").format(opts=opts[key]))
            g.min_protocol = _min_protocol(take(key))
    for key in ("server smb encrypt", "smb encrypt"):
        if key in opts:
            v = take(key).strip().lower()
            g.encryption = ("required" if v in ("required", "mandatory", "forced")
                            else "desired" if v == "desired" else "default")
    if "server signing" in opts:
        v = take("server signing").strip().lower()
        g.signing = "mandatory" if v in ("mandatory", "required") else "default"

    # Kompatibilität (nur wenn exakt der Block von hortl)
    if all(opts.get(k) == v for k, v in MACOS_OPTIONS.items()):
        g.macos = True
        consumed.update(MACOS_OPTIONS)
    if all(opts.get(k) == v for k, v in VETO_OPTIONS.items()):
        g.veto_junk = True
        consumed.update(VETO_OPTIONS)

    # Protokoll
    if "log level" in opts:
        tokens = take("log level").split()
        if tokens and tokens[0].isdigit():
            g.log_level = int(tokens[0])
        g.auth_log = any(t.startswith("auth_audit") for t in tokens)

    extra = {k: v for k, v in opts.items()
             if k not in consumed and k not in GLOBAL_IGNORED and not k.startswith("idmap config")}
    g.extra = extra
    if extra:
        report.append(_("Weitere globale Optionen übernommen: ") + ", ".join(extra))


def import_config(
    conf_text: str,
    samba_users: list,
    group_members: Callable[[str], list | None] = lambda name: None,
) -> tuple:
    """Erzeugt eine Config aus einer bestehenden smb.conf. Liefert (config, bericht)."""
    cfg = Config(globals=Globals())
    report = []
    global_report = []
    skipped = []
    dropped_any = set()

    for name, opts in parse_smbconf(conf_text):
        lname = name.lower()
        if lname == "global":
            import_globals(opts, cfg.globals, global_report)
            continue
        if lname in IGNORED_SECTIONS:
            skipped.append(name)
            continue
        if not opts.get("path"):
            skipped.append(name)
            continue
        if cfg.find_share(name):
            continue
        share, dropped = import_share(name, opts)
        dropped_any.update(dropped)
        cfg.shares.append(share)

    for user in samba_users:
        if not cfg.find_user(user):
            cfg.users.append(User(name=user, managed=False))

    for share in cfg.shares:
        for p in share.access:
            if p.startswith("@") and p != ALL_USERS:
                gname = p[1:]
                if not cfg.find_group(gname) and gname != SMBDATA:
                    members = group_members(gname) or []
                    cfg.groups.append(Group(name=gname, managed=False, members=list(members)))

    report.append(_("{n_shares} Share(s) übernommen").format(n_shares=len(cfg.shares)))
    report.append(_("{n_users} Samba-Benutzer übernommen").format(n_users=len(cfg.users)))
    if cfg.groups:
        report.append(_("{n_groups} Gruppe(n) übernommen").format(n_groups=len(cfg.groups)))
    if skipped:
        report.append(_("Nicht übernommen: ") + ", ".join(f"[{s}]" for s in skipped))
    if dropped_any:
        report.append(_("Ersetzt durch hortl-Standard: ") + ", ".join(sorted(dropped_any)))
    return cfg, report + global_report
