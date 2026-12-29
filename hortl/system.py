# SPDX-License-Identifier: GPL-3.0-or-later
"""Einzige Stelle, an der Systembefehle ausgeführt werden.

Im Probelauf (dry_run) werden ändernde Befehle nur protokolliert;
lesende Abfragen laufen normal.
"""
from __future__ import annotations

from .i18n import _

import glob
import os
import re
import shlex
import shutil
import socket
import subprocess

from .model import SMBDATA

try:  # nur unter Linux vorhanden
    import grp
    import pwd
except ImportError:  # pragma: no cover - Windows (Entwicklung/Tests)
    grp = pwd = None

# Paketname == Dienstname. Neuere Debian-Versionen liefern den Dienst als "wsdd-server".
WSDD_PACKAGES = ("wsdd2", "wsdd-server", "wsdd")


LOG_GLOB = "/var/log/samba/log.*"
def _unescape(text: str) -> str:
    """findmnt -r maskiert Sonderzeichen als \\xNN (z. B. Leerzeichen als \\x20)."""
    return re.sub(r"\\x([0-9a-fA-F]{2})", lambda m: chr(int(m.group(1), 16)), text)


def _shorten_auth(line: str) -> str:
    """'Auth: [...] user [WG]\\[anna] ... status [NT_STATUS_OK] ... remote host [ipv4:1.2.3.4:5]'
    -> 'OK               anna             von 1.2.3.4'"""
    user = (re.search(r"user \[[^\]]*\]\\\[([^\]]*)\]", line)
            or re.search(r"user \[([^\]]*)\]", line))
    status = re.search(r"status \[([^\]]+)\]", line)
    host = re.search(r"remote host \[([^\]]+)\]", line)
    if not (user and status):
        return line
    addr = host.group(1) if host else "?"
    if addr.startswith(("ipv4:", "ipv6:")):
        addr = addr[5:].rsplit(":", 1)[0]
    return _("{replace:<16} {group:<16} von {addr}").format(replace=status.group(1).replace('NT_STATUS_', ''), group=user.group(1), addr=addr)


class CommandError(Exception):
    def __init__(self, cmd, returncode, output):
        self.cmd = cmd
        self.returncode = returncode
        self.output = (output or "").strip()
        super().__init__(_("{join} (Rückgabewert {returncode})\n"
                           "{output}").format(join=shlex.join(cmd), returncode=returncode, output=self.output))


