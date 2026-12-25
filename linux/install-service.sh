#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
INSTALL_DIR="${HOME}/.local/share/turzx-monitor"
SERVICE_DIR="${HOME}/.config/systemd/user"

mkdir -p "${INSTALL_DIR}" "${SERVICE_DIR}"
cp -r "${SCRIPT_DIR}/turzx-monitor.py" "${SCRIPT_DIR}/logos" "${SCRIPT_DIR}/requirements.txt" "${INSTALL_DIR}/"

python3 -m venv "${INSTALL_DIR}/.venv"
"${INSTALL_DIR}/.venv/bin/pip" install --upgrade pip
"${INSTALL_DIR}/.venv/bin/pip" install -r "${INSTALL_DIR}/requirements.txt"

cp "${SCRIPT_DIR}/linux/turzx-monitor.service" "${SERVICE_DIR}/turzx-monitor.service"
systemctl --user daemon-reload
systemctl --user enable --now turzx-monitor.service

echo "Installed and started turzx-monitor.service."
echo "Note: Make sure your user has serial port access (e.g. 'sudo usermod -aG dialout \$USER' on Fedora/Bazzite/Ubuntu or 'uucp' on Arch/CachyOS), then log out and back in."
