# SPDX-License-Identifier: GPL-3.0-or-later
"""English help texts (same names as in help.py).

Lines at most 72 characters so that whiptail does not cut anything off.
"""

MAIN = r"""
HORTL

hortl sets up Samba shares on a Debian server (e.g. a Raspberry Pi)
so that Windows, Mac and Linux computers can use them on the network.
Start it with:  sudo hortl

How hortl works
  All settings are stored in /etc/hortl/config.json. The file
  /etc/samba/smb.conf is generated completely from it. After every
  saved change
    1. testparm checks the new configuration,
    2. the previous version is saved (menu 7 -> Configuration),
    3. the new smb.conf is activated and Samba is reloaded.
  If a change is faulty, nothing is applied.

The menus
  1 Shares    Shared folders and who may access them.
  2 Users     Accounts used to sign in from Windows.
  3 Groups    Combine several users (e.g. "family").
  4 Global    Server name, network, security, logging.
  5 Windows   Show the server under "Network" in Explorer (wsdd).
  6 Status    Services, connected computers, sign-ins, repair.
  7 Backup    Backups (USB, cloud), earlier settings.
  8 Disks     Mount USB disks/SSDs, free space, usage.
  9 Language  Language of the interface (Deutsch / English).
  0 About     Version, license (GPL-3.0), disclaimer.

Typical procedure
  0. Mount a data disk, e.g. at /mnt/data      (menu 8)
  1. Create users                              (menu 2)
  2. Optionally create a group, add users      (menu 3)
  3. Create a share and grant permissions      (menu 1)
  4. Windows: open \\<server>\<share> in Explorer and sign in
     with user name + Samba password.

Keys
  Arrow keys  move                Enter      select
  Space       tick / untick       Tab        to the buttons
  ESC         back                Page up/down  scroll

Important files
  /etc/hortl/config.json        settings of hortl
  /etc/samba/smb.conf           generated, do not edit!
  /etc/samba/hortl.local.conf   own additions (optional)
  /var/backups/hortl/           earlier versions of the configuration
"""

SHARES = r"""
SHARES

A share is a folder on the server that is shared on the network.
On Windows it appears as \\<server>\<share-name>.

List
  Each line shows name, path, type (private/public) and the
  number of permitted users. Select = edit.
  "+" creates a new share.

New share - the steps
  1. Name       The name of the share on Windows.
  2. Path       Folder on the server, suggestion /srv/<name>.
                Data belongs on a separate USB disk/SSD rather than
                on the system disk - hortl warns in that case.
  3. Type       private  = permitted users only
                public   = guests without a password as well
  4. Permissions  per user/group: read or read + write
  If the folder is missing, hortl creates it and sets the rights.

How the permissions work
  All Samba users belong to the Linux group "smbdata". Share
  folders belong to root:smbdata, new files to the group smbdata.
  WHO may do WHAT is controlled by Samba alone, via the share
  permissions.

Delete
  Removes only the share. Folder and files are kept.
"""

SHARE_EDIT = r"""
EDIT SHARE

Permissions     Who may read, who may write (see the help there).
Type            private or public (guests read / write).
Description     Comment that Windows shows in the details view.
Path            Another folder on the server. The files are NOT
                moved - only the share points somewhere else.
Name            New name on Windows. Mapped drives must be
                reconnected on Windows afterwards.
Visibility      Hidden shares do not appear in the server's list,
                but can be reached via \\server\name.
Additional options
                Own smb.conf lines for this share only,
                e.g. "veto files = /*.tmp/" (for experts).
Folder permissions
                Sets the group smbdata and the folder permissions
                again - helps when users see "Access denied".
                Optionally for all contained files as well.
Delete          Removes the share; the data is kept.

Every change is checked and activated immediately.
"""

ACCESS = r"""
PERMISSIONS OF A SHARE

For each entry you choose one of three levels:
  - no access      The share is locked for them.
  - read           Open and copy files.
  - read + write   Additionally create, change, delete.

Entries
  All Samba users      applies to every Samba user, including
                       ones created later.
  Group <name>         applies to all members of the group.
  User <name>          applies to exactly this user.

If someone has permissions through several entries, the higher
one applies (read + write beats read).

Public shares: guests automatically have the level chosen for the
type. Here you additionally grant permissions to signed-in users,
e.g. guests read, "anna" may write.

">> Save permissions" applies the changes,
"Cancel" discards them.
"""

