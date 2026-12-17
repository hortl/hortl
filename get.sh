#!/bin/sh
# hortl - One-Click-Installation
#
#   curl -fsSL https://raw.githubusercontent.com/GITHUB-NAME/hortl/main/get.sh | sudo sh
#
# Ohne Rückfragen (alle benötigten Pakete werden installiert):
#   curl -fsSL https://raw.githubusercontent.com/GITHUB-NAME/hortl/main/get.sh | sudo sh -s -- --yes
#
# Bestimmte Version statt des neuesten Stands:
#   ... | sudo HORTL_REF=v1.6.0 sh
#
# Das Skript lädt den Quellcode als Archiv herunter (git wird nicht benötigt),
# ruft install.sh auf und räumt danach wieder auf. Ein Update ist derselbe Aufruf.
set -eu

REPO="${HORTL_REPO:-GITHUB-NAME/hortl}"
REF="${HORTL_REF:-main}"
URL="${HORTL_URL:-https://github.com/$REPO/archive/$REF.tar.gz}"

say()  { printf '\033[1;36m==>\033[0m %s\n' "$*"; }
fail() { printf '\033[1;31mFehler:\033[0m %s\n' "$*" >&2; exit 1; }

[ "$(id -u)" -eq 0 ] || fail "bitte mit sudo starten:  curl -fsSL <adresse>/get.sh | sudo sh"
command -v apt-get >/dev/null 2>&1 \
    || fail "hortl braucht ein Debian-basiertes System (Raspberry Pi OS, Debian, Ubuntu)."
command -v tar >/dev/null 2>&1 || fail "tar fehlt."

TMP=$(mktemp -d /tmp/hortl-install.XXXXXX)
trap 'rm -rf "$TMP"' EXIT INT TERM

say "Lade hortl: $URL"
if command -v curl >/dev/null 2>&1; then
    curl -fsSL "$URL" -o "$TMP/hortl.tar.gz" || fail "Download fehlgeschlagen: $URL"
elif command -v wget >/dev/null 2>&1; then
    wget -qO "$TMP/hortl.tar.gz" "$URL" || fail "Download fehlgeschlagen: $URL"
else
    fail "weder curl noch wget gefunden (sudo apt install curl)."
fi

mkdir "$TMP/src"
tar -xzf "$TMP/hortl.tar.gz" -C "$TMP/src" --strip-components=1 --no-same-owner \
    || fail "Archiv konnte nicht entpackt werden."
[ -f "$TMP/src/install.sh" ] && [ -d "$TMP/src/hortl" ] \
    || fail "Das Archiv enthält kein hortl."

say "Installiere ..."
sh "$TMP/src/install.sh" "$@"
