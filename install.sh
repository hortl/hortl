#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# Installiert hortl nach /opt/hortl und legt den Befehl
# /usr/local/sbin/hortl an.
#   sudo ./install.sh          fragt vor jeder Paketinstallation nach
#   sudo ./install.sh --yes    beantwortet alle Fragen mit "ja"
# Auch per get.sh (One-Click) aufrufbar; Fragen kommen dann vom Terminal.
# Meldungen auf Deutsch, wenn die Systemsprache Deutsch ist, sonst Englisch.
set -e

case "${HORTL_LANG:-${LC_ALL:-${LC_MESSAGES:-${LANG:-}}}}" in
    de*) L=de ;;
    *) L=en ;;
esac
t() {  # t "deutsch" "english"
    if [ "$L" = de ]; then printf '%s\n' "$1"; else printf '%s\n' "$2"; fi
}

ASSUME_YES=${HORTL_YES:-0}
for arg in "$@"; do
    case "$arg" in
        -y|--yes) ASSUME_YES=1 ;;
        -h|--help)
            t "Aufruf: sudo ./install.sh [--yes]" "Usage: sudo ./install.sh [--yes]"
            exit 0 ;;
        *) t "Unbekannte Option: $arg" "Unknown option: $arg"; exit 1 ;;
    esac
done

PREFIX=${HORTL_PREFIX:-/opt/hortl}
BIN=${HORTL_BIN:-/usr/local/sbin/hortl}
# /usr/local/sbin steht unter Debian nur im Suchpfad von root. Damit
# "hortl --dry-run" auch ohne sudo funktioniert, zusätzlich ein Verweis hier:
LINK=${HORTL_LINK:-/usr/local/bin/hortl}
SRC=$(cd "$(dirname "$0")" && pwd)

if [ "$(id -u)" -ne 0 ]; then
    t "Bitte mit Root-Rechten starten:  sudo ./install.sh" \
      "Please run as root:  sudo ./install.sh"
    exit 1
fi

ask() {  # ask "Frage" -> 0 = ja (Standard), 1 = nein
    if [ "$L" = de ]; then printf "%s [J/n] " "$1"; else printf "%s [Y/n] " "$1"; fi
    if [ "$ASSUME_YES" = 1 ]; then
        t "j" "y"
        return 0
    fi
    # Bei "curl ... | sudo sh" ist stdin das Skript selbst -> vom Terminal lesen
    if [ -t 0 ]; then
        read -r answer || answer=""
    elif [ -r /dev/tty ] && (: < /dev/tty) 2>/dev/null; then
        read -r answer < /dev/tty || answer=""
    else
        t "j  (keine Eingabe möglich - Standard)" "y  (no input possible - default)"
        answer=""
    fi
    case "$answer" in
        n|N|nein|Nein|no|No) return 1 ;;
        *) return 0 ;;
    esac
}

if ! command -v apt-get >/dev/null 2>&1; then
    t "hortl braucht ein Debian-basiertes System (Debian, Ubuntu, Raspberry Pi OS)." \
      "hortl needs a Debian-based system (Debian, Ubuntu, Raspberry Pi OS)."
    exit 1
fi

echo
t "hortl ist freie Software (GPL-3.0-or-later) und kommt OHNE JEDE GEWÄHRLEISTUNG." \
  "hortl is free software (GPL-3.0-or-later) and comes WITHOUT ANY WARRANTY."
t "Die Nutzung erfolgt auf eigene Verantwortung - sichere deine Daten vorher." \
  "You use it at your own risk - back up your data first."
echo

installed() {
    dpkg-query -W -f='${Status}' "$1" 2>/dev/null | grep -q "install ok installed"
}

# --- Pakete --------------------------------------------------------------
missing=""
for pkg in python3 samba whiptail; do
    installed "$pkg" || missing="$missing $pkg"
done
if [ -n "$missing" ]; then
    t "Folgende Pakete fehlen:$missing" "These packages are missing:$missing"
    if ask "$(t "Jetzt installieren?" "Install them now?")"; then
        apt-get update
        # shellcheck disable=SC2086  # Paketliste soll in Woerter zerfallen
        DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends $missing
    else
        t "Abgebrochen - hortl braucht diese Pakete." "Cancelled - hortl needs these packages."
        exit 1
    fi
fi