USERS = r"""
USERS

Windows computers sign in to the shares with user name and Samba
password. The Samba password is independent of the Linux password.

Kinds of users
  Samba user  created by hortl. Linux account without login
              and without home directory - for shares only.
  Linux user  existing account (e.g. your own login) that has
              additionally been enabled for Samba.

Entries
  +  Create a new user: name, password (2x), groups.
  L  Enable an existing Linux user for Samba.
  D  Service accounts: programs on the server (Paperless,
     Nextcloud, Jellyfin, ...) may access the files of the shares.
     See the help there.

New users have no access to any share yet. You grant permissions
under 1 Shares -> <share> -> Permissions (directly or via groups).

Signing in on Windows
  Explorer: \\<server>\<share>  ->  user name and password.
  Tick "Remember my credentials" so that Windows keeps them.
"""

USER_EDIT = r"""
EDIT USER

Password     New Samba password (at least 8 characters). Sign-ins
             saved on Windows must be renewed afterwards
             (Control Panel -> Credential Manager).
Groups       Tick/untick group memberships. Permissions of a
             group apply to the user immediately.
Lock         Prevent sign-in temporarily without deleting
             anything. "Unlock" allows it again.
Delete       Removes the user from all permissions and groups
             and deletes the Samba access. A Linux account created
             by hortl is deleted as well, one that existed before
             (e.g. your own login) is kept.
             Files on the shares are always kept.
"""

GROUPS = r"""
GROUPS

Groups combine users. Permissions you give a group on a share
apply to all members.

Example
  Group "family" with anna, ben, clara
  Share "photos": group family = read + write
  -> Just add new family members to the group, done.

Entries
  +  Create a new group and tick its members.
     If a Linux group of the same name already exists, it can be
     taken over ("Linux group").

Technically these are normal Linux groups; in the smb.conf they
appear as "@group".
"""

GROUP_EDIT = r"""
EDIT GROUP

Members      Tick/untick users. Takes effect immediately on all
             shares where the group has permissions.
Delete       Removes the group from all share permissions. Members
             lose the access they had ONLY through this group.
             A Linux group created by hortl is deleted, a group
             that was taken over ("Linux group") is kept.
"""

GLOBAL = r"""
GLOBAL SETTINGS

These settings apply to the whole Samba server, not to individual
shares.

Name            Workgroup, server name and description.
Network         NetBIOS, network interfaces, allowed computers.
Security        Minimum SMB version, encryption, signing.
Compatibility   Optimization for Macs, block helper files.
Logging         How detailed Samba logs, sign-ins.
More            Own smb.conf lines for [global] (for experts).

Recommendation for a home network with current Windows computers
  NetBIOS off + wsdd (menu 5), access from the home network only,
  minimum protocol SMB2 (SMB3 if no old devices need access),
  log sign-ins.

Some network changes restart Samba. Connected computers are
disconnected briefly - hortl asks first.
"""

GLOBAL_NAME = r"""
SERVER NAME

Workgroup     Windows uses "WORKGROUP" by default - only change it
              if your computers use a different workgroup.
Server name   Name on the network (NetBIOS name, max. 15 chars).
              Empty = host name of the server.
              On Windows: \\<server name>
Description   Comment about the server; "%h" stands for the host
              name.
"""

GLOBAL_NETWORK = r"""
NETWORK

NetBIOS
  Old name and discovery protocol (service nmbd, ports 137-139).
  Current Windows versions do not need it; the display under
  "Network" is handled by wsdd (menu 5). Switching it off reduces
  the attack surface - only very old devices still need NetBIOS.

Interfaces
  On which network cards Samba is reachable (e.g. only eth0,
  not WLAN or VPN). Nothing ticked = all.

Access (allowed computers)
  all           no restriction
  home network  only computers from the server's networks
                (detected automatically, e.g. 192.168.178.0/24,
                plus IPv6 fe80::/10)
  own list      addresses/networks entered by you
  Rejected computers get "Access denied". Public IPv6 addresses
  are not included in the home network because the provider
  changes them.
"""

GLOBAL_SECURITY = r"""
SECURITY

SMB1 is always switched off (insecure, e.g. WannaCry).

Minimum protocol  Oldest allowed SMB version.
  SMB2      Windows 7 and newer (default, most compatible)
  SMB3      Windows 8+, macOS, Linux - recommended without old
            devices
  SMB3.1.1  only Windows 10/11 and current macOS
  Old media players, scanners or printers may no longer have
  access if the version is too high.

Encryption  Encrypts the data transfer (SMB3).
  default     the client decides
  preferred   encrypt if the client can
  required    only encrypted connections
  Noticeably costs performance on small devices such as a
  Raspberry Pi; usually unnecessary in a home network.

Signing  Protects against tampered data packets. Costs a little
  performance; Windows 11 signs anyway.
"""

