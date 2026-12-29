# hortl

[![CI](https://github.com/hortl/hortl/actions/workflows/ci.yml/badge.svg)](https://github.com/hortl/hortl/actions/workflows/ci.yml) [![Release](https://img.shields.io/github/v/release/hortl/hortl)](https://github.com/hortl/hortl/releases) [![License: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0--or--later-blue)](LICENSE)

🇬🇧 [English version](README.md)

Samba auf Debian (Debian, Ubuntu, Raspberry Pi OS) im Stil von `raspi-config` einrichten –
läuft auf jedem Server mit `apt`, besonders gut auf dem Raspberry Pi: Shares, Benutzer,
Gruppen und Zugriffsrechte über Menüs anlegen, ändern und löschen. Die `smb.conf`
wird automatisch erzeugt, geprüft, gesichert und Samba neu geladen.

Befehl auf dem Server: `sudo hortl`. Website: <https://hortl.de> · Kontakt: support@hortl.de. Details zum Aufbau: [SPEC.md](SPEC.md)

Frühere Namen: `smb-config` (bis 1.4.0) und `filebox` (bis 2.0.1). `install.sh` erkennt eine
solche Installation und zieht Einstellungen, Schlüssel, Sicherungs-Timer und fstab-Einträge nach
Rückfrage auf `hortl` um.

## Installation

**One-Click** (auf dem Server, braucht nur `curl`):

```sh
curl -fsSL https://hortl.de/install | sudo sh
```

`get.sh` lädt den aktuellen Stand als Archiv, ruft `install.sh` auf und räumt danach auf.
Ein Update ist derselbe Befehl. Optionen:

| Aufruf | Wirkung |
|---|---|
| `... \| sudo sh -s -- --yes` | ohne Rückfragen, fehlende Pakete werden installiert |
| `... \| sudo HORTL_REF=v2.4.0 sh` | bestimmte Version (Tag oder Branch) |
| `HORTL_REPO=name/hortl` | anderes GitHub-Repository (Fork) |
| `HORTL_URL=https://.../hortl.tar.gz` | Archiv von einer eigenen Adresse |

**Aus dem Quellcode-Archiv:**

```sh
mkdir hortl && cd hortl
curl -fsSL https://hortl.de/download/hortl-latest.tar.gz | tar -xz --strip-components=1
sudo ./install.sh          # --yes: ohne Rückfragen
```

`install.sh` installiert bei Bedarf (nach Rückfrage) `samba`, `whiptail` und `wsdd`.

Die vollständige Benutzer-Dokumentation (HTML, z. B. für WordPress) liegt in
[docs/hortl-dokumentation.html](docs/hortl-dokumentation.html).

### Entwicklung: Updates vom Windows-PC per Git über SSH

Einmal einrichten (fragt einmal das Server-Passwort und ggf. das sudo-Passwort):

```powershell
powershell -ExecutionPolicy Bypass -File .\setup-pi.ps1 -User <name-auf-dem-pi>
```

Danach bringt jedes Update den zuletzt **committeten** Stand auf den Server und installiert ihn:

```powershell
powershell -ExecutionPolicy Bypass -File .\deploy.ps1
```

Auf dem Server liegt das Repository in `~/hortl`; `git push` aktualisiert die Dateien dort
direkt (`receive.denyCurrentBranch updateInstead`).

## Benutzung

```sh
sudo hortl            # normal
hortl --dry-run       # Probelauf: ändert nichts, zeigt die Befehle am Ende an
sudo hortl apply      # smb.conf und Sicherungs-Timer ohne Menü neu erzeugen
```

Typischer Ablauf:

1. **2 Benutzer** → `+` → z. B. `anna` mit Passwort anlegen
2. **3 Gruppen** → `+` → z. B. `familie`, Mitglieder ankreuzen (optional)
3. **1 Shares** → `+` → Name `daten`, Pfad `/srv/daten`, Rechte vergeben
4. Unter Windows: `\\<server>\daten`, Anmeldung mit `anna` und dem Samba-Passwort

Bedienung: Pfeiltasten, Enter = auswählen, Leertaste = ankreuzen, Tab = Buttons, ESC = zurück.

**Sprache:** Deutsch und Englisch. Beim ersten Start wählbar, später unter **9 Sprache**.
Weitere Sprachen lassen sich ohne Programmierkenntnisse ergänzen (siehe *Übersetzen*).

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
  Die Sicherung läuft nur, wenn genau diese Platte eingehängt ist. Seit 2.4 wahlweise auch **offen
  lesbar** (rsync, ein Ordner je Stand, unveränderte Dateien belegen nur einmal Platz).
- **Cloud** (seit 2.0 jeder Dienst, den [rclone](https://rclone.org) kennt): `+` → *Cloud-Speicher*.
  - Google Drive, Dropbox, pCloud: am einfachsten per Link, dafür hortl vom PC aus mit Tunnel starten:
    `ssh -t -L 53682:localhost:53682 <benutzer>@<server> "sudo hortl"`. Oder am Windows-PC [rclone](https://rclone.org/downloads/) entpacken,
    `.\rclone.exe authorize "drive"` (bzw. `dropbox`, `pcloud`) ausführen, Block in hortl einfügen.
  - Nextcloud/ownCloud/WebDAV und SFTP (NAS, Hetzner Storage Box): Adresse, Benutzer, Passwort.
  - OneDrive und alle weiteren (S3, Backblaze B2, MEGA, Box, …): am PC mit `rclone config` einrichten
    und die Ausgabe von `rclone config show <name>` einfügen – oder den rclone-Assistenten auf dem
    Server starten.
  - Verbindungen testen/entfernen: *Datensicherung → Verbindungen*. Passwörter werden mit
    `rclone obscure` (über stdin) verschleiert gespeichert.

Die Sicherung läuft täglich oder wöchentlich (sonntags) zur gewählten Uhrzeit (wird nachgeholt, wenn der Server aus war),
alte Stände werden nach der Aufbewahrungsregel entfernt (Standard: 7 Tage, 4 Wochen, 12 Monate).
Wiederherstellen legt immer einen neuen Ordner `Wiederhergestellt_<datum>` im Share an.

**Probe-Wiederherstellung** (*Testen* im Sicherungsjob, automatisch am 1. jedes Monats): hortl
holt 5 zufällige Dateien aus dem neuesten Stand in einen Arbeitsordner, liest sie vollständig und
vergleicht sie bitgenau mit den seither unveränderten Originalen. An den Shares ändert sich nichts.

> **Den Schlüssel unbedingt getrennt vom Server aufbewahren** (wird nach dem Einrichten angezeigt,
> später unter *Schlüssel*). Ohne ihn sind die Sicherungen nicht lesbar.

Auf der Kommandozeile:

```sh
sudo hortl backup status
sudo hortl backup run usb
sudo hortl backup verify usb       # Probe-Wiederherstellung
journalctl -u hortl-backup@usb      # Log
```

### Datenträger (Menü 8)

- **Einbinden:** USB-Platte/SSD dauerhaft einhängen, z. B. unter `/mnt/daten` (Eintrag per UUID in
  `/etc/fstab` mit `nofail` – der Server startet auch ohne Platte). Danach direkt einen Share anlegen.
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
| `/etc/hortl/config.json` | Konfiguration von hortl (Quelle der Wahrheit) |
| `/etc/samba/smb.conf` | wird erzeugt – nicht von Hand bearbeiten |
| `/etc/samba/hortl.local.conf` | eigene Zusatzoptionen für `[global]` (optional, wird eingebunden) |
| `/var/backups/hortl/` | Sicherungen der Konfiguration (letzte 10) + `smb.conf.original` |
| `/etc/hortl/backup/<job>.key` | Schlüssel der Datensicherung – **zusätzlich extern aufbewahren!** |
| `/etc/hortl/rclone.conf` | Cloud-Verbindungen (rclone) |
| `/var/lib/hortl/backup-<job>.json` | Ergebnis des letzten Sicherungslaufs |
| `/var/lib/hortl/verify-<job>.json` | Ergebnis der letzten Probe-Wiederherstellung |
| `/etc/fstab.hortl.bak` | Stand der fstab vor der letzten Änderung durch Menü 8 |

## Rechte-Modell

Alle Samba-Benutzer sind Mitglied der Linux-Gruppe `smbdata`. Share-Ordner gehören
`root:smbdata` (privat `2770`, öffentlich `2775`). Wer was darf, regelt
ausschließlich Samba (`valid users`, `write list`). Gibt es Probleme mit Rechten
in bestehenden Ordnern: **6 Status → Reparieren**.

## Entwicklung / Tests

Die Tests laufen ohne Server und ohne root (auch unter Windows):

```powershell
python -m unittest discover -s tests -v
```

## Übersetzen

Die Originaltexte im Code sind deutsch und als `_("...")` markiert. Übersetzungen liegen im
gettext-Format in `hortl/locale/<sprache>.po` (z. B. mit [Poedit](https://poedit.net) bearbeitbar),
die Hilfetexte der Menüs in `hortl/help_<sprache>.py`.

```sh
python tools/i18n.py new fr      # neue Sprache anlegen
python tools/i18n.py update      # neue Texte aus dem Code in alle .po-Dateien übernehmen
python tools/i18n.py check       # Vollständigkeit und Platzhalter prüfen
```

Fehlt eine Übersetzung, erscheint der deutsche Text. Platzhalter wie `{name}` müssen erhalten bleiben.

## Deinstallation

```sh
sudo /opt/hortl/uninstall.sh
```

Samba läuft mit der zuletzt erzeugten `smb.conf` weiter; Benutzer, Shares und
Sicherungen bleiben erhalten.

## Mitmachen

hortl ist ein Gemeinschaftsprojekt, jeder Beitrag hilft:

- **Fragen, Erfahrungen, Ideen:** [GitHub Discussions](https://github.com/hortl/hortl/discussions)
- **Fehlerberichte:** [Issues](https://github.com/hortl/hortl/issues/new/choose)
- **Code, Doku, Übersetzungen:** siehe [CONTRIBUTING.md](CONTRIBUTING.md); ein guter Einstieg sind
  Issues mit dem Label [`good first issue`](https://github.com/hortl/hortl/labels/good%20first%20issue)
- **Sicherheitslücken:** bitte vertraulich melden, siehe [SECURITY.md](SECURITY.md)

Deutsch und Englisch sind gleichermaßen willkommen. Kontakt: support@hortl.de.
Wenn dir hortl nützt, hilft ein ⭐ auf GitHub anderen, es zu finden.

## Lizenz und Haftungsausschluss

hortl ist freie Software unter der **GNU General Public License, Version 3 oder neuer**
(`GPL-3.0-or-later`, siehe [LICENSE](LICENSE)). Du darfst es nutzen, verändern und weitergeben;
veränderte Fassungen müssen unter derselben Lizenz offenbleiben.

**hortl wird OHNE JEDE GEWÄHRLEISTUNG bereitgestellt**, auch ohne die Gewährleistung der
Marktreife oder der Eignung für einen bestimmten Zweck. Die Nutzung erfolgt auf eigene
Verantwortung. hortl ändert Systemdateien (`smb.conf`, `/etc/fstab`, Benutzerkonten),
formatiert auf Wunsch Datenträger und richtet Datensicherungen ein – Fehler können zu
Datenverlust führen. Sichere deine Daten, bevor du Platten einbindest oder formatierst, und
prüfe regelmäßig, ob sich deine Sicherungen wiederherstellen lassen. Beim ersten Start muss
dieser Hinweis bestätigt werden; nachlesen lässt er sich jederzeit unter **0 Über hortl**.

Copyright © die hortl-Autoren
