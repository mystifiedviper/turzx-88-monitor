#!/usr/bin/env bash
set -euo pipefail

systemctl --user disable --now turzx-monitor.service 2>/dev/null || true
rm -f "${HOME}/.config/systemd/user/turzx-monitor.service"
systemctl --user daemon-reload
echo "Stopped and removed turzx-monitor.service."