GLOBAL_COMPAT = r"""
COMPATIBILITY

macOS optimization
  Activates the Samba module "fruit": faster folder views in the
  Finder, correct Mac metadata and resources. Needs a file system
  with extended attributes (ext4, btrfs, xfs) - not exFAT/NTFS.
  If the module is missing, hortl offers to install
  "samba-vfs-modules". Samba is restarted for this.

Block system files
  Prevents helper files such as ._*, .DS_Store (macOS) and
  Thumbs.db (Windows) from ending up on the shares. Existing files
  are not deleted.
"""

GLOBAL_LOGGING = r"""
LOGGING

Log files are in /var/log/samba/ (one file per computer).

Log level
  0  errors only (default)       2  more detailed
  1  important events            3  very detailed (troubleshooting)
  Higher levels quickly create large files - set it back to 0
  after troubleshooting.

Sign-ins
  Logs every sign-in with result, user and computer.
  This way you spot wrong passwords or unknown access attempts.

Show
  Compact list of the logged sign-ins, e.g.
    OK               anna      from 192.168.178.30
    WRONG_PASSWORD   ben       from 192.168.178.31
"""

OPTIONS = r"""
OWN OPTIONS

Here you enter additional smb.conf lines that hortl does not
offer in its menus - in the format  option = value

Examples [global]
  server multi channel support = yes
  socket options = TCP_NODELAY
Examples share
  veto files = /*.tmp/*.bak/
  hide files = /desktop.ini/

How it works
  +                add an option
  <option>         change the value or delete the option
  >> Save          apply (checked with testparm)
  Cancel           discard all changes

Own options come after hortl's settings and therefore take
precedence. If you override a setting that hortl sets itself,
it asks first.
Invalid options are rejected by testparm; then everything stays
as it was.
"""

STATUS = r"""
STATUS

Overview      Samba version, running services (smbd, nmbd, wsdd)
              and all shares - missing folders are marked -
              as well as the free disk space.
Clients       Which computers are connected and which files are
              open right now (smbstatus).
Sign-ins      Logged sign-in attempts (must be switched on under
              4 Global -> Logging).
Check         Checks the active smb.conf with testparm.
Show          Shows the smb.conf generated by hortl.
Repair        Sets the group smbdata and the permissions of all
              share folders again, optionally for all contained
              files. Helps when users see "Access denied" despite
              having permission, e.g. after copying files as root
              or through other programs.
"""

BACKUP = r"""
BACKUP

Backup
  Backs up the contents of the shares automatically and encrypted
  to a USB disk and/or to the cloud. Several snapshots are kept,
  so that files deleted or changed by mistake can be restored
  as well.

Configuration
  Before every change hortl saves its settings (the last 10
  versions). Here you restore an earlier version of shares,
  permissions, global settings and backup jobs. User accounts and
  passwords are not changed by this.
"""

CONFIG_BACKUP = r"""
RESTORE AN EARLIER CONFIGURATION

Each entry is the version BEFORE a change. After selecting one:
  Show       shows the smb.conf of that time
  Restore    activates this version again

When restoring, the current version is saved first as well - so
the step can be undone.

Not included are user accounts and passwords as well as the files
in the shares. The original file from before hortl is stored in
/var/backups/hortl/smb.conf.original.
"""

DATABACKUP = r"""
BACKUP

hortl backs up the shares encrypted with "restic" (AES-256) or,
on a USB disk, optionally as open folders with "rsync".
Every backup contains several snapshots (versions):
if a file is deleted or encrypted e.g. by ransomware, the earlier
version is kept.

Targets
  USB disk    Folder on a mounted disk. The backup only runs if
              exactly this disk is mounted - it never writes to
              the system disk.
              Encrypted: folder hortl-backup (restic).
              Open: folder hortl-sicherung. Every snapshot is a
              normal folder <date>/<share>, readable without a key
              and without hortl (disk on a Linux computer; Windows
              cannot read ext4 out of the box).
              Unchanged files use space only once.
              Please do not change or delete anything in there.
  Cloud       Via rclone to every service rclone knows:
              Google Drive, OneDrive, Dropbox, pCloud, Nextcloud,
              SFTP, S3, Backblaze B2 and many more. Only
              encrypted, unreadable files are stored in the cloud.

Entries
  <name>         operate and configure the backup
  +              set up a new backup
  Connections    show, test, remove cloud accounts
  Programs       check and install restic/rclone

Automatic
  Every backup runs daily or on Sundays at the set time.
  If the server was off,
  it is run later. Old snapshots are removed on Sundays according
  to the retention rule; on the 1st of the month the backup is
  checked for errors. Failed backups are shown in the main menu.

!! THE KEY !!
  Without the key NOTHING can be restored - not even from the
  cloud. Keep it separate from the server (password manager,
  printout). Show it: backup -> Key.

Command line
  sudo hortl backup status
  sudo hortl backup run <name>
  sudo hortl backup verify <name>    (test restore)
"""

