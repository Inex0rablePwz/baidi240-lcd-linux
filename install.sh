#!/usr/bin/env bash
# Install the Baidi 240 LCD telemetry daemon as a systemd service.
# Run from the repository root: ./install.sh
set -euo pipefail

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALL_DIR="/opt/baidi-lcd"
UNIT_FILE="/etc/systemd/system/baidi-lcd.service"

command -v python3 >/dev/null 2>&1 || { echo "python3 не найден" >&2; exit 1; }
command -v systemctl >/dev/null 2>&1 || { echo "systemd не найден" >&2; exit 1; }

if [ "$(id -u)" -eq 0 ]; then
    SUDO=""
else
    SUDO="sudo"
fi

echo "==> Устанавливаем демон в $INSTALL_DIR"
$SUDO install -d -m 755 "$INSTALL_DIR"
$SUDO install -m 755 "$SRC_DIR/baidi_lcd.py" "$INSTALL_DIR/baidi_lcd.py"
$SUDO install -m 644 "$SRC_DIR/baidi-lcd.service" "$UNIT_FILE"

echo "==> Перезагружаем systemd и включаем сервис"
$SUDO systemctl daemon-reload
$SUDO systemctl enable --now baidi-lcd.service

echo
echo "Готово. Проверка:"
echo "  systemctl status baidi-lcd"
echo "  journalctl -u baidi-lcd -f"
echo
echo "Если экран чёрный после выхода из сна: sudo systemctl restart baidi-lcd"
