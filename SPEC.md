# hortl – Spezifikation (v1)

Terminal-Tool im Stil von `raspi-config`, mit dem sich Samba auf einem Raspberry Pi
(Raspberry Pi OS / Debian) ohne Handarbeit in der `smb.conf` konfigurieren lässt:
Shares, Benutzer, Gruppen und Zugriffsrechte anlegen, ändern und löschen.

---

## 1. Entscheidungen (festgelegt)

| Thema | Entscheidung |
|---|---|
| Sprache / UI | Python 3 (≥ 3.9, nur Standardbibliothek) + `whiptail`-Dialoge |
| smb.conf | wird **vollständig** vom Tool erzeugt; bestehende Konfiguration wird beim ersten Start importiert |
| Benutzer | reine Samba-Benutzer (Linux-Konto ohne Login/Home); vorhandene Linux-Benutzer können zusätzlich für Samba freigeschaltet werden |
| Rechte | pro Share je Benutzer **oder Gruppe**: kein Zugriff / lesen / lesen + schreiben |
| Anwenden | **sofort** nach jeder gespeicherten Änderung (prüfen → schreiben → reload) |
| Sicherheit | SMB1 aus, Mindestprotokoll SMB2 |
| Extras v1 | Gast-/öffentlicher Share, Windows-Sichtbarkeit über wsdd |
| Projektort | `D:\Claude\hortl`, Installation auf dem Server per `install.sh` |

**Seit v1.1:** erweiterte globale Einstellungen (siehe 3.5), u. a. Beschränkung auf das Heimnetz
und Protokoll der Anmeldungen.

**Seit v1.2:** automatische, verschlüsselte Datensicherung auf USB-Platte und nach pCloud (siehe 3.8).
**Seit v2.0:** Cloud-Sicherung zu jedem rclone-Dienst (Job-Art `cloud`; Jobs `pcloud` aus 1.x werden beim Laden übernommen).
**Seit v2.1:** Name `hortl` (vorher `filebox`, davor `smb-config`). `install.sh` zieht ältere
Installationen um; die restic-Markierung der Stände bleibt `filebox`.
**Seit v2.2:** Oberfläche zweisprachig (Deutsch/Englisch): Originaltexte deutsch als `_("...")`,
Übersetzungen in `hortl/locale/<sprache>.po`, Hilfetexte in `help_<sprache>.py`; Sprache in
`config.json` (`language`, Altbestand = `de`), Wechsel startet hortl neu (`os.execv`).
Lizenz GPL-3.0-or-later; Haftungsausschluss muss beim ersten Start bestätigt werden
(`accepted_terms`, Version in `about.TERMS_VERSION`).

**Später (v2+):** Papierkorb pro Share, CLI-Modus für die übrigen Funktionen, Time-Machine-Shares,
Benachrichtigung bei fehlgeschlagener Sicherung (E-Mail/ntfy), weitere Sicherungsziele.

---

## 2. Architektur

```
┌──────────────┐   speichert   ┌──────────────────────────────┐
│ whiptail-UI  │ ────────────▶ │ /etc/hortl/config.json       │  ← einzige Quelle der Wahrheit
└──────────────┘               └──────────────┬───────────────┘
                                              │ render
                                              ▼
                     smb.conf.new ─▶ testparm -s ─▶ Backup alte smb.conf
                                              │ ok
                                              ▼
                     atomar nach /etc/samba/smb.conf ─▶ Ordnerrechte setzen ─▶ systemctl reload smbd
```

- **Zustandsdatei** `/etc/hortl/config.json` (root, Modus 0600). Passwörter werden hier **nie** gespeichert.
- **Passwörter** liegen ausschließlich in Sambas eigener Datenbank (`passdb.tdb`) und werden über
  `smbpasswd -s -a` gesetzt (Eingabe per stdin, nie als Kommandozeilenargument).
- **Eigene Zusätze**: Die erzeugte `smb.conf` bindet am Ende des `[global]`-Blocks
  `/etc/samba/hortl.local.conf` ein (falls vorhanden). Dort sind manuelle Zusatzoptionen möglich,
  ohne dass das Tool sie überschreibt.
- **Kopfzeile** der erzeugten Datei: `# Verwaltet von hortl – manuelle Änderungen werden überschrieben`.

### Anwenden (Apply-Pipeline)