JOB_EDIT = r"""
OPERATE A BACKUP

Back up now       Starts the backup immediately in the background.
                  The first backup can take hours.
Status            Target, scope, schedule, next and last run with
                  result (new/changed files, size).
Restore           Get files back from an earlier snapshot.
Test              Test restore: fetches 5 random files from the
                  newest snapshot into a scratch folder, reads them
                  completely and compares them with the originals.
                  Also runs automatically on the 1st of every
                  month. The shares are not touched.
Shares            All shares (including future ones) or a
                  selection; optionally the Samba/hortl
                  configuration.
Schedule          Daily or on Sundays, start time (HH:MM).
Retention         How many snapshots are kept, e.g. 7 4 12 = one
                  each of the last 7 days, 4 weeks and 12 months.
Upload limit      (cloud) limits the upload speed so that the
                  internet connection is not slowed down.
Pause             Stops the automatic backup; "Resume" starts it
                  again. Backing up manually remains possible.
Share             (openly readable) Shows the backup in the Windows
                  network, always read-only. Whoever has access
                  sees the files of all backed-up shares.
Key               Shows the key - keep it safe!
Log               Output of the last runs (journalctl).
Delete            Ends the automatic backup. Backed-up data and
                  key are kept.
"""

RESTORE = r"""
RESTORE

1. Choose a snapshot  Date and time of the backup (newest at top).
2. Choose a share     From which share something should be restored.
3. What               Subfolder or file relative to the share, e.g.
                      "Photos/2024" - empty = the whole share.

The result always goes into a NEW folder in the same share:
  Restored_<date>
Existing files are never overwritten. On Windows you can then
compare the files at your leisure and copy them back.

The whole share needs enough free space - the files then exist
twice.
"""

USB_SELECT = r"""
CHOOSE A USB DISK

All mounted disks except the system disk are shown, with device,
file system and free space.

The backup is stored on the disk in the folder hortl-backup
(encrypted) or hortl-sicherung (openly readable).
hortl remembers the identifier (UUID) of the disk and only backs
up if exactly this disk is mounted.

Disk missing from the list?
  Connect and mount it, e.g.
    sudo mkdir -p /mnt/backup
    sudo mount /dev/sda1 /mnt/backup
  ("lsblk" shows the device names.)

So that the disk is there again after a reboot, hortl offers an
entry in /etc/fstab (with "nofail", the server then also starts
without the disk).
"""

CLOUD_SELECT = r"""
CLOUD CONNECTIONS

A connection is rclone's access to your cloud account. It is set
up once and can be used by several backups. Stored in
/etc/hortl/rclone.conf (readable by root only). restic encrypts
the data itself on the server already - the service only sees
unreadable files.

Google Drive, Dropbox, pCloud
  Easiest by link: start hortl from your PC like this
    ssh -t -L 53682:localhost:53682 <user>@<server> "sudo hortl"
  The link shown leads to the sign-in, there is nothing to copy.
  Or on a Windows PC unpack rclone (rclone.org/downloads) and run
    .\rclone.exe authorize "drive"     (or "dropbox", "pcloud")
  sign in in the browser and paste the block between ---> and
  <--- into the terminal.

Nextcloud / ownCloud / WebDAV
  WebDAV address, user name and password (for Nextcloud
  preferably an app password).

SFTP server
  NAS, Hetzner Storage Box (port 23), your own server:
  address, port, user, password.

OneDrive and all other services (more than 70: S3, Backblaze B2,
MEGA, Box, Proton Drive, Koofr, ...)
  PC         Set it up on a PC with ".\rclone.exe config", then
             print it with ".\rclone.exe config show <name>"
             and paste the section starting at [name] here.
  Wizard     rclone's wizard runs directly in the terminal.
             Answer "Use web browser ...?" with n and run the
             displayed "rclone authorize" command on your PC.

Passwords are stored obscured in the rclone.conf
(rclone obscure).
"""

