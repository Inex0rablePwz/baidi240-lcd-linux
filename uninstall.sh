#!/usr/bin/env bash
# Remove the Baidi 240 LCD daemon and its systemd service.
set -euo pipefail

INSTALL_DIR="/opt/baidi-lcd"
UNIT_FILE="/etc/systemd/system/baidi-lcd.service"

if [ "$(id -u)" -eq 0 ]; then
    SUDO=""
else
    SUDO="sudo"
fi

echo "==> Останавливаем и удаляем сервис baidi-lcd"
$SUDO systemctl disable --now baidi-lcd.service 2>/dev/null || true
$SUDO rm -f "$UNIT_FILE"
$SUDO rm -f "$INSTALL_DIR/baidi_lcd.py"
$SUDO rmdir "$INSTALL_DIR" 2>/dev/null || true
$SUDO systemctl daemon-reload

echo "Удалено."
