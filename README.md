# Easy File Server

*Concept by Ralph Schnackenberg and Design by "claude"*

Samba auf dem Raspberry Pi im Stil von `raspi-config` einrichten: Shares, Benutzer,
Gruppen und Zugriffsrechte über Menüs anlegen, ändern und löschen. Die `smb.conf`
wird automatisch erzeugt, geprüft, gesichert und Samba neu geladen.

Der Befehl auf dem Pi heißt weiterhin `smb-config`. Details zum Aufbau: [SPEC.md](SPEC.md)

## Installation

Projektordner auf den Pi kopieren, z. B. von Windows aus:

```powershell
scp -r D:\Claude\smb-config pi@raspberrypi:~/
```

Auf dem Pi:

```sh
cd ~/smb-config
chmod +x install.sh uninstall.sh
sudo ./install.sh
```

Das Skript installiert bei Bedarf (nach Rückfrage) `samba`, `whiptail` und `wsdd`.

### Updates per Git über SSH (empfohlen)

Einmal einrichten (fragt einmal das Pi-Passwort und ggf. das sudo-Passwort):

```powershell
powershell -ExecutionPolicy Bypass -File .\setup-pi.ps1 -User <name-auf-dem-pi>
```

Danach bringt jedes Update den zuletzt **committeten** Stand auf den Pi und installiert ihn:

```powershell
powershell -ExecutionPolicy Bypass -File .\deploy.ps1
```

Auf dem Pi liegt das Repository in `~/easy-file-server`; `git push` aktualisiert die Dateien dort
direkt (`receive.denyCurrentBranch updateInstead`).

## Benutzung

```sh
sudo smb-config            # normal
smb-config --dry-run       # Probelauf: ändert nichts, zeigt die Befehle am Ende an
```

Typischer Ablauf:

1. **2 Benutzer** → `+` → z. B. `anna` mit Passwort anlegen
2. **3 Gruppen** → `+` → z. B. `familie`, Mitglieder ankreuzen (optional)
3. **1 Shares** → `+` → Name `daten`, Pfad `/srv/daten`, Rechte vergeben
4. Unter Windows: `\\<pi-name>\daten`, Anmeldung mit `anna` und dem Samba-Passwort

Bedienung: Pfeiltasten, Enter = auswählen, Leertaste = ankreuzen, Tab = Buttons, ESC = zurück.

**Hilfe:** Jedes Menü erklärt im Kopf kurz seine Aufgabe. Der letzte Eintrag **`? Hilfe`**
beschreibt ausführlich alle Funktionen des Menüs und wie sie arbeiten.

### Globale Einstellungen (Menü 4)

| Bereich | Einstellungen |
|---|---|
| Name | Workgroup, Servername, Beschreibung |
| Netzwerk | NetBIOS aus (`disable netbios`), nur bestimmte Schnittstellen, nur Heimnetz/eigene Adressen (`hosts allow`) |
| Sicherheit | Mindestprotokoll (SMB2/SMB3/SMB3.1.1), Verschlüsselung, Signierung |
| Kompatibilität | macOS-Optimierung (`vfs_fruit`), Hilfsdateien wie `.DS_Store`/`Thumbs.db` blockieren |
| Protokoll | Log-Level, Anmeldungen protokollieren (anzeigen unter *6 Status → Anmeldungen*) |
| Weitere | beliebige eigene `option = wert`-Zeilen für `[global]` |

Empfehlung für ein typisches Heimnetz mit aktuellen Windows-Rechnern:
NetBIOS **aus** + wsdd (Menü 5), Zugriff **nur Heimnetz**, Mindestprotokoll **SMB2**
(SMB3, wenn keine alten Geräte zugreifen), Anmeldungen **protokollieren**.

### Datensicherung (Menü 7 Backup → Datensicherung)

