#!/bin/sh
# Installiert filebox nach /opt/filebox und legt den Befehl
# /usr/local/sbin/filebox an.
#   sudo ./install.sh          fragt vor jeder Paketinstallation nach
#   sudo ./install.sh --yes    beantwortet alle Fragen mit "ja"
# Auch per get.sh (One-Click) aufrufbar; Fragen kommen dann vom Terminal.
set -e

ASSUME_YES=${FILEBOX_YES:-0}
for arg in "$@"; do
    case "$arg" in
        -y|--yes) ASSUME_YES=1 ;;
        -h|--help)
            echo "Aufruf: sudo ./install.sh [--yes]"
            exit 0 ;;
        *) echo "Unbekannte Option: $arg"; exit 1 ;;
    esac
done

PREFIX=${FILEBOX_PREFIX:-/opt/filebox}
BIN=${FILEBOX_BIN:-/usr/local/sbin/filebox}
SRC=$(cd "$(dirname "$0")" && pwd)

if [ "$(id -u)" -ne 0 ]; then
    echo "Bitte mit Root-Rechten starten:  sudo ./install.sh"
    exit 1
fi

ask() {  # ask "Frage" -> 0 = ja (Standard), 1 = nein
    printf "%s [J/n] " "$1"
    if [ "$ASSUME_YES" = 1 ]; then
        echo "j"
        return 0
    fi
    # Bei "curl ... | sudo sh" ist stdin das Skript selbst -> vom Terminal lesen
    if [ -t 0 ]; then
        read -r answer || answer=""
    elif [ -r /dev/tty ] && (: < /dev/tty) 2>/dev/null; then
        read -r answer < /dev/tty || answer=""
    else
        echo "j  (keine Eingabe möglich - Standard)"
        answer=""
    fi
    case "$answer" in
        n|N|nein|Nein) return 1 ;;
        *) return 0 ;;
    esac
}

if ! command -v apt-get >/dev/null 2>&1; then
    echo "filebox braucht ein Debian-basiertes System (Raspberry Pi OS, Debian, Ubuntu)."
    exit 1
fi

installed() {
    dpkg-query -W -f='${Status}' "$1" 2>/dev/null | grep -q "install ok installed"
}

# --- Pakete --------------------------------------------------------------
missing=""
for pkg in python3 samba whiptail; do
    installed "$pkg" || missing="$missing $pkg"
done
if [ -n "$missing" ]; then
    echo "Folgende Pakete fehlen:$missing"
    if ask "Jetzt installieren?"; then
        apt-get update
        DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends $missing
    else
        echo "Abgebrochen - filebox braucht diese Pakete."
        exit 1
    fi
fi

if ! installed wsdd2 && ! installed wsdd-server && ! installed wsdd; then
    echo
    echo "Damit der Pi im Windows-Explorer unter 'Netzwerk' erscheint, wird wsdd benötigt."
    if ask "wsdd jetzt installieren?"; then
        for pkg in wsdd2 wsdd-server wsdd; do
            if apt-cache policy "$pkg" 2>/dev/null | grep -q "Candidate: [0-9]"; then
                DEBIAN_FRONTEND=noninteractive apt-get install -y "$pkg"
                systemctl enable --now "$pkg" || true
                break
            fi
        done
    else
        echo "Übersprungen - später über 'filebox' -> '5 Windows' möglich."
    fi
fi

# --- Umzug einer älteren Installation (Name bis 1.4.0: smb-config) ---------
migrated=0
if [ -d /etc/smb-config ] && [ ! -d /etc/filebox ]; then
    echo
    echo "Gefunden: ältere Installation unter dem Namen 'smb-config'."
    echo "Einstellungen, Sicherungsschlüssel und frühere Stände ziehen nach /etc/filebox,"
    echo "/var/backups/filebox und /var/lib/filebox um. Der Befehl heißt danach 'filebox'."
    if ! ask "Jetzt umziehen?"; then
        echo "Abgebrochen - nichts wurde verändert."
        exit 1
    fi
    for timer in /etc/systemd/system/smb-config-backup-*.timer; do
        [ -e "$timer" ] || continue
        systemctl disable --now "$(basename "$timer")" || true
        rm -f "$timer"
    done
    rm -f /etc/systemd/system/smb-config-backup@.service
    systemctl daemon-reload || true
    mv /etc/smb-config /etc/filebox
    [ -d /var/backups/smb-config ] && mv /var/backups/smb-config /var/backups/filebox
    [ -d /var/lib/smb-config ] && mv /var/lib/smb-config /var/lib/filebox
    [ -f /etc/samba/smb-config.local.conf ] && \
        mv /etc/samba/smb-config.local.conf /etc/samba/filebox.local.conf
    if grep -q '^# smb-config:' /etc/fstab 2>/dev/null; then
        cp -a /etc/fstab /etc/fstab.filebox.bak
        sed -i 's/^# smb-config:/# filebox:/' /etc/fstab
    fi
    rm -f /usr/local/sbin/smb-config
    rm -rf /opt/smb-config
    migrated=1
fi

# --- Programm --------------------------------------------------------------
rm -rf "$PREFIX/smb_config" "$PREFIX/filebox"   # smb_config = Programmordner bis 2.0.0
mkdir -p "$PREFIX"
cp -r "$SRC/filebox" "$PREFIX/"
cp "$SRC/uninstall.sh" "$PREFIX/uninstall.sh"
find "$PREFIX" -name "__pycache__" -type d -exec rm -rf {} +
chmod -R u=rwX,go=rX "$PREFIX"
chmod 755 "$PREFIX/uninstall.sh"

cat > "$BIN" <<EOF
#!/bin/sh
PYTHONPATH=$PREFIX exec python3 -m filebox "\$@"
EOF
chmod 755 "$BIN"

if [ "$migrated" -eq 1 ]; then
    echo
    echo "Erzeuge smb.conf und Sicherungs-Timer unter dem neuen Namen ..."
    "$BIN" apply || echo "Bitte 'sudo filebox' starten und die Meldung prüfen."
fi

echo
PYTHONPATH=$PREFIX python3 -m filebox.banner || true
echo
echo "filebox ist installiert. Starten mit:"
echo "    sudo filebox"
echo "Probelauf ohne Änderungen:"
echo "    filebox --dry-run"
