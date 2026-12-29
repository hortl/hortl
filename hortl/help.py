# SPDX-License-Identifier: GPL-3.0-or-later
"""Hilfetexte für alle Menüs (angezeigt über den Eintrag "? Hilfe").

Zeilen höchstens 72 Zeichen, damit whiptail nichts abschneidet.
"""

MAIN = r"""
HORTL

hortl richtet Samba-Freigaben auf einem Debian-Server ein (z. B.
einem Raspberry Pi), sodass Windows-, Mac- und Linux-Rechner sie im
Netzwerk nutzen können.
Gestartet wird es mit:  sudo hortl

So arbeitet hortl
  Alle Einstellungen liegen in /etc/hortl/config.json. Daraus
  wird die Datei /etc/samba/smb.conf vollständig erzeugt. Nach jeder
  gespeicherten Änderung
    1. prüft testparm die neue Konfiguration,
    2. wird der alte Stand gesichert (Menü 7 -> Konfiguration),
    3. wird die neue smb.conf aktiviert und Samba neu geladen.
  Ist eine Änderung fehlerhaft, wird nichts übernommen.

Die Menüs
  1 Shares    Freigegebene Ordner und wer darauf zugreifen darf.
  2 Benutzer  Konten, mit denen man sich unter Windows anmeldet.
  3 Gruppen   Mehrere Benutzer zusammenfassen (z. B. "familie").
  4 Global    Servername, Netzwerk, Sicherheit, Protokoll.
  5 Windows   Server im Explorer unter "Netzwerk" anzeigen (wsdd).
  6 Status    Dienste, verbundene Rechner, Anmeldungen, Reparatur.
  7 Backup    Datensicherung (USB, Cloud), frühere Einstellungen.
  8 Datenträger  USB-Platten/SSDs einbinden, Speicherplatz, Belegung.
  9 Sprache   Sprache der Oberfläche (Deutsch / English).
  0 Über hortl  Version, Lizenz (GPL-3.0), Haftungsausschluss.

Typischer Ablauf
  0. Datenplatte einbinden, z. B. unter /mnt/daten (Menü 8)
  1. Benutzer anlegen                        (Menü 2)
  2. optional Gruppe anlegen, Benutzer zuordnen (Menü 3)
  3. Share anlegen und Rechte vergeben       (Menü 1)
  4. Windows: \\<server>\<share> im Explorer öffnen und mit
     Benutzername + Samba-Passwort anmelden.

Bedienung
  Pfeiltasten  bewegen            Enter      auswählen
  Leertaste    an-/abwählen       Tab        zu den Buttons
  ESC          zurück             Bild auf/ab  blättern

Wichtige Dateien
  /etc/hortl/config.json        Einstellungen von hortl
  /etc/samba/smb.conf             wird erzeugt, nicht ändern!
  /etc/samba/hortl.local.conf   eigene Zusätze (optional)
  /var/backups/hortl/           frühere Stände der Konfiguration
"""

SHARES = r"""
SHARES (FREIGABEN)

Ein Share ist ein Ordner auf dem Server, der im Netzwerk freigegeben
wird. Unter Windows erscheint er als \\<server>\<share-name>.

Liste
  Jede Zeile zeigt Name, Pfad, Typ (privat/öffentlich) und die
  Anzahl der Berechtigten. Auswählen = bearbeiten.
  "+" legt einen neuen Share an.

Neuer Share - die Schritte
  1. Name       So heißt der Share unter Windows.
  2. Pfad       Ordner auf dem Server, Vorschlag /srv/<name>.
                Daten gehören besser auf eine eigene Platte als
                auf die Systemplatte - hortl warnt in dem Fall.
  3. Typ        privat      = nur berechtigte Benutzer
                öffentlich  = auch Gäste ohne Passwort
  4. Rechte     pro Benutzer/Gruppe: lesen oder lesen + schreiben
  Fehlt der Ordner, legt hortl ihn an und setzt die Rechte.

Wie die Rechte funktionieren
  Alle Samba-Benutzer gehören zur Linux-Gruppe "smbdata". Share-
  Ordner gehören root:smbdata, neue Dateien der Gruppe smbdata.
  WER was darf, regelt allein Samba über die Rechte im Share.

Löschen
  Entfernt nur die Freigabe. Ordner und Dateien bleiben erhalten.
"""