1. `config.json` → `smb.conf` rendern (reine Funktion, testbar).
2. In temporäre Datei schreiben, mit `testparm -s <tmp>` prüfen.
   Bei einem Fehler wird nichts übernommen, die Meldung erscheint im Dialog, und `config.json` wird auf den letzten gültigen Stand zurückgesetzt.
3. Alte `smb.conf` nach `/var/backups/hortl/smb.conf.<JJJJMMTT-HHMMSS>` sichern (die letzten 10 bleiben).
4. Atomar ersetzen (`os.replace`).
5. Share-Ordner anlegen und Rechte setzen (siehe 4.3).
6. `systemctl reload smbd` (bzw. `start`, falls der Dienst nicht läuft). `reload` statt `restart`,
   damit verbundene Windows-Rechner nicht getrennt werden.

---

## 3. Menüstruktur

```
┌──────────────── hortl ────────────────┐
│ 1 Shares       Anlegen / Ändern / Löschen   │
│ 2 Benutzer     Anlegen / Passwort / Löschen │
│ 3 Gruppen      Anlegen / Mitglieder / Löschen│
│ 4 Global       Workgroup, Servername         │
│ 5 Windows      Sichtbarkeit (wsdd)           │
│ 6 Status       Dienst, verbundene Clients    │
│ 7 Backup       Datensicherung, frühere Stände│
│ 8 Datenträger  Einbinden, Speicherplatz      │
│                <Beenden>                     │
└─────────────────────────────────────────────┘
```

### 3.0 Hilfe (ab v1.3)
Jedes Menü zeigt im Kopf eine kurze Erklärung seiner Hauptfunktion. Jede Menüebene hat als letzten
Eintrag `? Hilfe`; er öffnet einen scrollbaren Text (aus `hortl/help.py`) mit allen Funktionen
des Menüs und ihrer Arbeitsweise und kehrt danach ins selbe Menü zurück. `?` ist in Namen von
Shares, Benutzern, Gruppen, Sicherungen und Optionen nicht erlaubt und kann daher nicht
kollidieren. Texte, die an whiptail gehen, werden entschärft: Die Zeichenfolge `\n` (z. B. in
`\\pi\nas`) bekommt ein unsichtbares Leerzeichen, damit whiptail sie nicht als Zeilenumbruch liest.

### 3.1 Shares
- **Liste** aller Shares mit Pfad und Kurzinfo (z. B. `daten  /srv/daten  3 Zugriffe`).
- **Anlegen** (Assistent): Name → Pfad (Vorschlag `/srv/<name>`) → Beschreibung → Typ
  (*privat* = nur berechtigte Benutzer / *öffentlich* = Gast-Share) → Rechte (siehe 3.4).
  Fehlt der Ordner, legt das Tool ihn nach Rückfrage an.
- **Ändern**: Untermenü Beschreibung / Pfad / Rechte / Sichtbar im Explorer (browseable) / Typ.
- **Löschen**: entfernt nur die Freigabe. **Die Daten im Ordner werden nie gelöscht**, das sagt auch der Dialog ausdrücklich.

### 3.2 Benutzer
- **Liste** mit Markierung *verwaltet* (vom Tool angelegt) bzw. *Linux-Benutzer* (vorhanden).
- **Anlegen**: Name → Passwort (zweimal, `--passwordbox`) → Gruppen (Checkliste).
  Systembefehl: `useradd -M -s /usr/sbin/nologin -G smbdata[,gruppen] <name>`, danach `smbpasswd -s -a`.
- **Vorhandenen Linux-Benutzer freischalten** (z. B. `pi`): nur Samba-Passwort setzen und in `smbdata` aufnehmen.
- **Passwort ändern**, **Aktivieren/Sperren** (`smbpasswd -e/-d`).
- **Löschen**: aus allen Share-Rechten und Gruppen entfernen, `smbpasswd -x`.
  Das Linux-Konto wird nur mit `userdel` entfernt, wenn das Tool es selbst angelegt hat. Dateien bleiben erhalten.
- **Dienstkonten** (ab v1.4, Eintrag `D`): Linux-Konten von Programmen (paperless, www-data, jellyfin …)
  werden per `gpasswd -a <konto> smbdata` aufgenommen und in `config.json` unter `service_accounts`
  vermerkt. Keine Samba-Anmeldung. Ausdrückliche Warnung: Zugriff auf die Dateien *aller* Shares.
  Liste zeigt auch von Hand eingetragene smbdata-Mitglieder, die keine Samba-Benutzer sind.
  Neustart des gleichnamigen systemd-Dienstes wird angeboten. Eintrag *Docker* zeigt die GID von
  `smbdata` mit Beispielen (`group_add`, Paperless `USERMAP_GID`). Entziehen: `gpasswd -d`.

