#!/bin/bash
# install.sh — symlinks filament_adc_sensor.py into Klipper's extras directory.
# Usage: bash install.sh [klipper_dir]
#
# Default Klipper directory: ~/klipper
# Override: bash install.sh /path/to/klipper

set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
KLIPPER_DIR="${1:-${HOME}/klipper}"
EXTRAS_DIR="${KLIPPER_DIR}/klippy/extras"
MODULE="filament_adc_sensor.py"
EXCLUDE_FILE="${KLIPPER_DIR}/.git/info/exclude"

# ── Validate ─────────────────────────────────────────────────────────────────

if [ ! -d "${EXTRAS_DIR}" ]; then
    echo "ERROR: Klipper extras directory not found: ${EXTRAS_DIR}"
    echo "  Pass the correct Klipper path as the first argument."
    exit 1
fi

# ── Install symlink ───────────────────────────────────────────────────────────

TARGET="${EXTRAS_DIR}/${MODULE}"
ln -sf "${SCRIPT_DIR}/${MODULE}" "${TARGET}"
echo "Installed: ${TARGET} -> ${SCRIPT_DIR}/${MODULE}"

# ── Add to git exclude so Klipper's repo doesn't track it ────────────────────

if [ -f "${EXCLUDE_FILE}" ]; then
    ENTRY="klippy/extras/${MODULE}"
    if ! grep -qF "${ENTRY}" "${EXCLUDE_FILE}"; then
        echo "${ENTRY}" >> "${EXCLUDE_FILE}"
        echo "Added '${ENTRY}' to ${EXCLUDE_FILE}"
    fi
fi

echo ""
echo "Done. Restart Klipper (sudo systemctl restart klipper) and add the"
echo "[filament_adc_sensor] section to your printer.cfg."