SHARE_EDIT = r"""
SHARE BEARBEITEN

Rechte          Wer darf lesen, wer darf schreiben (siehe Hilfe dort).
Typ             privat oder öffentlich (Gäste lesen / schreiben).
Beschreibung    Kommentar, den Windows in der Detailansicht zeigt.
Pfad            Anderer Ordner auf dem Server. Die Dateien werden NICHT
                verschoben - nur die Freigabe zeigt woanders hin.
Name            Neuer Name unter Windows. Verbundene Laufwerke
                müssen danach unter Windows neu verbunden werden.
Sichtbarkeit    Versteckte Shares erscheinen nicht in der Liste
                des Servers, sind aber über \\server\name erreichbar.
Zusatzoptionen  Eigene smb.conf-Zeilen nur für diesen Share,
                z. B. "veto files = /*.tmp/" (für Experten).
Ordnerrechte    Setzt Gruppe smbdata und Rechte des Ordners neu -
                hilft, wenn Benutzer "Zugriff verweigert" sehen.
                Optional auch für alle enthaltenen Dateien.
Löschen         Entfernt die Freigabe; die Daten bleiben erhalten.

Jede Änderung wird sofort geprüft und aktiviert.
"""

ACCESS = r"""
RECHTE EINES SHARES

Für jeden Eintrag wählst du eine von drei Stufen:
  - kein Zugriff     Der Share ist für ihn gesperrt.
  - lesen            Dateien öffnen und kopieren.
  - lesen+schreiben  Zusätzlich anlegen, ändern, löschen.

Einträge
  Alle Samba-Benutzer  gilt für jeden Samba-Benutzer, auch für
                       später angelegte.
  Gruppe <name>        gilt für alle Mitglieder der Gruppe.
  Benutzer <name>      gilt für genau diesen Benutzer.

Hat jemand über mehrere Einträge Rechte, gilt das höhere Recht
(lesen+schreiben schlägt lesen).

Öffentliche Shares: Gäste haben automatisch die beim Typ gewählte
Stufe. Hier vergibst du zusätzlich Rechte an angemeldete Benutzer,
z. B. Gäste lesen, "anna" darf schreiben.

">> Rechte speichern" übernimmt die Änderungen,
"Abbrechen" verwirft sie.
"""

USERS = r"""
BENUTZER

Mit Benutzername und Samba-Passwort melden sich Windows-Rechner an
den Shares an. Das Samba-Passwort ist unabhängig vom Linux-Passwort.

Arten von Benutzern
  Samba-Benutzer  von hortl angelegt. Linux-Konto ohne Login
                  und ohne Home-Verzeichnis - nur für Shares.
  Linux-Benutzer  vorhandenes Konto (z. B. "pi"), das zusätzlich
                  für Samba freigeschaltet wurde.

Einträge
  +  Neuen Benutzer anlegen: Name, Passwort (2x), Gruppen.
  L  Vorhandenen Linux-Benutzer für Samba freischalten.
  D  Dienstkonten: Programme auf dem Server (Paperless, Nextcloud,
     Jellyfin, ...) dürfen auf die Dateien der Shares zugreifen.
     Siehe Hilfe dort.

Neue Benutzer haben noch auf keinen Share Zugriff. Rechte vergibst
du unter 1 Shares -> <Share> -> Rechte (direkt oder über Gruppen).

Unter Windows anmelden
  Explorer: \\<server>\<share>  ->  Benutzername und Passwort.
  "Anmeldedaten speichern" anhaken, damit Windows sie sich merkt.
"""

USER_EDIT = r"""
BENUTZER BEARBEITEN

Passwort     Neues Samba-Passwort (mind. 8 Zeichen). Unter Windows
             gespeicherte Anmeldungen müssen danach erneuert werden
             (Systemsteuerung -> Anmeldeinformationsverwaltung).
Gruppen      Gruppenmitgliedschaften an-/abwählen. Rechte einer
             Gruppe gelten sofort auch für den Benutzer.
Sperren      Anmeldung vorübergehend verhindern, ohne etwas zu
             löschen. "Entsperren" erlaubt sie wieder.
Löschen      Entfernt den Benutzer aus allen Rechten und Gruppen
             und löscht den Samba-Zugang. Ein von hortl
             angelegtes Linux-Konto wird mitgelöscht, ein vorher
             vorhandenes (z. B. "pi") bleibt bestehen.
             Dateien auf den Shares bleiben immer erhalten.
"""