if ! installed wsdd2 && ! installed wsdd-server && ! installed wsdd; then
    echo
    t "Damit der Server im Windows-Explorer unter 'Netzwerk' erscheint, wird wsdd benötigt." \
      "wsdd is needed so that the server appears in Windows Explorer under 'Network'."
    if ask "$(t "wsdd jetzt installieren?" "Install wsdd now?")"; then
        for pkg in wsdd2 wsdd-server wsdd; do
            if apt-cache policy "$pkg" 2>/dev/null | grep -q "Candidate: [0-9]"; then
                DEBIAN_FRONTEND=noninteractive apt-get install -y "$pkg"
                systemctl enable --now "$pkg" || true
                break
            fi
        done
    else
        t "Übersprungen - später über 'hortl' -> '5 Windows' möglich." \
          "Skipped - possible later via 'hortl' -> '5 Windows'."
    fi
fi

# --- Umzug einer älteren Installation ----------------------------------------
# Frühere Namen: "smb-config" (bis 1.4.0) und "filebox" (bis 2.0.1).
migrated=0
for old in filebox smb-config; do
    [ -d "/etc/$old" ] && [ ! -d /etc/hortl ] || continue
    echo
    t "Gefunden: ältere Installation unter dem Namen '$old'." \
      "Found: older installation under the name '$old'."
    t "Einstellungen, Sicherungsschlüssel und frühere Stände ziehen nach /etc/hortl," \
      "Settings, backup keys and earlier versions move to /etc/hortl,"
    t "/var/backups/hortl und /var/lib/hortl um. Der Befehl heißt danach 'hortl'." \
      "/var/backups/hortl and /var/lib/hortl. The command is then called 'hortl'."
    if ! ask "$(t "Jetzt umziehen?" "Move now?")"; then
        t "Abgebrochen - nichts wurde verändert." "Cancelled - nothing was changed."
        exit 1
    fi
    for timer in /etc/systemd/system/"$old"-backup-*.timer; do
        [ -e "$timer" ] || continue
        systemctl disable --now "$(basename "$timer")" || true
        rm -f "$timer"
    done
    rm -f "/etc/systemd/system/$old-backup@.service"
    systemctl daemon-reload || true
    mv "/etc/$old" /etc/hortl
    if [ -d "/var/backups/$old" ]; then mv "/var/backups/$old" /var/backups/hortl; fi
    if [ -d "/var/lib/$old" ]; then mv "/var/lib/$old" /var/lib/hortl; fi
    if [ -f "/etc/samba/$old.local.conf" ]; then
        mv "/etc/samba/$old.local.conf" /etc/samba/hortl.local.conf
    fi
    if grep -q "^# $old:" /etc/fstab 2>/dev/null; then
        cp -a /etc/fstab /etc/fstab.hortl.bak
        sed -i "s/^# $old:/# hortl:/" /etc/fstab
    fi
    rm -f "/usr/local/sbin/$old"
    rm -rf "/opt/$old"
    migrated=1
done

# --- Programm --------------------------------------------------------------
rm -rf "$PREFIX/hortl"
mkdir -p "$PREFIX"
cp -r "$SRC/hortl" "$PREFIX/"
cp "$SRC/uninstall.sh" "$PREFIX/uninstall.sh"
if [ -f "$SRC/LICENSE" ]; then cp "$SRC/LICENSE" "$PREFIX/LICENSE"; fi
find "$PREFIX" -name "__pycache__" -type d -exec rm -rf {} +
chmod -R u=rwX,go=rX "$PREFIX"
chmod 755 "$PREFIX/uninstall.sh"

mkdir -p "$(dirname "$BIN")"
cat > "$BIN" <<EOF
#!/bin/sh
PYTHONPATH=$PREFIX exec python3 -m hortl "\$@"
EOF
chmod 755 "$BIN"
if [ -n "$LINK" ] && [ "$LINK" != "$BIN" ]; then
    mkdir -p "$(dirname "$LINK")"
    ln -sf "$BIN" "$LINK"
fi

if [ "$migrated" -eq 1 ]; then
    echo
    t "Erzeuge smb.conf und Sicherungs-Timer unter dem neuen Namen ..." \
      "Generating smb.conf and backup timers under the new name ..."
    "$BIN" apply || t "Bitte 'sudo hortl' starten und die Meldung prüfen." \
                      "Please start 'sudo hortl' and check the message."
fi

echo
PYTHONPATH=$PREFIX python3 -m hortl.banner || true
echo
t "hortl ist installiert. Starten mit:" "hortl is installed. Start it with:"
echo "    sudo hortl"
t "Probelauf ohne Änderungen:" "Dry run without changes:"
echo "    hortl --dry-run"
