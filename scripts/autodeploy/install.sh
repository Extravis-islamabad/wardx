#!/bin/bash
# Installs the automatic deployment on the server. Run once: sudo bash install.sh
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "Run with sudo"; exit 1; }
HERE=$(cd "$(dirname "$0")" && pwd)
[ -d /home/PAM/wardx/.git ] || { echo "PAMX is not in /home/PAM/wardx"; exit 1; }
# The deployment runs as root; git refuses a folder of another user unless it is listed.
if [ "$(stat -c %u /home/PAM/wardx)" != 0 ] \
  && ! git config --system --get-all safe.directory | grep -qxF /home/PAM/wardx; then
  git config --system --add safe.directory /home/PAM/wardx
fi
install -m 755 "$HERE/pamx-autodeploy.sh" /usr/local/sbin/pamx-autodeploy
install -m 644 "$HERE/pamx-autodeploy.service" "$HERE/pamx-autodeploy.timer" /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now pamx-autodeploy.timer
echo "Installed. Follow it with: journalctl -fu pamx-autodeploy"
echo "Turn it off with:          sudo systemctl disable --now pamx-autodeploy.timer"
