#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# End-to-end test for CI: installs hortl into a fresh Debian/Ubuntu container,
# creates a share and checks access with smbclient.
# Run as root inside a disposable container, from the repository root:
#   sh tests/e2e/smoke.sh
# Never run this on a real server: it creates users and starts smbd.
set -eu

step() { printf '\n==> %s\n' "$*"; }
fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

[ "$(id -u)" -eq 0 ] || fail "must run as root (in a container)"
[ -f /.dockerenv ] || [ -n "${CI:-}" ] || fail "refusing to run outside a container/CI"

step "Base packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq --no-install-recommends smbclient procps ca-certificates restic rclone >/dev/null

# Containers have no systemd: a minimal systemctl that starts smbd directly.
if ! command -v systemctl >/dev/null 2>&1 || ! systemctl is-system-running >/dev/null 2>&1; then
    step "Install systemctl stand-in (no systemd in container)"
    cat > /usr/local/bin/systemctl <<'SH'
#!/bin/sh
echo "[fake systemctl] $*" >&2
for a in "$@"; do last=$a; done
case "$1" in
    is-active) shift; [ "$1" = --quiet ] && shift
               [ "$1" = smbd ] && pgrep -x smbd >/dev/null; exit $? ;;
    start|restart) [ "$last" = smbd ] || exit 0
               pkill -x smbd 2>/dev/null || true; sleep 1; smbd -D; exit 0 ;;
    reload)    [ "$last" = smbd ] && pkill -HUP -x smbd; exit 0 ;;
    show)      echo ""; exit 0 ;;
    *)         exit 0 ;;
esac
SH
    chmod 755 /usr/local/bin/systemctl
fi

step "Install hortl"
sh ./install.sh --yes
hortl --version
command -v hortl
[ -x /usr/local/sbin/hortl ] || fail "wrapper missing"

step "Create Samba user"
id anna >/dev/null 2>&1 || useradd -M -s /usr/sbin/nologin anna
printf 'Test-pw-123\nTest-pw-123\n' | smbpasswd -s -a anna >/dev/null

step "Write hortl configuration"
mkdir -p /srv/familie
PYTHONPATH=/opt/hortl python3 - <<'PY'
from hortl import about
from hortl.model import Config, Share, User, WRITE
cfg = Config()
cfg.users.append(User(name="anna"))
cfg.shares.append(Share(name="Familie", path="/srv/familie",
                        comment="e2e test", access={"anna": WRITE}))
cfg.language = "en"
cfg.accepted_terms = about.TERMS_VERSION
cfg.save("/etc/hortl/config.json")
PY

step "hortl apply"
hortl apply
grep -q '^\[Familie\]' /etc/samba/smb.conf || fail "share missing in smb.conf"
testparm -s /etc/samba/smb.conf >/dev/null 2>&1 || fail "testparm rejects smb.conf"
id -nG anna | grep -qw smbdata || fail "anna not in group smbdata"
chgrp smbdata /srv/familie && chmod 2775 /srv/familie

step "Wait for smbd"
i=0
until smbclient -L localhost -U 'anna%Test-pw-123' >/dev/null 2>&1; do
    i=$((i + 1)); [ "$i" -lt 15 ] || fail "smbd does not answer"; sleep 1
done
smbclient -L localhost -U 'anna%Test-pw-123' 2>/dev/null | grep -q Familie || fail "share not listed"

step "Write and read a file over SMB"
echo "hello from hortl e2e" > /tmp/e2e.txt
smbclient //localhost/Familie -U 'anna%Test-pw-123' -c 'put /tmp/e2e.txt e2e.txt; ls' >/dev/null
[ "$(cat /srv/familie/e2e.txt)" = "hello from hortl e2e" ] || fail "file not written"
if smbclient //localhost/Familie -N -c ls >/dev/null 2>&1; then fail "guest access must be denied"; fi

step "Backup and restore"
python3 tests/e2e/backup_restore.py

step "Uninstall"
sh /opt/hortl/uninstall.sh
[ ! -e /usr/local/sbin/hortl ] && [ ! -e /usr/local/bin/hortl ] || fail "uninstall left the command"
[ -f /etc/hortl/config.json ] || fail "uninstall must keep the configuration"

printf '\nALL E2E CHECKS PASSED\n'
