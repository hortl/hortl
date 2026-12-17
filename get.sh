#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# hortl - One-Click-Installation / one-click installation
#
#   curl -fsSL https://hortl.de/install | sudo sh
#
# Ohne Rückfragen / without questions:
#   curl -fsSL https://hortl.de/install | sudo sh -s -- --yes
#
# Bestimmte Version / specific version:
#   curl -fsSL https://hortl.de/install | sudo HORTL_REF=v2.2.0 sh
#
# Das Skript lädt den Quellcode als Archiv herunter (git wird nicht benötigt),
# ruft install.sh auf und räumt danach wieder auf. Ein Update ist derselbe Aufruf.
# Downloads the source archive (no git needed), runs install.sh and cleans up.
#
#   HORTL_REPO=name/hortl   Archiv stattdessen von GitHub / archive from GitHub
#   HORTL_URL=https://...   Archiv von eigener Adresse / archive from own address
set -eu

REF="${HORTL_REF:-latest}"
if [ -n "${HORTL_REPO:-}" ]; then
    [ "$REF" = latest ] && REF=main
    DEFAULT_URL="https://github.com/$HORTL_REPO/archive/$REF.tar.gz"
else
    DEFAULT_URL="https://hortl.de/download/hortl-$REF.tar.gz"
fi
URL="${HORTL_URL:-$DEFAULT_URL}"

case "${HORTL_LANG:-${LC_ALL:-${LC_MESSAGES:-${LANG:-}}}}" in
    de*) L=de ;;
    *) L=en ;;
esac
t() { if [ "$L" = de ]; then printf '%s' "$1"; else printf '%s' "$2"; fi; }
say()  { printf '\033[1;36m==>\033[0m %s\n' "$*"; }
fail() { printf '\033[1;31m%s:\033[0m %s\n' "$(t Fehler Error)" "$*" >&2; exit 1; }

[ "$(id -u)" -eq 0 ] || fail "$(t "bitte mit sudo starten" "please run with sudo"):  curl -fsSL https://hortl.de/install | sudo sh"
command -v apt-get >/dev/null 2>&1 \
    || fail "$(t "hortl braucht ein Debian-basiertes System (Debian, Ubuntu, Raspberry Pi OS)." \
                 "hortl needs a Debian-based system (Debian, Ubuntu, Raspberry Pi OS).")"
command -v tar >/dev/null 2>&1 || fail "$(t "tar fehlt." "tar is missing.")"

TMP=$(mktemp -d /tmp/hortl-install.XXXXXX)
trap 'rm -rf "$TMP"' EXIT INT TERM

say "$(t "Lade hortl" "Downloading hortl"): $URL"
if command -v curl >/dev/null 2>&1; then
    curl -fsSL "$URL" -o "$TMP/hortl.tar.gz" || fail "$(t "Download fehlgeschlagen" "Download failed"): $URL"
elif command -v wget >/dev/null 2>&1; then
    wget -qO "$TMP/hortl.tar.gz" "$URL" || fail "$(t "Download fehlgeschlagen" "Download failed"): $URL"
else
    fail "$(t "weder curl noch wget gefunden (sudo apt install curl)." \
              "neither curl nor wget found (sudo apt install curl).")"
fi

mkdir "$TMP/src"
tar -xzf "$TMP/hortl.tar.gz" -C "$TMP/src" --strip-components=1 --no-same-owner \
    || fail "$(t "Archiv konnte nicht entpackt werden." "Archive could not be unpacked.")"
[ -f "$TMP/src/install.sh" ] && [ -d "$TMP/src/hortl" ] \
    || fail "$(t "Das Archiv enthält kein hortl." "The archive does not contain hortl.")"

say "$(t "Installiere ..." "Installing ...")"
sh "$TMP/src/install.sh" "$@"