GROUPS = r"""
GRUPPEN

Gruppen fassen Benutzer zusammen. Rechte, die du einer Gruppe auf
einem Share gibst, gelten für alle Mitglieder.

Beispiel
  Gruppe "familie" mit anna, ben, clara
  Share "fotos": Gruppe familie = lesen + schreiben
  -> Neue Familienmitglieder nur in die Gruppe aufnehmen, fertig.

Einträge
  +  Neue Gruppe anlegen und Mitglieder ankreuzen.
     Existiert schon eine gleichnamige Linux-Gruppe, kann sie
     übernommen werden ("Linux-Gruppe").

Technisch sind es normale Linux-Gruppen; in der smb.conf stehen
sie als "@gruppe".
"""

GROUP_EDIT = r"""
GRUPPE BEARBEITEN

Mitglieder   Benutzer an-/abwählen. Wirkt sofort auf alle Shares,
             auf denen die Gruppe Rechte hat.
Löschen      Entfernt die Gruppe aus allen Share-Rechten. Mitglieder
             verlieren den Zugriff, den sie NUR über diese Gruppe
             hatten. Eine von hortl angelegte Linux-Gruppe wird
             gelöscht, eine übernommene ("Linux-Gruppe") bleibt.
"""

GLOBAL = r"""
GLOBALE EINSTELLUNGEN

Diese Einstellungen gelten für den ganzen Samba-Server, nicht für
einzelne Shares.

Name            Arbeitsgruppe, Servername und Beschreibung.
Netzwerk        NetBIOS, Netzwerkschnittstellen, erlaubte Rechner.
Sicherheit      Mindest-SMB-Version, Verschlüsselung, Signierung.
Kompatibilität  Optimierung für Macs, Hilfsdateien blockieren.
Protokoll       Wie ausführlich Samba protokolliert, Anmeldungen.
Weitere         Eigene smb.conf-Zeilen für [global] (für Experten).

Empfehlung für ein Heimnetz mit aktuellen Windows-Rechnern
  NetBIOS aus + wsdd (Menü 5), Zugriff nur aus dem Heimnetz,
  Mindestprotokoll SMB2 (SMB3, wenn keine alten Geräte zugreifen),
  Anmeldungen protokollieren.

Einige Netzwerk-Änderungen starten Samba neu. Verbundene Rechner
werden dabei kurz getrennt - hortl fragt vorher.
"""

GLOBAL_NAME = r"""
NAME DES SERVERS

Workgroup     Arbeitsgruppe. Windows verwendet standardmäßig
              "WORKGROUP" - nur ändern, wenn deine Rechner eine
              andere Arbeitsgruppe nutzen.
Servername    Name im Netzwerk (NetBIOS-Name, max. 15 Zeichen).
              Leer = Hostname. Unter Windows: \\<servername>
Beschreibung  Kommentar zum Server; "%h" steht für den Hostnamen.
"""

GLOBAL_NETWORK = r"""
NETZWERK

NetBIOS
  Altes Namens- und Suchprotokoll (Dienst nmbd, Ports 137-139).
  Aktuelle Windows-Versionen brauchen es nicht; die Anzeige unter
  "Netzwerk" übernimmt wsdd (Menü 5). Ausschalten verkleinert die
  Angriffsfläche - nur sehr alte Geräte brauchen NetBIOS noch.

Schnittstellen
  Auf welchen Netzwerkkarten Samba erreichbar ist (z. B. nur eth0,
  nicht WLAN oder VPN). Nichts angekreuzt = alle.

Zugriff (erlaubte Rechner)
  alle      keine Einschränkung
  Heimnetz  nur Rechner aus den Netzen des Servers (automatisch
            erkannt, z. B. 192.168.178.0/24, dazu IPv6 fe80::/10)
  eigene    selbst eingegebene Adressen/Netze
  Abgewiesene Rechner erhalten "Zugriff verweigert". Öffentliche
  IPv6-Adressen sind beim Heimnetz nicht enthalten, weil der
  Provider sie wechselt.
"""

