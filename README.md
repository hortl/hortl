# hortl

[![CI](https://github.com/hortl/hortl/actions/workflows/ci.yml/badge.svg)](https://github.com/hortl/hortl/actions/workflows/ci.yml) [![Release](https://img.shields.io/github/v/release/hortl/hortl)](https://github.com/hortl/hortl/releases) [![License: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0--or--later-blue)](LICENSE)

🇩🇪 [Deutsche Version](README.de.md)

A lean Samba file server for Debian (Debian, Ubuntu, Raspberry Pi OS), configured through
menus in the style of `raspi-config`. It runs on any server with `apt` and is especially at
home on a Raspberry Pi: create, change and delete shares, users, groups and permissions,
mount disks and set up encrypted backups. The `smb.conf` is generated automatically,
checked, backed up and Samba is reloaded.

Command on the server: `sudo hortl`. Website: <https://hortl.de> · Contact: support@hortl.de
Languages: English and German (more can be added, see *Translating*).

Former names: `smb-config` (up to 1.4.0) and `filebox` (up to 2.0.1). `install.sh` detects such
an installation and, after asking, moves settings, keys, backup timers and fstab entries to `hortl`.

## Installation

**One-click** (on the server, needs only `curl`):

```sh
curl -fsSL https://hortl.de/install | sudo sh
```

`get.sh` downloads the current version as an archive, runs `install.sh` and cleans up afterwards.
An update is the same command. Options:

| Call | Effect |
|---|---|
| `... \| sudo sh -s -- --yes` | no questions, missing packages are installed |
| `... \| sudo HORTL_REF=v2.4.2 sh` | specific version (tag or branch) |
| `HORTL_REPO=name/hortl` | different GitHub repository (fork) |
| `HORTL_URL=https://.../hortl.tar.gz` | archive from your own address |

**From the source archive:**

```sh
mkdir hortl && cd hortl
curl -fsSL https://hortl.de/download/hortl-latest.tar.gz | tar -xz --strip-components=1
sudo ./install.sh          # --yes: no questions
```

If needed (after asking) `install.sh` installs `samba`, `whiptail` and `wsdd`.

The complete user documentation (HTML, e.g. for WordPress) is in
[docs/hortl-documentation.html](docs/hortl-documentation.html) (English) and
[docs/hortl-dokumentation.html](docs/hortl-dokumentation.html) (German).

## Usage

```sh
sudo hortl            # normal
hortl --dry-run       # dry run: changes nothing, shows the commands at the end
sudo hortl apply      # regenerate smb.conf and backup timers without the menu
```

Typical procedure:

1. **2 Users** → `+` → e.g. create `anna` with a password
2. **3 Groups** → `+` → e.g. `family`, tick the members (optional)
3. **1 Shares** → `+` → name `data`, path `/srv/data`, grant permissions
4. On Windows: `\\<server>\data`, sign in with `anna` and the Samba password

Keys: arrow keys, Enter = select, Space = tick, Tab = buttons, ESC = back.

**Language:** chosen at the first start, later under **9 Language**.

**Help:** every menu briefly explains its purpose at the top. The last entry **`? Help`**
describes all functions of the menu in detail.

### Global settings (menu 4)

| Area | Settings |
|---|---|
| Name | workgroup, server name, description |
| Network | NetBIOS off (`disable netbios`), only certain interfaces, only home network/own addresses (`hosts allow`) |
| Security | minimum protocol (SMB2/SMB3/SMB3.1.1), encryption, signing |
| Compatibility | macOS optimization (`vfs_fruit`), block helper files such as `.DS_Store`/`Thumbs.db` |
| Logging | log level, log sign-ins (shown under *6 Status → Sign-ins*) |
| More | any own `option = value` lines for `[global]` |

Recommendation for a typical home network with current Windows computers:
NetBIOS **off** + wsdd (menu 5), access from the **home network only**, minimum protocol **SMB2**
(SMB3 if no old devices need access), **log** sign-ins.

### Backup (menu 7 Backup → Backup)

Automatic, **encrypted** backup of the shares with [restic](https://restic.net):

- **USB disk**: mount the disk (e.g. at `/mnt/backup`), then `+` → *USB disk*.
  The backup only runs if exactly this disk is mounted. Since 2.4 it can also be stored **openly
  readable** (rsync, one folder per snapshot, unchanged files use space only once).
- **Cloud** (any service [rclone](https://rclone.org) knows): `+` → *Cloud storage*.
  - Google Drive, Dropbox, pCloud: easiest by link, start hortl from your PC with a tunnel:
    `ssh -t -L 53682:localhost:53682 <user>@<server> "sudo hortl"`. Or unpack [rclone](https://rclone.org/downloads/) on a PC,
    run `.\rclone.exe authorize "drive"` (or `dropbox`, `pcloud`), paste the block into hortl.
  - Nextcloud/ownCloud/WebDAV and SFTP (NAS, Hetzner Storage Box): address, user, password.
  - OneDrive and all others (S3, Backblaze B2, MEGA, Box, …): set up with `rclone config` on a PC
    and paste the output of `rclone config show <name>` – or start the rclone wizard on the server.
  - Test/remove connections: *Backup → Connections*. Passwords are stored obscured with
    `rclone obscure` (via stdin).

The backup runs daily or weekly (Sundays) at the chosen time (made up for if the server was off); old snapshots are
removed according to the retention rule (default: 7 days, 4 weeks, 12 months). Restoring always
creates a new folder `Restored_<date>` in the share.

**Test restore** (*Test* in the backup job, automatically on the 1st of every month): hortl
fetches 5 random files from the newest snapshot into a scratch folder, reads them completely and
compares them bit by bit with the originals that are unchanged since. The shares are not touched.

> **Keep the key separate from the server** (shown after setup, later under *Key*).
> Without it the backups cannot be read.

On the command line:

```sh
sudo hortl backup status
sudo hortl backup run usb
sudo hortl backup verify usb       # test restore
journalctl -u hortl-backup@usb      # log
```

### Disks (menu 8)

- **Mount:** mount a USB disk/SSD permanently, e.g. at `/mnt/data` (entry by UUID in
  `/etc/fstab` with `nofail` – the server also starts without the disk). Then create a share on it.
- **Prepare:** format a new disk as ext4 (recommended) or exFAT – deletes everything, confirmed by
  typing the device name. The system disk is never offered.
- **Unmount:** remove safely or cancel the mounting permanently.
- **Overview / Usage:** free space per disk and space per share. The main menu warns at 90 % usage.

### Service accounts (menu 2 → D)

Programs such as Paperless, Nextcloud or Jellyfin get file access to the shares by adding their
Linux account to the group `smbdata`. For Docker containers the entry *Docker* shows the GID of
`smbdata` and examples (`group_add`, `USERMAP_GID`).

## Important files

| File | Purpose |
|---|---|
| `/etc/hortl/config.json` | configuration of hortl (single source of truth) |
| `/etc/samba/smb.conf` | generated – do not edit by hand |
| `/etc/samba/hortl.local.conf` | own additional options for `[global]` (optional, included) |
| `/var/backups/hortl/` | backups of the configuration (last 10) + `smb.conf.original` |
| `/etc/hortl/backup/<job>.key` | backup key – **also keep it somewhere else!** |
| `/etc/hortl/rclone.conf` | cloud connections (rclone) |
| `/var/lib/hortl/backup-<job>.json` | result of the last backup run |
| `/var/lib/hortl/verify-<job>.json` | result of the last test restore |
| `/etc/fstab.hortl.bak` | fstab before the last change by menu 8 |

## Permission model

All Samba users are members of the Linux group `smbdata`. Share folders belong to
`root:smbdata` (private `2770`, public `2775`). Who may do what is controlled by Samba
alone (`valid users`, `write list`). If there are permission problems in existing folders:
**6 Status → Repair**.

## Development / tests

The tests run without a server and without root (also on Windows):

```powershell
python -m unittest discover -s tests -v
```

## Translating

The source texts in the code are German and marked as `_("...")`. Translations are stored in
gettext format in `hortl/locale/<language>.po` (editable e.g. with [Poedit](https://poedit.net)),
the help texts of the menus in `hortl/help_<language>.py`.

```sh
python tools/i18n.py new fr      # create a new language
python tools/i18n.py update      # add new texts from the code to all .po files
python tools/i18n.py check       # check completeness and placeholders
```

If a translation is missing, the German text is shown. Placeholders such as `{name}` must be kept.

## Uninstall

```sh
sudo /opt/hortl/uninstall.sh
```

Samba keeps running with the last generated `smb.conf`; users, shares and backups are kept.

## Contributing

hortl is a community project and every contribution helps:

- **Questions, experiences, ideas:** [GitHub Discussions](https://github.com/hortl/hortl/discussions)
- **Bug reports:** [Issues](https://github.com/hortl/hortl/issues/new/choose)
- **Code, docs, translations:** see [CONTRIBUTING.md](CONTRIBUTING.md); a good start are issues labelled
  [`good first issue`](https://github.com/hortl/hortl/labels/good%20first%20issue)
- **Security issues:** please report privately, see [SECURITY.md](SECURITY.md)

English and German are both welcome. Contact: support@hortl.de.
If hortl is useful to you, a ⭐ on GitHub helps others find it.

## License and disclaimer

hortl is free software under the **GNU General Public License, version 3 or later**
(`GPL-3.0-or-later`, see [LICENSE](LICENSE)). You may use, modify and redistribute it;
modified versions must remain open under the same license.

**hortl is provided WITHOUT ANY WARRANTY**, without even the implied warranty of
merchantability or fitness for a particular purpose. You use it at your own risk. hortl
changes system files (`smb.conf`, `/etc/fstab`, user accounts), formats disks on request and
sets up backups – errors can lead to data loss. Back up your data before you mount or format
disks, and check regularly that your backups can be restored. This notice must be accepted at
the first start and can be read at any time under **0 About hortl**.

Copyright © the hortl authors