class System:
    def __init__(self, dry_run: bool = False):
        self.dry_run = dry_run
        self.log: list = []

    # ---- Ausführung ---------------------------------------------------
    def _run(self, cmd, *, input=None, check=True, mutating=True, env=None):
        if self.dry_run and mutating:
            self.log.append(shlex.join(cmd))
            return subprocess.CompletedProcess(cmd, 0, "", "")
        try:
            proc = subprocess.run(
                cmd, input=input, capture_output=True, text=True,
                env={**os.environ, **env} if env else None,
            )
        except FileNotFoundError as exc:
            raise CommandError(cmd, 127, _("Programm nicht gefunden: {cmd}").format(cmd=cmd[0])) from exc
        if check and proc.returncode != 0:
            raise CommandError(cmd, proc.returncode, proc.stderr or proc.stdout)
        return proc

    def _query(self, cmd) -> subprocess.CompletedProcess:
        return self._run(cmd, check=False, mutating=False)

    def run(self, cmd, env=None, mutating=True) -> subprocess.CompletedProcess:
        """Befehl ausführen, Ergebnis zurückgeben (kein Abbruch bei Fehlern)."""
        return self._run(cmd, env=env, check=False, mutating=mutating)

    def run_input(self, cmd, text: str) -> subprocess.CompletedProcess:
        """Lesender Befehl, der Daten (z. B. ein Passwort) über stdin bekommt."""
        return self._run(cmd, input=text + "\n", check=False, mutating=False)

    def run_interactive(self, cmd, env=None) -> int:
        """Befehl direkt im Terminal ausführen (Ein-/Ausgabe beim Benutzer)."""
        if self.dry_run:
            self.log.append(shlex.join(cmd))
            return 0
        try:
            return subprocess.call(cmd, env={**os.environ, **env} if env else None)
        except FileNotFoundError as exc:
            raise CommandError(cmd, 127, _("Programm nicht gefunden: {cmd}").format(cmd=cmd[0])) from exc

    def rclone_authorize(self, rclone_type: str) -> str:
        """Anmeldung bei einem Cloud-Dienst. Die Adresse erscheint im Terminal (stderr),
        der Zugang kommt über stdout zurück und wird nicht angezeigt."""
        cmd = ["rclone", "--config", "", "authorize", rclone_type, "--auth-no-open-browser"]
        if self.dry_run:
            self.log.append(shlex.join(cmd))
            return ""
        try:
            return subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True).stdout
        except KeyboardInterrupt:
            return ""
        except FileNotFoundError as exc:
            raise CommandError(cmd, 127, _("Programm nicht gefunden: {cmd}").format(cmd=cmd[0])) from exc

    @staticmethod
    def which(name: str):
        return shutil.which(name)

    @staticmethod
    def hostname() -> str:
        return socket.gethostname()

    # ---- Dateien --------------------------------------------------------
    def write_file(self, path: str, content: str, mode: int = 0o644) -> None:
        if self.dry_run:
            self.log.append(_("# Datei schreiben: {path} (Modus {mode:o})").format(path=path, mode=mode))
            return
        directory = os.path.dirname(path) or "."
        os.makedirs(directory, mode=0o700, exist_ok=True)
        tmp = path + ".hortl.tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(content)
        os.chmod(tmp, mode)
        os.replace(tmp, path)

    def remove_file(self, path: str) -> None:
        if self.dry_run:
            self.log.append(_("# Datei löschen: {path}").format(path=path))
        elif os.path.exists(path):
            os.remove(path)

    # ---- Platten ----------------------------------------------------------
    def mounts(self) -> list:
        """Eingehängte Datenträger: [{target, source, fstype, uuid}] (ohne System-Mounts)."""
        proc = self._query(["findmnt", "-rn", "-o", "TARGET,SOURCE,FSTYPE,UUID"])
        result = []
        for line in proc.stdout.splitlines():
            parts = [_unescape(p) for p in line.split(" ")]
            if len(parts) < 3 or not parts[1].startswith("/dev/"):
                continue
            target = parts[0]
            if target in ("/", "/boot", "/boot/firmware") or target.startswith(("/snap", "/var/lib")):
                continue
            result.append({"target": target, "source": parts[1], "fstype": parts[2],
                           "uuid": parts[3] if len(parts) > 3 else ""})
        return result

    def fs_uuid(self, path: str) -> str:
        proc = self._query(["findmnt", "-n", "-o", "UUID", "--target", path])
        return proc.stdout.strip()

    @staticmethod
    def free_space(path: str) -> int:
        try:
            st = os.statvfs(path)
            return st.f_bavail * st.f_frsize
        except (OSError, AttributeError):
            return 0

    def in_fstab(self, target: str, uuid: str) -> bool:
        try:
            with open("/etc/fstab", encoding="utf-8") as fh:
                for line in fh:
                    fields = line.split()
                    if len(fields) >= 2 and not line.lstrip().startswith("#"):
                        if fields[1] == target or (uuid and fields[0] == f"UUID={uuid}"):
                            return True
        except OSError:
            pass
        return False

    def add_fstab(self, target: str, uuid: str, fstype: str) -> None:
        """Dauerhaftes Einhängen; nofail verhindert Startprobleme ohne Platte."""
        line = (f"UUID={uuid}  {target}  {fstype}  "
                "defaults,nofail,x-systemd.device-timeout=10s  0  2\n")
        self._run(["cp", "-a", "/etc/fstab", "/etc/fstab.hortl.bak"])
        if self.dry_run:
            self.log.append(_("# /etc/fstab ergänzen: {strip}").format(strip=line.strip()))
            return
        with open("/etc/fstab", "a", encoding="utf-8") as fh:
            fh.write(f"# hortl: Sicherungsplatte\n{line}")
        self._run(["systemctl", "daemon-reload"])

    # ---- Datenträger (Menü 8) ----------------------------------------------
    def block_devices(self) -> str:
        """JSON-Ausgabe von lsblk (siehe disks.parse_lsblk)."""
        from .disks import LSBLK_COLUMNS
        return self._query(["lsblk", "-J", "-b", "-o", LSBLK_COLUMNS]).stdout

    @staticmethod
    def read_fstab() -> str:
        try:
            with open("/etc/fstab", encoding="utf-8") as fh:
                return fh.read()
        except OSError:
            return ""

    def write_fstab(self, text: str) -> None:
        """Alte Datei nach /etc/fstab.hortl.bak sichern, neue atomar schreiben."""
        self._run(["cp", "-a", "/etc/fstab", "/etc/fstab.hortl.bak"])
        self.write_file("/etc/fstab", text, 0o644)
        self._run(["systemctl", "daemon-reload"])

    def fstab_valid(self) -> tuple:
        """findmnt --verify prüft /etc/fstab. (ok, Meldungen)"""
        proc = self._query(["findmnt", "--verify", "--tab-file", "/etc/fstab"])
        return proc.returncode == 0, (proc.stdout + proc.stderr).strip()

    def mount(self, target: str):
        return self._run(["mount", target], check=False)

    def umount(self, target: str):
        return self._run(["umount", target], check=False)

    def make_dir(self, path: str) -> None:
        self._run(["mkdir", "-p", path])

    @staticmethod
    def fs_available(name: str) -> bool:
        """Kennt der Kernel das Dateisystem (geladen oder als Modul vorhanden)?"""
        try:
            with open("/proc/filesystems", encoding="utf-8") as fh:
                if any(line.split()[-1] == name for line in fh if line.strip()):
                    return True
        except OSError:
            pass
        release = os.uname().release if hasattr(os, "uname") else ""
        return bool(glob.glob(f"/lib/modules/{release}/**/{name}.ko*", recursive=True))

    def partition_disk(self, disk: str) -> None:
        """Alles auf der Platte löschen und eine einzige Partition anlegen (GPT)."""
        self._run(["wipefs", "-a", disk])
        self._run(["sfdisk", "--quiet", disk], input="label: gpt\n,,L\n")
        self._run(["udevadm", "settle"], check=False)

    def make_fs(self, fstype: str, device: str, label: str) -> None:
        if fstype == "ext4":
            # -m 0: keine für root reservierten 5 % auf einer reinen Datenplatte
            self._run(["mkfs.ext4", "-F", "-q", "-m", "0", "-L", label, device])
        elif fstype == "exfat":
            self._run(["mkfs.exfat", "-n", label, device])
        else:
            raise CommandError(["mkfs", fstype], 1, _("Dateisystem {fstype} nicht unterstützt").format(fstype=fstype))
        self._run(["udevadm", "settle"], check=False)

    def fstype_of(self, path: str) -> str:
        return self._query(["findmnt", "-n", "-o", "FSTYPE", "--target", path]).stdout.strip()

    def dir_size(self, path: str) -> int | None:
        proc = self._query(["du", "-sb", path])
        try:
            return int(proc.stdout.split()[0])
        except (IndexError, ValueError):
            return None

    # ---- systemd ----------------------------------------------------------
    def daemon_reload(self) -> None:
        self._run(["systemctl", "daemon-reload"])

    def restart_unit(self, unit: str) -> None:
        self._run(["systemctl", "restart", unit], check=False)

    def start_unit_nowait(self, unit: str) -> None:
        self._run(["systemctl", "start", "--no-block", unit])

    def unit_property(self, unit: str, prop: str) -> str:
        return self._query(["systemctl", "show", unit, "-p", prop, "--value"]).stdout.strip()

    def journal(self, unit: str, lines: int = 200) -> str:
        proc = self._query(["journalctl", "-u", unit, "-n", str(lines), "--no-pager",
                            "-o", "short-iso"])
        return (proc.stdout or proc.stderr).strip()

    # ---- Abfragen: Benutzer & Gruppen ------------------------------------
    def user_exists(self, name: str) -> bool:
        try:
            pwd.getpwnam(name)
            return True
        except KeyError:
            return False

    def group_exists(self, name: str) -> bool:
        try:
            grp.getgrnam(name)
            return True
        except KeyError:
            return False

    def group_members(self, name: str):
        try:
            return list(grp.getgrnam(name).gr_mem)
        except KeyError:
            return None

    def user_groups(self, name: str) -> list:
        return [g.gr_name for g in grp.getgrall() if name in g.gr_mem]

    def linux_users(self) -> list:
        """Normale Benutzerkonten (UID 1000–65533)."""
        return sorted(p.pw_name for p in pwd.getpwall() if 1000 <= p.pw_uid < 65534)

    def all_accounts(self) -> list:
        """[(name, uid)] aller Konten außer root und nobody (auch Dienste wie www-data)."""
        return sorted((p.pw_name, p.pw_uid) for p in pwd.getpwall()
                      if p.pw_uid not in (0, 65534))

    def group_gid(self, name: str):
        try:
            return grp.getgrnam(name).gr_gid
        except KeyError:
            return None

    def samba_users(self) -> list:
        proc = self._query(["pdbedit", "-L"])
        if proc.returncode != 0:
            return []
        return [line.split(":", 1)[0] for line in proc.stdout.splitlines() if ":" in line]

    # ---- Abfragen: Samba & Dienste ----------------------------------------
    def testparm(self, path: str) -> tuple:
        """Prüft eine smb.conf. Liefert (ok, Meldungen)."""
        proc = self._query(["testparm", "-s", "--suppress-prompt", path])
        return proc.returncode == 0, (proc.stderr or "").strip()

    def testparm_dump(self, path: str) -> str | None:
        """Normalisierte Ausgabe einer smb.conf (für den Import)."""
        proc = self._query(["testparm", "-s", "--suppress-prompt", path])
        return proc.stdout if proc.returncode == 0 else None

    def service_active(self, name: str) -> bool:
        return self._query(["systemctl", "is-active", "--quiet", name]).returncode == 0

    def package_installed(self, pkg: str) -> bool:
        proc = self._query(["dpkg-query", "-W", "-f=${Status}", pkg])
        return proc.returncode == 0 and "install ok installed" in proc.stdout

    def package_available(self, pkg: str) -> bool:
        proc = self._query(["apt-cache", "policy", pkg])
        return proc.returncode == 0 and "Candidate:" in proc.stdout and "(none)" not in proc.stdout

    def smbstatus(self, *args) -> str:
        proc = self._query(["smbstatus", *args])
        return (proc.stdout or proc.stderr).strip()

    def samba_version(self) -> str:
        proc = self._query(["smbd", "--version"])
        return proc.stdout.strip() or "unbekannt"

    def vfs_module_present(self, name: str) -> bool:
        patterns = (f"/usr/lib/*/samba/vfs/{name}.so", f"/usr/lib/samba/vfs/{name}.so",
                    f"/usr/lib64/samba/vfs/{name}.so")
        return any(glob.glob(p) for p in patterns)

    def root_device(self) -> int:
        return os.stat("/").st_dev

    def network_addresses(self) -> list:
        """[(schnittstelle, 'adresse/präfix')] ohne Loopback, IPv4 und IPv6."""
        proc = self._query(["ip", "-o", "addr", "show"])
        result = []
        for line in proc.stdout.splitlines():
            parts = line.split()
            if len(parts) >= 4 and parts[2] in ("inet", "inet6") and parts[1] != "lo":
                result.append((parts[1].split("@")[0], parts[3]))
        return result

    def auth_log(self, limit: int = 300) -> list:
        """Anmeldeversuche aus den Samba-Logs (benötigt 'Anmeldungen protokollieren')."""
        entries = []
        for path in glob.glob(LOG_GLOB):
            stamp = ""
            try:
                with open(path, encoding="utf-8", errors="replace") as fh:
                    for line in fh:
                        if line.startswith("[") and "," in line:
                            stamp = line[1:line.index(",")]
                        elif "Auth: [" in line and "status [" in line:
                            entries.append((stamp, _shorten_auth(line.strip())))
            except OSError:
                continue
        entries.sort()
        return [f"{s}  {text}" for s, text in entries[-limit:]]

    # ---- Ändernde Befehle: Benutzer & Gruppen ------------------------------
    def ensure_group(self, name: str) -> None:
        if not self.group_exists(name):
            self._run(["groupadd", name])

    def add_group(self, name: str) -> None:
        self._run(["groupadd", name])

    def delete_group(self, name: str) -> None:
        self._run(["groupdel", name])

    def add_to_group(self, user: str, group: str) -> None:
        self._run(["gpasswd", "-a", user, group])

    def remove_from_group(self, user: str, group: str) -> None:
        self._run(["gpasswd", "-d", user, group], check=False)

    def add_user(self, name: str, groups: list) -> None:
        """Linux-Konto ohne Login und ohne Home-Verzeichnis."""
        cmd = ["useradd", "-M", "-s", "/usr/sbin/nologin"]
        if groups:
            cmd += ["-G", ",".join(groups)]
        self._run(cmd + [name])

    def delete_user(self, name: str) -> None:
        self._run(["userdel", name])

    def set_samba_password(self, name: str, password: str) -> None:
        # Passwort nur über stdin, nie als Argument (sonst in der Prozessliste sichtbar).
        self._run(["smbpasswd", "-s", "-a", name], input=f"{password}\n{password}\n")

    def samba_enable(self, name: str, enabled: bool) -> None:
        self._run(["smbpasswd", "-e" if enabled else "-d", name])

    def samba_delete(self, name: str) -> None:
        self._run(["smbpasswd", "-x", name], check=False)

    # ---- Ändernde Befehle: Ordner ------------------------------------------
    def prepare_dir(self, path: str, public: bool, recursive: bool = False) -> None:
        """Share-Ordner anlegen und Rechte nach SPEC 4.3 setzen."""
        from .disks import FOREIGN_FS
        mode = "2775" if public else "2770"
        self._run(["mkdir", "-p", path])
        fstype = self.fstype_of(path) if not self.dry_run else ""
        if fstype in FOREIGN_FS or fstype in ("ntfs3", "fuseblk"):
            return  # exFAT/FAT/NTFS: Rechte kommen aus den Einhängeoptionen (gid=smbdata)
        self._run(["chown", f"root:{SMBDATA}", path])
        self._run(["chmod", mode, path])
        if recursive:
            self._run(["chgrp", "-R", SMBDATA, path])
            self._run(["chmod", "-R", "g+rwX" + (",o+rX" if public else ""), path])
            self._run(["find", path, "-type", "d", "-exec", "chmod", "g+s", "{}", "+"])

    # ---- Ändernde Befehle: Dienste & Pakete --------------------------------
    def reload_samba(self, restart_nmbd: bool = False, restart: bool = False) -> None:
        """reload genügt für Shares/Rechte; Netzwerk-Optionen brauchen restart."""
        if not self.service_active("smbd"):
            self._run(["systemctl", "start", "smbd"])
        elif restart:
            self._run(["systemctl", "restart", "smbd"])
        else:
            self._run(["systemctl", "reload", "smbd"])
        if (restart_nmbd or restart) and self.service_active("nmbd"):
            self._run(["systemctl", "restart", "nmbd"])

    def enable_service(self, name: str) -> None:
        self._run(["systemctl", "enable", "--now", name])

    def disable_service(self, name: str) -> None:
        self._run(["systemctl", "disable", "--now", name])

    def apt_install(self, *packages: str) -> None:
        self._run(["apt-get", "install", "-y", *packages],
                  env={"DEBIAN_FRONTEND": "noninteractive"})