Automatische, **verschlüsselte** Sicherung der Shares mit [restic](https://restic.net):

- **USB-Platte**: Platte einhängen (z. B. unter `/mnt/backup`), dann `+` → *USB-Platte*.
  Die Sicherung läuft nur, wenn genau diese Platte eingehängt ist.
- **pCloud**: `+` → *pCloud*. Einmalig am Windows-PC
  [rclone](https://rclone.org/downloads/) entpacken und `.\rclone.exe authorize "pcloud"`
  ausführen, den ausgegebenen Block in smb-config einfügen.

Die Sicherung läuft täglich zur gewählten Uhrzeit (wird nachgeholt, wenn der Pi aus war),
alte Stände werden nach der Aufbewahrungsregel entfernt (Standard: 7 Tage, 4 Wochen, 12 Monate).
Wiederherstellen legt immer einen neuen Ordner `Wiederhergestellt_<datum>` im Share an.

> **Den Schlüssel unbedingt getrennt vom Pi aufbewahren** (wird nach dem Einrichten angezeigt,
> später unter *Schlüssel*). Ohne ihn sind die Sicherungen nicht lesbar.

Auf der Kommandozeile:

```sh
sudo smb-config backup status
sudo smb-config backup run usb
journalctl -u smb-config-backup@usb      # Log
```

### Datenträger (Menü 8)

- **Einbinden:** USB-Platte/SSD dauerhaft einhängen, z. B. unter `/mnt/daten` (Eintrag per UUID in
  `/etc/fstab` mit `nofail` – der Pi startet auch ohne Platte). Danach direkt einen Share anlegen.
- **Vorbereiten:** neue Platte als ext4 (empfohlen) oder exFAT formatieren – löscht alles, Bestätigung
  durch Eintippen des Gerätenamens. Die Systemplatte wird nie angeboten.
- **Aushängen:** sicher entfernen oder Einbindung dauerhaft aufheben.
- **Übersicht / Belegung:** freier Platz pro Platte und Platz pro Share. Ab 90 % Belegung warnt das
  Hauptmenü.

### Dienstkonten (Menü 2 → D)

Programme wie Paperless, Nextcloud oder Jellyfin bekommen Dateizugriff auf die Shares, indem ihr
Linux-Konto in die Gruppe `smbdata` aufgenommen wird. Für Docker-Container zeigt der Eintrag
*Docker* die GID von `smbdata` und Beispiele (`group_add`, `USERMAP_GID`).

## Wichtige Dateien

| Datei | Zweck |
|---|---|
| `/etc/smb-config/config.json` | Konfiguration von smb-config (Quelle der Wahrheit) |
| `/etc/samba/smb.conf` | wird erzeugt – nicht von Hand bearbeiten |
| `/etc/samba/smb-config.local.conf` | eigene Zusatzoptionen für `[global]` (optional, wird eingebunden) |
| `/var/backups/smb-config/` | Sicherungen der Konfiguration (letzte 10) + `smb.conf.original` |
| `/etc/smb-config/backup/<job>.key` | Schlüssel der Datensicherung – **zusätzlich extern aufbewahren!** |
| `/etc/smb-config/rclone.conf` | pCloud-Zugang (rclone) |
| `/var/lib/smb-config/backup-<job>.json` | Ergebnis des letzten Sicherungslaufs |
| `/etc/fstab.smb-config.bak` | Stand der fstab vor der letzten Änderung durch Menü 8 |

## Rechte-Modell

Alle Samba-Benutzer sind Mitglied der Linux-Gruppe `smbdata`. Share-Ordner gehören
`root:smbdata` (privat `2770`, öffentlich `2775`). Wer was darf, regelt
ausschließlich Samba (`valid users`, `write list`). Gibt es Probleme mit Rechten
in bestehenden Ordnern: **6 Status → Reparieren**.

## Entwicklung / Tests

Die Tests laufen ohne Pi und ohne root (auch unter Windows):

```powershell
python -m unittest discover -s tests -v
```

## Deinstallation

```sh
sudo ./uninstall.sh
```

Samba läuft mit der zuletzt erzeugten `smb.conf` weiter; Benutzer, Shares und
Sicherungen bleiben erhalten.