GLOBAL_SECURITY = r"""
SICHERHEIT

SMB1 ist immer abgeschaltet (unsicher, z. B. WannaCry).

Mindestprotokoll  Älteste erlaubte SMB-Version.
  SMB2      Windows 7 und neuer (Standard, maximal kompatibel)
  SMB3      Windows 8+, macOS, Linux - empfohlen ohne Altgeräte
  SMB3.1.1  nur Windows 10/11 und aktuelle macOS
  Alte Mediaplayer, Scanner oder Drucker können ggf. nicht mehr
  zugreifen, wenn die Version zu hoch ist.

Verschlüsselung  Verschlüsselt die Datenübertragung (SMB3).
  Standard    Client entscheidet
  bevorzugt   verschlüsseln, wenn der Client es kann
  erzwungen   nur verschlüsselte Verbindungen
  Kostet auf kleinen Geräten spürbar Leistung, im Heimnetz meist
  unnötig.

Signierung  Schützt vor manipulierten Datenpaketen. Kostet etwas
  Leistung; Windows 11 signiert ohnehin.
"""

GLOBAL_COMPAT = r"""
KOMPATIBILITÄT

macOS-Optimierung
  Aktiviert das Samba-Modul "fruit": schnellere Ordneransichten im
  Finder, korrekte Mac-Metadaten und Ressourcen. Benötigt ein
  Dateisystem mit erweiterten Attributen (ext4, btrfs, xfs) - nicht
  exFAT/NTFS. Fehlt das Modul, bietet hortl die Installation
  von "samba-vfs-modules" an. Samba wird dafür neu gestartet.

Systemdateien blockieren
  Verhindert, dass Hilfsdateien wie ._*, .DS_Store (macOS) und
  Thumbs.db (Windows) auf den Shares landen. Bereits vorhandene
  Dateien werden nicht gelöscht.
"""

GLOBAL_LOGGING = r"""
PROTOKOLL

Logdateien liegen in /var/log/samba/ (eine Datei pro Rechner).

Log-Level
  0  nur Fehler (Standard)       2  ausführlicher
  1  wichtige Ereignisse         3  sehr ausführlich (Fehlersuche)
  Höhere Stufen erzeugen schnell große Dateien - nach der
  Fehlersuche wieder auf 0 stellen.

Anmeldungen
  Protokolliert jede Anmeldung mit Ergebnis, Benutzer und Rechner.
  So erkennst du falsche Passwörter oder fremde Zugriffsversuche.

Anzeigen
  Kompakte Liste der protokollierten Anmeldungen, z. B.
    OK               anna      von 192.168.178.30
    WRONG_PASSWORD   ben       von 192.168.178.31
"""

OPTIONS = r"""
EIGENE OPTIONEN

Hier trägst du zusätzliche smb.conf-Zeilen ein, die hortl
nicht im Menü anbietet - im Format  option = wert

Beispiele [global]
  server multi channel support = yes
  socket options = TCP_NODELAY
Beispiele Share
  veto files = /*.tmp/*.bak/
  hide files = /desktop.ini/

So funktioniert es
  +                Option hinzufügen
  <Option>         Wert ändern oder Option löschen
  >> Speichern     übernehmen (wird mit testparm geprüft)
  Abbrechen        alle Änderungen verwerfen

Eigene Optionen stehen nach den Einstellungen von hortl und
haben daher Vorrang. Überschreibst du eine Einstellung, die
hortl selbst setzt, fragt es vorher nach.
Ungültige Optionen werden von testparm abgelehnt; dann bleibt
alles beim Alten.
"""

STATUS = r"""
STATUS

Übersicht     Samba-Version, laufende Dienste (smbd, nmbd, wsdd)
              und alle Shares - fehlende Ordner werden markiert -
              sowie den freien Speicherplatz.
Clients       Welche Rechner verbunden sind und welche Dateien
              gerade geöffnet sind (smbstatus).
Anmeldungen   Protokollierte Anmeldeversuche (muss unter
              4 Global -> Protokoll eingeschaltet sein).
Prüfen        Prüft die aktive smb.conf mit testparm.
Anzeigen      Zeigt die von hortl erzeugte smb.conf.
Reparieren    Setzt Gruppe smbdata und Rechte aller Share-Ordner
              neu, optional für alle enthaltenen Dateien. Hilft,
              wenn Benutzer trotz Berechtigung "Zugriff verweigert"
              sehen, z. B. nach dem Kopieren von Dateien als root
              oder durch andere Programme.
"""