SERVICES = r"""
SERVICE ACCOUNTS

Programs on the server (Paperless, Nextcloud, Jellyfin, Syncthing,
...) run under their own Linux account. So that they can read and
write files of the shares, hortl adds this account to the group
"smbdata" - which owns all share folders.

Good to know
  - A service account gets access to the files of ALL shares.
    The permissions per share only apply to sign-ins over the
    network, not to programs on the server.
  - The group only takes effect after the program restarts.
    If there is a systemd service of the same name, hortl offers
    to restart it.
  - The program should work with umask 002 so that its new files
    are writable for the group. Otherwise Windows users can only
    read them (remedy: 6 Status -> Repair).
  - A service account can NOT sign in over the network.

Entries
  <name>   Account with access. Select = revoke access.
           "(entered manually)": was added to smbdata outside
           of hortl.
  +        Choose an account; known services are at the top.
           Under "=" a name can be typed in.
  Docker   Containers have no account on the server. They get
           access via the group ID (GID) of smbdata, e.g.
           group_add: ["1001"] or USERMAP_GID for Paperless.
           The entry shows the matching values to copy.
"""

DISKS = r"""
DISKS

Data belongs on a separate USB disk or SSD, not on the system disk
(on a Raspberry Pi: the SD card, which is small, slow and wears out
when written to). Here you mount disks permanently and keep an eye
on the free space.

Overview     All disks with size, file system, name, folder,
             free space and the shares/backups on them.
Mount        Mount a disk with a file system permanently, e.g.
             at /mnt/data. It then appears there after every
             reboot as well. Create shares as subfolders,
             e.g. /mnt/data/photos.
Prepare      Format a new or empty disk. DELETES ALL DATA on
             the disk. Then mount it directly.
Unmount      Remove a disk safely (before unplugging!) or cancel
             the automatic mounting permanently.
Usage        How much space each share uses (can take a while
             with very many files).

Warning when space runs low
  If a disk with shares is at least 90 % full, the note
  "(!) Low disk space" appears in the main menu and here.

Safety
  The system disk (SD card or boot SSD) is never offered for
  formatting, its system partitions never for unmounting. An
  additional data partition on the boot SSD (e.g.
  /dev/nvme0n1p3) can be mounted, though. Before every change
  to /etc/fstab the old file is saved as /etc/fstab.hortl.bak.
"""

DISK_MOUNT = r"""
MOUNT A DISK

Disks with a file system that are not mounted anywhere yet are
offered. Your disk is missing: connect it, wait a few seconds,
open the menu again. If it is empty (no file system),
"Prepare" it first.

Procedure
  1. Choose a folder, e.g. /mnt/data (under /mnt, /media, /srv).
  2. hortl enters the disk into /etc/fstab by its UUID.
     The UUID does not change, even if the disk is plugged into
     another USB port.
  3. The disk is mounted immediately. If that fails,
     /etc/fstab is restored automatically.
  4. Optionally create a share on the disk right away.

The option "nofail" makes sure that the server starts normally
without the disk as well - only the shares on it are missing then.

File systems
  ext4         recommended, full Linux permissions.
  exFAT, NTFS, FAT32
               Windows/Mac disks. They work, but without Linux
               permissions: everything belongs to the group
               smbdata. Who may do what is still controlled by
               Samba. NTFS may need the package ntfs-3g (offered).
"""

DISK_FORMAT = r"""
PREPARE A DISK (FORMAT)

WARNING: All data on the chosen disk will be deleted!

Only whole disks that are not the system disk and of which
nothing is mounted are offered.

Procedure
  1. Choose the disk.
  2. Choose the file system:
       ext4   recommended for disks that stay on the server.
       exFAT  if the disk should also be connected directly to
              Windows/Mac.
  3. Give it a name (e.g. data).
  4. Type the device name to confirm (e.g. sda).
  5. hortl deletes old partitions, creates one new partition
     spanning the whole disk and formats it.
  6. Then hortl offers to mount it.

With ext4 no space is reserved for root (-m 0) - so on a pure
data disk the whole space is available.
"""

DISK_UNMOUNT = r"""
UNMOUNT A DISK

Always unmount a disk before unplugging it - otherwise files can
be damaged.

Remove safely
  Unmounts the disk now. At the next start it is mounted again
  if it is connected.
Permanently
  Unmounts and removes the entry from /etc/fstab. The disk is no
  longer mounted automatically.
"Disk missing"
  Entry in /etc/fstab whose disk is not connected. Can be removed
  here.

If shares or backups are on the disk, you are warned: the shares
are then unavailable, the backups fail. If the disk is still in
use (open files), hortl can stop Samba briefly - connected
computers are disconnected.

The data on the disk stays unchanged in any case.
"""
