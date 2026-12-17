#!/bin/sh
# kistl - One-Click-Installation
#
#   curl -fsSL https://raw.githubusercontent.com/GITHUB-NAME/kistl/main/get.sh | sudo sh
#
# Ohne Rückfragen (alle benötigten Pakete werden installiert):
#   curl -fsSL https://raw.githubusercontent.com/GITHUB-NAME/kistl/main/get.sh | sudo sh -s -- --yes
#
# Bestimmte Version statt des neuesten Stands:
#   ... | sudo KISTL_REF=v1.6.0 sh
#
# Das Skript lädt den Quellcode als Archiv herunter (git wird nicht benötigt),
# ruft install.sh auf und räumt danach wieder auf. Ein Update ist derselbe Aufruf.
set -eu

REPO="${KISTL_REPO:-GITHUB-NAME/kistl}"
REF="${KISTL_REF:-main}"
URL="${KISTL_URL:-https://github.com/$REPO/archive/$REF.tar.gz}"

say()  { printf '\033[1;36m==>\033[0m %s\n' "$*"; }
fail() { printf '\033[1;31mFehler:\033[0m %s\n' "$*" >&2; exit 1; }

[ "$(id -u)" -eq 0 ] || fail "bitte mit sudo starten:  curl -fsSL <adresse>/get.sh | sudo sh"
command -v apt-get >/dev/null 2>&1 \
    || fail "kistl braucht ein Debian-basiertes System (Raspberry Pi OS, Debian, Ubuntu)."
command -v tar >/dev/null 2>&1 || fail "tar fehlt."

TMP=$(mktemp -d /tmp/kistl-install.XXXXXX)
trap 'rm -rf "$TMP"' EXIT INT TERM

say "Lade kistl: $URL"
if command -v curl >/dev/null 2>&1; then
    curl -fsSL "$URL" -o "$TMP/kistl.tar.gz" || fail "Download fehlgeschlagen: $URL"
elif command -v wget >/dev/null 2>&1; then
    wget -qO "$TMP/kistl.tar.gz" "$URL" || fail "Download fehlgeschlagen: $URL"
else
    fail "weder curl noch wget gefunden (sudo apt install curl)."
fi

mkdir "$TMP/src"
tar -xzf "$TMP/kistl.tar.gz" -C "$TMP/src" --strip-components=1 --no-same-owner \
    || fail "Archiv konnte nicht entpackt werden."
[ -f "$TMP/src/install.sh" ] && [ -d "$TMP/src/kistl" ] \
    || fail "Das Archiv enthält kein kistl."

say "Installiere ..."
sh "$TMP/src/install.sh" "$@"