BACKUP = r"""
BACKUP

Datensicherung
  Sichert die Inhalte der Shares automatisch und verschlüsselt auf
  eine USB-Platte und/oder in die Cloud. Mehrere Stände werden
  aufbewahrt, sodass auch versehentlich gelöschte oder veränderte
  Dateien zurückgeholt werden können.

Konfiguration
  Vor jeder Änderung sichert hortl seine Einstellungen (die
  letzten 10 Stände). Hier holst du einen früheren Stand von
  Shares, Rechten, globalen Einstellungen und Sicherungsjobs
  zurück. Benutzerkonten und Passwörter ändern sich dabei nicht.
"""

CONFIG_BACKUP = r"""
FRÜHERE KONFIGURATION ZURÜCKHOLEN

Jeder Eintrag ist der Stand VOR einer Änderung. Nach Auswahl:
  Anzeigen          zeigt die damalige smb.conf
  Wiederherstellen  aktiviert diesen Stand wieder

Beim Wiederherstellen wird der aktuelle Stand vorher ebenfalls
gesichert - der Schritt lässt sich also rückgängig machen.

Nicht enthalten sind Benutzerkonten und Passwörter sowie die
Dateien in den Shares. Die Originaldatei von vor hortl liegt
in /var/backups/hortl/smb.conf.original.
"""

DATABACKUP = r"""
DATENSICHERUNG

hortl sichert die Shares verschlüsselt mit "restic" (AES-256)
oder auf eine USB-Platte wahlweise offen lesbar mit "rsync".
Jede Sicherung enthält mehrere Stände (Versionen):
Wird eine Datei gelöscht oder z. B. von einem Trojaner
verschlüsselt, bleibt der frühere Stand erhalten.

Ziele
  USB-Platte  Ordner auf einer eingehängten Platte. Gesichert
              wird nur, wenn genau diese Platte eingehängt ist -
              nie auf die Systemplatte.
              Verschlüsselt: Ordner hortl-backup (restic).
              Offen: Ordner hortl-sicherung. Jeder Stand ist ein
              normaler Ordner <Datum>/<Share>, ohne Schlüssel und
              ohne hortl lesbar (Platte an einem Linux-Rechner;
              Windows kann ext4 nicht ohne Weiteres lesen).
              Unveränderte Dateien belegen nur einmal Platz.
              Bitte in den Ständen nichts ändern oder löschen.
  Cloud       Über rclone zu jedem Dienst, den rclone kennt:
              Google Drive, OneDrive, Dropbox, pCloud, Nextcloud,
              SFTP, S3, Backblaze B2 und viele mehr. In der Cloud
              liegen nur verschlüsselte, unlesbare Dateien.

Einträge
  <name>         Sicherung bedienen und einstellen
  +              Neue Sicherung einrichten
  Verbindungen   Cloud-Zugänge anzeigen, testen, entfernen
  Programme      restic/rclone prüfen und installieren

Automatik
  Jede Sicherung läuft täglich oder sonntags zur eingestellten
  Uhrzeit. War der
  Server aus, wird sie nachgeholt. Alte Stände werden sonntags nach
  der Aufbewahrungsregel entfernt, am 1. des Monats wird die
  Sicherung auf Fehler geprüft. Fehlgeschlagene Sicherungen
  werden im Hauptmenü angezeigt.

!! DER SCHLÜSSEL !!
  Ohne den Schlüssel lässt sich NICHTS wiederherstellen - auch
  nicht aus der Cloud. Bewahre ihn getrennt vom Server auf
  (Passwort-Manager, Ausdruck). Anzeigen: Sicherung -> Schlüssel.

Kommandozeile
  sudo hortl backup status
  sudo hortl backup run <name>
  sudo hortl backup verify <name>    (Probe-Wiederherstellung)
"""

