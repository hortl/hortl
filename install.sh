#!/bin/sh
# Installiert smb-config nach /opt/smb-config und legt den Befehl
# /usr/local/sbin/smb-config an.   Aufruf:  sudo ./install.sh
set -e

PREFIX=/opt/smb-config
BIN=/usr/local/sbin/smb-config
SRC=$(cd "$(dirname "$0")" && pwd)

if [ "$(id -u)" -ne 0 ]; then
    echo "Bitte mit Root-Rechten starten:  sudo ./install.sh"
    exit 1
fi

ask() {  # ask "Frage" -> 0 = ja (Standard), 1 = nein
    printf "%s [J/n] " "$1"
    read -r answer || answer=""
    case "$answer" in
        n|N|nein|Nein) return 1 ;;
        *) return 0 ;;
    esac
}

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
        DEBIAN_FRONTEND=noninteractive apt-get install -y $missing
    else
        echo "Abgebrochen - smb-config braucht diese Pakete."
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
        echo "Übersprungen - später über 'smb-config' -> '5 Windows' möglich."
    fi
fi

# --- Programm --------------------------------------------------------------
rm -rf "$PREFIX/smb_config"
mkdir -p "$PREFIX"
cp -r "$SRC/smb_config" "$PREFIX/"
find "$PREFIX" -name "__pycache__" -type d -exec rm -rf {} +
chmod -R u=rwX,go=rX "$PREFIX"

cat > "$BIN" <<EOF
#!/bin/sh
PYTHONPATH=$PREFIX exec python3 -m smb_config "\$@"
EOF
chmod 755 "$BIN"

echo
PYTHONPATH=$PREFIX python3 -m smb_config.banner || true
echo
echo "Easy File Server ist installiert. Starten mit:"
echo "    sudo smb-config"
echo "Probelauf ohne Änderungen:"
echo "    smb-config --dry-run"
