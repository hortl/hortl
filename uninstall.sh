#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# Entfernt das Programm hortl. Samba, die erzeugte smb.conf, Benutzer,
# Gruppen, Shares, Sicherungen und Schlüssel bleiben unverändert.
# Removes the hortl program; Samba, users, shares, backups and keys stay.
# Aufruf / usage: sudo /opt/hortl/uninstall.sh  (oder sudo ./uninstall.sh im Quellordner)
set -e

case "${HORTL_LANG:-${LC_ALL:-${LC_MESSAGES:-${LANG:-}}}}" in
    de*) L=de ;;
    *) L=en ;;
esac
t() { if [ "$L" = de ]; then printf '%s\n' "$1"; else printf '%s\n' "$2"; fi; }

if [ "$(id -u)" -ne 0 ]; then
    t "Bitte mit Root-Rechten starten:  sudo $0" "Please run as root:  sudo $0"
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
if [ -L /usr/local/bin/hortl ]; then rm -f /usr/local/bin/hortl; fi
rm -rf /opt/hortl

t "hortl wurde entfernt." "hortl has been removed."
[ "$found_timer" -eq 1 ] && t "Die automatischen Datensicherungen wurden abgeschaltet." \
                              "The automatic backups have been switched off."
t "Unverändert geblieben sind:" "Left unchanged:"
t "  /etc/samba/smb.conf    (läuft weiter wie bisher)" \
  "  /etc/samba/smb.conf    (keeps working as before)"
t "  /etc/hortl/            (Konfiguration, rclone-Zugang, Sicherungs-SCHLÜSSEL)" \
  "  /etc/hortl/            (configuration, rclone access, backup KEYS)"
t "  /var/backups/hortl/    (Konfigurations-Sicherungen inkl. smb.conf.original)" \
  "  /var/backups/hortl/    (configuration backups incl. smb.conf.original)"
t "  gesicherte Daten auf USB-Platte / in der Cloud" \
  "  backed-up data on the USB disk / in the cloud"