JOB_EDIT = r"""
SICHERUNG BEDIENEN

Jetzt sichern     Startet die Sicherung sofort im Hintergrund.
                  Die erste Sicherung kann Stunden dauern.
Status            Ziel, Umfang, Zeitplan, nächster und letzter Lauf
                  mit Ergebnis (neue/geänderte Dateien, Größe).
Wiederherstellen  Dateien aus einem früheren Stand zurückholen.
Testen            Probe-Wiederherstellung: holt 5 zufällige Dateien
                  aus dem neuesten Stand in einen Arbeitsordner,
                  liest sie vollständig und vergleicht sie mit dem
                  Original. Läuft zusätzlich automatisch am 1. jedes
                  Monats. An den Shares ändert sich dabei nichts.
Shares            Alle Shares (auch künftige) oder eine Auswahl;
                  optional die Konfiguration von Samba/hortl.
Zeitplan          Täglich oder sonntags, Startzeit (HH:MM).
Aufbewahrung      Wie viele Stände bleiben, z. B. 7 4 12 = je einer
                  der letzten 7 Tage, 4 Wochen und 12 Monate.
Upload-Limit      (Cloud) begrenzt die Upload-Geschwindigkeit,
                  damit das Internet nicht ausgebremst wird.
Pausieren         Automatik anhalten; "Fortsetzen" startet sie
                  wieder. Manuelles Sichern bleibt möglich.
Freigabe          (offen lesbar) Zeigt die Sicherung im Windows-
                  Netzwerk, immer nur zum Lesen. Wer Zugriff hat,
                  sieht die Dateien aller gesicherten Shares.
Schlüssel         Zeigt den Schlüssel - sicher aufbewahren!
Log               Ausgabe der letzten Läufe (journalctl).
Löschen           Beendet die Automatik. Gesicherte Daten und
                  Schlüssel bleiben erhalten.
"""

RESTORE = r"""
WIEDERHERSTELLEN

1. Stand wählen    Datum und Uhrzeit der Sicherung (neueste oben).
2. Share wählen    Aus welchem Share etwas zurückgeholt werden soll.
3. Was             Unterordner oder Datei relativ zum Share, z. B.
                   "Fotos/2024" - leer = der ganze Share.

Das Ergebnis landet immer in einem NEUEN Ordner im selben Share:
  Wiederhergestellt_<datum>
Vorhandene Dateien werden nie überschrieben. Unter Windows kannst
du die Dateien danach in Ruhe vergleichen und zurückkopieren.

Für den ganzen Share braucht es genug freien Platz - die Dateien
liegen danach doppelt vor.
"""

USB_SELECT = r"""
USB-PLATTE AUSWÄHLEN

Angezeigt werden alle eingehängten Datenträger außer der
Systemplatte, mit Gerät, Dateisystem und freiem Platz.

Die Sicherung landet auf der Platte im Ordner hortl-backup
(verschlüsselt) oder hortl-sicherung (offen lesbar).
hortl merkt sich die Kennung (UUID) der Platte und sichert
nur, wenn genau diese Platte eingehängt ist.

Platte fehlt in der Liste?
  Anschließen und einhängen, z. B.
    sudo mkdir -p /mnt/backup
    sudo mount /dev/sda1 /mnt/backup
  ("lsblk" zeigt die Gerätenamen.)

Damit die Platte nach einem Neustart wieder da ist, bietet
hortl einen Eintrag in /etc/fstab an (mit "nofail", der Server
startet dann auch ohne Platte).
"""