### 3.3 Gruppen
- Anlegen (`groupadd`), Mitglieder per Checkliste (`gpasswd -a/-d`), Löschen (nur selbst angelegte Gruppen,
  vorher aus allen Share-Rechten entfernen).
- In Samba werden Gruppen als `@gruppe` referenziert.

### 3.4 Rechte-Dialog (pro Share)
Eine Liste aller Benutzer und Gruppen mit der aktuellen Stufe. Nach Auswahl eines Eintrags gibt es drei Stufen:

```
  @familie   lesen + schreiben
  anna       lesen + schreiben
  ben        lesen
  gast-tv    –  kein Zugriff
```

### 3.5 Global (ab v1.1)
| Untermenü | Einstellung | smb.conf | Wirkung |
|---|---|---|---|
| Name | Workgroup, Servername, Beschreibung | `workgroup`, `netbios name`, `server string` | reload + nmbd-Neustart |
| Netzwerk | NetBIOS aus | `disable netbios = yes`, `smb ports = 445`; Dienst nmbd wird deaktiviert | Neustart |
| | Schnittstellen | `interfaces = lo <auswahl>`, `bind interfaces only = yes` | Neustart |
| | Erlaubte Rechner (alle / Heimnetz automatisch / eigene Liste) | `hosts allow = 127.0.0.1 ::1 <netze>`, `hosts deny = ALL` | reload |
| Sicherheit | Mindestprotokoll SMB2 / SMB3 / SMB3_11 | `server min protocol` | reload |
| | Verschlüsselung Standard / bevorzugt / erzwungen | `server smb encrypt` | reload |
| | Signierung Standard / erzwungen | `server signing` | reload |
| Kompatibilität | macOS-Optimierung (prüft/installiert `samba-vfs-modules`) | `vfs objects = fruit streams_xattr` + `fruit:*` | Neustart |
| | Systemdateien blockieren | `veto files = /._*/.DS_Store/Thumbs.db/`, `delete veto files = yes` | reload |
| Protokoll | Log-Level 0–3, Anmeldungen protokollieren | `log level = N [auth_audit:3]` | reload |
| Weitere | eigene `option = wert`-Paare (überschreiben bei Bedarf Standards) | werden nach den verwalteten Optionen ausgegeben | reload oder Neustart (Rückfrage) |

„Heimnetz automatisch“ übernimmt die IPv4-Subnetze des Servers sowie `fe80::/10` und private ULA-Netze;
öffentliche IPv6-Präfixe nicht (wechseln beim Provider). Jeder Share hat zusätzlich einen
Editor für eigene Optionen (*Share → Zusatzoptionen*). Neustarts werden vorher bestätigt, weil
verbundene Rechner kurz getrennt werden.

Das Hauptmenü zeigt eine Titelgrafik (Figlet-Stil), sofern das Terminal mindestens etwa
70 × 26 Zeichen groß ist; sonst eine einzeilige Überschrift.

### 3.6 Windows-Sichtbarkeit
Prüft, ob `wsdd2` oder `wsdd` installiert und aktiv ist. Wenn nicht, bietet das Tool `apt install` und das Aktivieren des Dienstes an.
Ohne wsdd ist der Server unter Windows nur über `\\name\share` erreichbar und nicht unter *Netzwerk* sichtbar.

### 3.7 Status
`smbd`/`nmbd`/`wsdd` aktiv?, Samba-Version, Liste der Shares, verbundene Clients (`smbstatus -b`),
offene Dateien (`smbstatus -L`), protokollierte Anmeldungen (aus `/var/log/samba/log.*`,
kompakt: Zeit, Ergebnis, Benutzer, Rechner), Ergebnis von `testparm`.

### 3.8 Backup (ab v1.2)
Zwei Untermenüs:

**Konfiguration**: Liste der gesicherten `smb.conf`-Versionen. Anzeigen oder zurückholen. Beim Zurückholen wird auch
`config.json` aus dem passenden Snapshot wiederhergestellt; beide werden immer gemeinsam gesichert.
Die systemd-Timer der Datensicherung werden danach angeglichen.

**Datensicherung**: automatische, verschlüsselte Sicherung der Shares mit **restic**:

| Ziel | Repository | Hinweise |
|---|---|---|
| USB-Platte | `<mountpunkt>/hortl-backup` | Auswahl aus eingehängten Platten; UUID wird gemerkt. Läuft nur, wenn genau diese Platte eingehängt ist; **nie auf die Systemplatte**. Optional `/etc/fstab`-Eintrag mit `nofail`. |
| USB-Platte, offen | `<mountpunkt>/hortl-sicherung/<Datum>/<Share>` | Ohne Verschlüsselung mit rsync, unveränderte Dateien als Hardlinks (nur Linux-Dateisysteme). Konfiguration in `_konfiguration` (nur root). Auf Wunsch als Nur-Lese-Share; Shares innerhalb einer Sicherung sind nie beschreibbar und werden nie mitgesichert. |
| Cloud | `rclone:<remote>:<ordner>` | Jeder rclone-Dienst. Geführt: Google Drive/Dropbox/pCloud (Token von `rclone authorize "<typ>"` am PC, JSON oder Base64; pCloud mit Region), WebDAV/Nextcloud und SFTP (Formular, Passwort per `rclone obscure -` über stdin). Alle anderen: Abschnitt aus `rclone config show` einfügen oder `rclone config` interaktiv. Verbindungen in `/etc/hortl/rclone.conf` (0600). |

- **Verschlüsselung:** restic verschlüsselt jedes Repository (nicht bei „offen“) (AES-256). Schlüssel: zufällig erzeugt,
  `/etc/hortl/backup/<job>.key` (0600). Er wird nach dem Einrichten angezeigt und kann jederzeit unter
  *Schlüssel* angesehen werden. Ohne Schlüssel gibt es keine Wiederherstellung. Existiert am Ziel schon ein
  Repository, wird es mit passendem Schlüssel weiterverwendet (Abfrage des alten Schlüssels).
- **Umfang:** alle Shares (auch künftige) oder Auswahl; optional die Konfiguration (`/etc/hortl`, `/etc/samba`,
  `/var/lib/samba/private`). Ausgenommen: `.recycle`, `.DS_Store`, `Thumbs.db`, `._*`, Wiederherstellungs-Arbeitsordner.
- **Zeitplan:** systemd-Timer `hortl-backup-<job>.timer` (täglich oder sonntags HH:MM, `Persistent=true`, also nachholen,
  wenn der Server aus war) startet `hortl-backup@<job>.service`, das `hortl backup run <job>` ausführt
  (niedrige CPU-/IO-Priorität).
- **Ablauf eines Laufs:** Prüfungen (Programme, Schlüssel, richtige USB-Platte) → `restic backup` →
  `restic forget` nach Aufbewahrung (Standard 7 Tage / 4 Wochen / 12 Monate), sonntags mit `--prune` →
  am 1. des Monats `restic check`. Ergebnis in `/var/lib/hortl/backup-<job>.json`, Ausgabe im Journal.
- **Upload-Limit** für Cloud-Sicherungen (`--limit-upload`, KB/s).
- **Status/Log/Jetzt sichern** im Menü; fehlgeschlagene Sicherungen werden im Hauptmenü angezeigt.
- **Wiederherstellen:** Stand → Share → optional Unterordner/Datei. Ziel ist immer ein neuer Ordner
  `Wiederhergestellt_<datum>` im selben Share (nichts wird überschrieben); Rechte werden gesetzt.
- **Löschen** einer Sicherung entfernt nur Job und Timer; Daten und Schlüssel bleiben erhalten.
- **CLI:** `hortl backup run <job>`, `hortl backup status`.

### 3.9 Datenträger (ab v1.4)
Erkennung über `lsblk -J -b`. Die Platte mit `/`, `/boot`, `/boot/firmware` oder Swap gilt als
**Systemplatte** und wird nie zum Formatieren oder Aushängen angeboten.
- **Übersicht:** Platten/Partitionen mit Größe, Dateisystem, Label, Modell, Einhängepunkt, Belegung,
  Shares und USB-Sicherungen darauf.
- **Einbinden:** nur Partitionen mit bekanntem Dateisystem (ext2-4, xfs, btrfs, exfat, vfat, ntfs),
  die nicht eingehängt sind. Ordner unter `/mnt/`, `/media/` oder `/srv/` (Vorschlag `/mnt/<label>`).
  Eintrag per UUID in `/etc/fstab` mit `defaults,nofail,x-systemd.device-timeout=10s`, vorher Kopie
  nach `/etc/fstab.hortl.bak`, Kommentarzeile `# hortl: …`. Fremde Dateisysteme erhalten
  `uid=0,gid=<smbdata>,umask=0007` (vfat zusätzlich `quiet`); NTFS über `ntfs3`, sonst `ntfs-3g`
  (Installation wird angeboten). Schlägt `mount` fehl, wird die alte fstab zurückgeschrieben.
  Anschließend wird angeboten, einen Share als Unterordner anzulegen.
