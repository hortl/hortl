#!/bin/sh
# Entfernt das Programm hortl. Samba, die erzeugte smb.conf, Benutzer,
# Gruppen, Shares, Sicherungen und Schlüssel bleiben unverändert.
# Aufruf: sudo /opt/hortl/uninstall.sh  (oder sudo ./uninstall.sh im Quellordner)
set -e

if [ "$(id -u)" -ne 0 ]; then
    echo "Bitte mit Root-Rechten starten:  sudo $0"
    exit 1
fi

# Automatische Datensicherung abschalten (ohne Programm würde sie nur fehlschlagen)
found_timer=0
for timer in /etc/systemd/system/hortl-backup-*.timer; do
    [ -e "$timer" ] || continue
    found_timer=1
    systemctl disable --now "$(basename "$timer")" || true
    rm -f "$timer"
done
rm -f /etc/systemd/system/hortl-backup@.service
systemctl daemon-reload || true

rm -f /usr/local/sbin/hortl
rm -rf /opt/hortl

echo "hortl wurde entfernt."
[ "$found_timer" -eq 1 ] && echo "Die automatischen Datensicherungen wurden abgeschaltet."
echo "Unverändert geblieben sind:"
echo "  /etc/samba/smb.conf      (läuft weiter wie bisher)"
echo "  /etc/hortl/              (Konfiguration, rclone-Zugang, Sicherungs-SCHLÜSSEL)"
echo "  /var/backups/hortl/      (Konfigurations-Sicherungen inkl. smb.conf.original)"
echo "  gesicherte Daten auf USB-Platte / in der Cloud"