CLOUD_SELECT = r"""
CLOUD-VERBINDUNGEN

Eine Verbindung ist der Zugang von rclone zu deinem Cloud-Konto.
Sie wird einmal eingerichtet und kann von mehreren Sicherungen
genutzt werden. Gespeichert in /etc/hortl/rclone.conf (nur für
root lesbar). Die Daten selbst verschlüsselt restic schon auf dem
Server - der Dienst sieht nur unlesbare Dateien.

Google Drive, Dropbox, pCloud
  Am einfachsten per Link: hortl vom PC aus so starten
    ssh -t -L 53682:localhost:53682 <benutzer>@<server> "sudo hortl"
  Der angezeigte Link führt zur Anmeldung, zu kopieren ist nichts.
  Oder am Windows-PC rclone entpacken (rclone.org/downloads) und
    .\rclone.exe authorize "drive"     (bzw. "dropbox", "pcloud")
  ausführen, im Browser anmelden und den Block zwischen ---> und
  <--- im Terminal einfügen.

Nextcloud / ownCloud / WebDAV
  WebDAV-Adresse, Benutzername und Passwort (bei Nextcloud am
  besten ein App-Passwort).

SFTP-Server
  NAS, Hetzner Storage Box (Port 23), eigener Server:
  Adresse, Port, Benutzer, Passwort.

OneDrive und alle weiteren Dienste (über 70: S3, Backblaze B2,
MEGA, Box, Proton Drive, Koofr, ...)
  PC         Am PC mit ".\rclone.exe config" einrichten, dann
             ".\rclone.exe config show <name>" ausgeben lassen
             und den Abschnitt ab [name] hier einfügen.
  Assistent  Der Assistent von rclone läuft direkt im Terminal.
             Bei "Use web browser ...?" mit n antworten und den
             angezeigten "rclone authorize"-Befehl am PC ausführen.

Passwörter werden in der rclone.conf verschleiert gespeichert
(rclone obscure).
"""

SERVICES = r"""
DIENSTKONTEN

Programme auf dem Server (Paperless, Nextcloud, Jellyfin, Syncthing,
...) laufen unter einem eigenen Linux-Konto. Damit sie Dateien der
Shares lesen und schreiben können, nimmt hortl dieses Konto in
die Gruppe "smbdata" auf - der gehören alle Share-Ordner.

Wichtig zu wissen
  - Ein Dienstkonto erhält Zugriff auf die Dateien ALLER Shares.
    Die Rechte pro Share gelten nur für die Anmeldung über das
    Netzwerk, nicht für Programme auf dem Server.
  - Die Gruppe wirkt erst nach einem Neustart des Programms.
    Gibt es einen gleichnamigen systemd-Dienst, bietet hortl
    den Neustart an.
  - Das Programm sollte mit umask 002 arbeiten, damit seine neuen
    Dateien für die Gruppe schreibbar sind. Sonst können Windows-
    Benutzer sie nur lesen (abhelfen: 6 Status -> Reparieren).
  - Ein Dienstkonto kann sich NICHT über das Netzwerk anmelden.

Einträge
  <name>   Konto mit Zugriff. Auswählen = Zugriff entziehen.
           "(von Hand eingetragen)": wurde außerhalb von
           hortl zu smbdata hinzugefügt.
  +        Konto auswählen; bekannte Dienste stehen oben.
           Unter "=" kann ein Name eingetippt werden.
  Docker   Container haben kein Konto auf dem Server. Sie bekommen
           Zugriff über die Gruppen-ID (GID) von smbdata, z. B.
           group_add: ["1001"] bzw. bei Paperless USERMAP_GID.
           Der Eintrag zeigt die passenden Werte zum Kopieren.
"""

DISKS = r"""
DATENTRÄGER

Daten gehören auf eine eigene Platte, nicht auf die Systemplatte
(beim Raspberry Pi oft eine SD-Karte: klein, langsam, verschleißt
beim Schreiben). Hier bindest du Platten dauerhaft ein und behältst
den Speicherplatz im Blick.

Übersicht    Alle Platten mit Größe, Dateisystem, Name, Ordner,
             freiem Platz und den Shares/Sicherungen darauf.
Einbinden    Platte mit Dateisystem dauerhaft einhängen, z. B.
             unter /mnt/daten. Sie erscheint dann auch nach jedem
             Neustart dort. Shares legst du als Unterordner an,
             z. B. /mnt/daten/fotos.
Vorbereiten  Neue oder leere Platte formatieren. LÖSCHT ALLE DATEN
             auf der Platte. Danach direkt einbinden.
Aushängen    Platte sicher entfernen (vor dem Abziehen!) oder die
             automatische Einbindung dauerhaft aufheben.
Belegung     Wie viel Platz jeder Share belegt (kann bei sehr
             vielen Dateien etwas dauern).

Warnung bei wenig Platz
  Ist eine Platte mit Shares zu mindestens 90 % voll, erscheint
  im Hauptmenü und hier ein Hinweis "(!) Wenig Speicherplatz".

Sicherheit
  Die Systemplatte (SD-Karte oder Boot-SSD) wird nie zum
  Formatieren angeboten, ihre System-Partitionen nie zum
  Aushängen. Eine zusätzliche Datenpartition auf der Boot-SSD
  (z. B. /dev/nvme0n1p3) kann aber eingebunden werden. Vor jeder
  Änderung an /etc/fstab wird die alte Datei als
  /etc/fstab.hortl.bak gesichert.
"""