- **Vorbereiten:** nur ganze Nicht-System-Platten ohne eingehängte Partition. ext4 (`-m 0`) oder exFAT.
  Bestätigung durch Eintippen des Gerätenamens. `wipefs -a`, `sfdisk` (GPT, eine Partition),
  `mkfs.*`, danach Einbinden.
- **Aushängen:** *Sicher entfernen* (`umount`, fstab bleibt) oder *dauerhaft* (zusätzlich fstab-Eintrag
  entfernen). Einträge mit hortl-Kommentar, deren Platte fehlt, können entfernt werden. Bei
  „busy“ wird angeboten, smbd kurz anzuhalten. Warnung, wenn Shares/Sicherungen betroffen sind.
- **Belegung:** `du -sb` pro Share plus freier Platz.
- **Warnung:** Ist ein Dateisystem mit Shares ≥ 90 % belegt, zeigen Hauptmenü und Menü 8
  „(!) Wenig Speicherplatz“; die Status-Übersicht listet den freien Platz.
- `prepare_dir` überspringt `chown`/`chmod` auf exFAT/FAT/NTFS (Rechte kommen aus den Mount-Optionen).
- Speichergrenzen (Quotas) pro Share sind nicht umgesetzt (Samba kann sie nicht erzwingen; ext4-Projekt-
  Quotas wären nötig).

---

## 4. Erzeugte Konfiguration

### 4.1 `[global]`
```ini
[global]
   workgroup = WORKGROUP
   netbios name = RASPI
   server string = %h Samba
   server role = standalone server
   passdb backend = tdbsam
   server min protocol = SMB2
   map to guest = Bad User          # nur wenn ein Gast-Share existiert, sonst "Never"
   guest account = nobody
   load printers = no
   printing = bsd
   printcap name = /dev/null
   disable spoolss = yes
   log file = /var/log/samba/log.%m
   max log size = 1000
   logging = file
   include = /etc/samba/hortl.local.conf   # nur falls Datei existiert
```

### 4.2 Shares
Privat (Beispiel: `@familie` schreibt, `ben` liest):
```ini
[daten]
   comment = Familiendaten
   path = /srv/daten
   browseable = yes
   read only = yes
   valid users = @familie ben
   write list = @familie
   force group = smbdata
   create mask = 0660
   directory mask = 2770
```
Öffentlich (Gast-Share, wahlweise nur lesen oder lesen + schreiben für Gäste):
```ini
[medien]
   path = /srv/medien
   guest ok = yes
   read only = yes                  # bzw. no
   force group = smbdata
   create mask = 0664
   directory mask = 2775
```
Zusätzlich vergebene Benutzer- und Gruppenrechte gelten auch bei Gast-Shares (z. B. Gäste lesen, `anna` schreibt).

### 4.3 Dateisystem-Rechte (Designentscheidung)
Samba kann nie mehr erlauben als Linux. Damit das Rechte-Modell **nur** in Samba gepflegt werden muss:

- Es gibt eine gemeinsame Linux-Gruppe **`smbdata`**. Alle Samba-Benutzer werden automatisch Mitglied.
- Share-Ordner: `root:smbdata`, Modus `2770` (privat) bzw. `2775` (öffentlich). Das setgid-Bit sorgt dafür, dass neue Dateien die Gruppe erben.
- `force group = smbdata` und die Masken sorgen dafür, dass jede neue Datei für alle Samba-Benutzer zugänglich ist.
- **Wer was darf, entscheidet ausschließlich Samba** (`valid users`, `write list`, `read only`).
- Beim Anlegen oder Ändern eines Shares setzt das Tool nur die Rechte des Share-Ordners selbst, nicht rekursiv.
  Wird ein vorhandener Ordner mit Inhalt freigegeben, bietet ein Dialog an, die Rechte rekursiv anzupassen (`chgrp -R`, `chmod -R g+rwX`).

---

## 5. Erster Start / Import