DISK_MOUNT = r"""
PLATTE EINBINDEN

Angeboten werden Platten mit Dateisystem, die noch nirgends
eingehängt sind. Fehlt deine Platte: anschließen, ein paar
Sekunden warten, erneut öffnen. Ist sie leer (kein Dateisystem),
zuerst "Vorbereiten".

Ablauf
  1. Ordner wählen, z. B. /mnt/daten (unter /mnt, /media, /srv).
  2. hortl trägt die Platte über ihre UUID in /etc/fstab ein.
     Die UUID ändert sich nicht, auch wenn die Platte an einem
     anderen USB-Anschluss steckt.
  3. Die Platte wird sofort eingehängt. Klappt das nicht, wird
     /etc/fstab automatisch wiederhergestellt.
  4. Auf Wunsch gleich einen Share auf der Platte anlegen.

Die Option "nofail" sorgt dafür, dass der Server auch ohne die Platte
normal startet - die Shares darauf fehlen dann nur.

Dateisysteme
  ext4         empfohlen, volle Linux-Rechte.
  exFAT, NTFS, FAT32
               Windows-/Mac-Platten. Funktionieren, aber ohne
               Linux-Rechte: alles gehört der Gruppe smbdata. Wer
               was darf, regelt weiterhin Samba. NTFS braucht ggf.
               das Paket ntfs-3g (wird angeboten).
"""

DISK_FORMAT = r"""
PLATTE VORBEREITEN (FORMATIEREN)

ACHTUNG: Alle Daten auf der gewählten Platte werden gelöscht!

Angeboten werden nur ganze Platten, die nicht die Systemplatte
sind und von denen nichts eingehängt ist.

Ablauf
  1. Platte wählen.
  2. Dateisystem wählen:
       ext4   empfohlen für Platten, die am Server bleiben.
       exFAT  wenn die Platte auch direkt an Windows/Mac
              angeschlossen werden soll.
  3. Namen vergeben (z. B. daten).
  4. Zur Bestätigung den Gerätenamen eintippen (z. B. sda).
  5. hortl löscht alte Partitionen, legt eine neue Partition
     über die ganze Platte an und formatiert sie.
  6. Danach bietet hortl das Einbinden an.

Bei ext4 wird kein Platz für root reserviert (-m 0) - auf einer
reinen Datenplatte steht so der ganze Platz zur Verfügung.
"""

DISK_UNMOUNT = r"""
PLATTE AUSHÄNGEN

Vor dem Abziehen einer Platte immer aushängen - sonst können
Dateien beschädigt werden.

Sicher entfernen
  Hängt die Platte jetzt aus. Beim nächsten Start wird sie wieder
  eingebunden, wenn sie angeschlossen ist.
Dauerhaft
  Hängt aus und entfernt den Eintrag aus /etc/fstab. Die Platte
  wird nicht mehr automatisch eingebunden.
"Platte fehlt"
  Eintrag in /etc/fstab, dessen Platte nicht angeschlossen ist.
  Kann hier entfernt werden.

Liegen Shares oder Sicherungen auf der Platte, wird gewarnt: Die
Shares sind dann nicht erreichbar, die Sicherungen schlagen fehl.
Ist die Platte noch in Benutzung (offene Dateien), kann hortl
Samba kurz anhalten - verbundene Rechner werden dabei getrennt.

Die Daten auf der Platte bleiben in jedem Fall unverändert.
"""


# ---- Übersetzungen --------------------------------------------------------
# Für andere Sprachen liegt je ein Modul help_<sprache>.py daneben, mit den
# gleichen Namen. Fehlt dort ein Text, erscheint der deutsche.
def _load_translation():
    import importlib

    from .i18n import language
    if language() == "de":
        return
    try:
        module = importlib.import_module(f"{__package__}.help_{language()}")
    except ImportError:
        return
    for name, value in vars(module).items():
        if name.isupper() and isinstance(value, str):
            globals()[name] = value


_load_translation()