1. Prüfungen: läuft als root?, `samba` installiert?, `whiptail` vorhanden? Sonst gibt es eine verständliche Meldung (ggf. mit `apt install`-Angebot).
2. Gibt es noch keine `config.json`:
   - Die bestehende `smb.conf` wird über `testparm -s` (normalisierte Ausgabe) eingelesen.
   - Shares (außer `[homes]`, `[printers]`, `[print$]`) übernimmt das Tool mit Pfad, Kommentar, `read only`, `guest ok`,
     `valid users`, `read list`, `write list`. Unbekannte Optionen bleiben als „Zusatzoptionen“ des Shares erhalten.
   - Samba-Benutzer (`pdbedit -L`) übernimmt das Tool als *vorhandene* Benutzer (werden nie per `userdel` gelöscht).
   - Die Original-`smb.conf` wird unter `/var/backups/hortl/smb.conf.original` gesichert.
   - Eine Zusammenfassung erscheint („3 Shares, 2 Benutzer übernommen“), dann folgt eine Bestätigung vor dem ersten Schreiben.

---

## 6. Validierung

| Feld | Regel |
|---|---|
| Share-Name | 1–80 Zeichen, nicht `global`/`homes`/`printers`/`print$`, keine Zeichen `\ / : * ? " < > \| [ ] ; = , +`, eindeutig (Groß-/Kleinschreibung egal) |
| Pfad | absolut, kein `/`, `/etc`, `/boot`, `/proc`, `/sys`, `/dev`, `/usr`, `/bin`, `/sbin`, `/lib`, `/root`; Warnung, wenn er auf der Systemplatte (Root-Dateisystem) liegt |
| Benutzername | `^[a-z_][a-z0-9_-]{0,31}$`, nicht bereits als Systemkonto vergeben (außer beim Freischalten) |
| Gruppenname | wie Benutzername, nicht `smbdata` |
| Passwort | mind. 8 Zeichen, zweimal identisch |

---

## 7. Projektstruktur

```
hortl/
├── SPEC.md
├── README.md               # Englisch; README.de.md Deutsch
├── LICENSE                 # GPL-3.0
├── tools/i18n.py           # Übersetzungen prüfen/aktualisieren
├── install.sh              # kopiert nach /opt/hortl, Link /usr/local/sbin/hortl
├── uninstall.sh
├── hortl/
│   ├── __main__.py         # Einstieg, Root-/Abhängigkeitsprüfung
│   ├── model.py            # Dataclasses Share/User/Group/Config + JSON laden/speichern
│   ├── render.py           # Config → smb.conf-Text (rein, ohne Seiteneffekte)
│   ├── importer.py         # testparm-Ausgabe/pdbedit → Config
│   ├── validate.py         # Validierungsregeln
│   ├── system.py           # useradd, smbpasswd, testparm, systemctl, chmod … (einzige Stelle mit subprocess)
│   ├── apply.py            # Apply-Pipeline inkl. Backup/Rollback
│   ├── ui.py               # whiptail-Wrapper (menu, inputbox, passwordbox, checklist, yesno, msgbox)
│   ├── i18n.py             # Sprachwahl und _() (liest locale/*.po)
│   ├── about.py            # Lizenz, Haftungsausschluss, Info-Seite
│   ├── help.py, help_en.py # Hilfetexte der Menüs
│   ├── locale/en.po        # englische Übersetzung
│   └── menus/              # shares.py, users.py, groups.py, globals.py, wsdd.py, status.py, backup.py
└── tests/                  # pytest: render, model, importer, validate (laufen auch unter Windows)
```

- `system.py` lässt sich durch eine Fake-Implementierung ersetzen. So kann die Logik ohne Server und ohne root getestet werden.
- Option `--dry-run`: zeigt die erzeugte `smb.conf` und die geplanten Systembefehle an, statt sie auszuführen.
- Oberfläche komplett auf **Deutsch**.

---

## 8. Entschiedene Punkte (ehemals offen)

- `install.sh` installiert fehlende Pakete (`python3`, `samba`, `whiptail`, optional wsdd) nach Rückfrage.
- Menüpunkt *Status → Reparieren* setzt die Ordnerrechte aller Shares nach 4.3 neu (optional rekursiv).
- Zielsystem: Raspberry Pi OS Bookworm (Debian 12) oder neuer. Für wsdd werden die Pakete
  `wsdd2`, `wsdd-server` und `wsdd` (in dieser Reihenfolge) probiert.
- Share-Namen dürfen zusätzlich kein `%` enthalten (Samba-Makros).
- Sicherungsordner heißen `JJJJMMTT-HHMMSS-<Mikrosekunden>`, damit sie eindeutig und sortierbar sind.
