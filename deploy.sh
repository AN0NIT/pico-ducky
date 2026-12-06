#!/usr/bin/env bash

#
# deploy.sh - Deploys CircuitPython libraries and Pico-Ducky scripts to a
# Raspberry Pi Pico / Pico 2 W, or wipes the board using a universal nuke UF2 file.
#
# Usage:
#   ./deploy.sh [--mode Insert|Nuke] [--dest PATH] [--bundle-lib PATH]
#               [--uf2 PATH] [--nuke-uf2 PATH] [--repo-dir PATH]

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

MODE="Insert"
DEST_DIR="/media/$USER/CIRCUITPY"
BUNDLE_LIB_DIR="${SCRIPT_DIR}/circuit_python_files/lib"
CIRCUITPYTHON_UF2="${SCRIPT_DIR}/circuit_python_files/circuitpython.uf2"
NUKE_UF2="${SCRIPT_DIR}/circuit_python_files/flash_nuke.uf2"
REPO_DIR="${SCRIPT_DIR}"

usage() {
    cat <<EOF
Usage: $(basename "$0") [OPTIONS]

Options:
  --mode <Insert|Nuke>   Operation mode (default: Insert)
  --dest <PATH>          Target mount path for the Pico (RPI-RP2 or CIRCUITPY)
                         (default: $DEST_DIR)
  --bundle-lib <PATH>    Path to extracted Adafruit CircuitPython Bundle "lib" directory
                         (default: $BUNDLE_LIB_DIR)
  --uf2 <PATH>           Path to CircuitPython .uf2 firmware file
                         (default: $CIRCUITPYTHON_UF2)
  --nuke-uf2 <PATH>      Path to flash_nuke.uf2 file for Nuke mode
                         (default: $NUKE_UF2)
  --repo-dir <PATH>      Path to local pico-ducky repository
                         (default: $REPO_DIR)
  -h, --help             Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --mode)
            MODE="$2"
            shift 2
            ;;
        --dest)
            DEST_DIR="$2"
            shift 2
            ;;
        --bundle-lib)
            BUNDLE_LIB_DIR="$2"
            shift 2
            ;;
        --uf2)
            CIRCUITPYTHON_UF2="$2"
            shift 2
            ;;
        --nuke-uf2)
            NUKE_UF2="$2"
            shift 2
            ;;
        --repo-dir)
            REPO_DIR="$2"
            shift 2
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "[ERROR] Unknown option: $1" >&2
            usage
            exit 1
            ;;
    esac
done

if [[ "$MODE" != "Insert" && "$MODE" != "Nuke" ]]; then
    echo "[ERROR] Invalid mode '$MODE'. Must be 'Insert' or 'Nuke'." >&2
    exit 1
fi

LIB_DEST="${DEST_DIR%/}/lib"

if [[ "$MODE" == "Nuke" ]]; then
    echo ""
    echo "!! DANGER ZONE !!"
    echo "This will completely erase all scripts and data stored on your Pico!"
    read -r -p "Are you absolutely sure you want to run the NUKE file? (y/N) " CONFIRM
    if [[ ! "$CONFIRM" =~ ^[yY]$ ]]; then
        echo "[CANCELLED] Operation cancelled by user. No changes were made."
        exit 0
    fi

    if [[ ! -d "$DEST_DIR" ]]; then
        echo "[ERROR] Target path '$DEST_DIR' is not mounted. Connect Pico in BOOTSEL (RPI-RP2) mode." >&2
        exit 1
    fi

    echo "[WARNING] Mode: NUKE triggered. Wiping Pico storage..."
    if [[ -f "$NUKE_UF2" ]]; then
        cp -f "$NUKE_UF2" "$DEST_DIR/"
        sync
        echo "[OK] Nuke UF2 successfully copied to $DEST_DIR"
        echo "[INFO] The board will reboot into RPI-RP2 bootloader mode in a moment."
    else
        echo "[ERROR] Could not find '$NUKE_UF2'. Pass --nuke-uf2 <path>." >&2
        exit 1
    fi
    exit 0
fi

# --- Insert Mode ---
echo "[START] Mode: INSERT triggered. Deploying Pico-Ducky files..."

if [[ ! -d "$DEST_DIR" ]]; then
    echo "[ERROR] Target path '$DEST_DIR' is missing. Connect Pico in BOOTSEL (RPI-RP2) or Setup Mode." >&2
    exit 1
fi

# If the root path exists but there is no lib directory, flash CircuitPython
if [[ ! -d "$LIB_DEST" ]]; then
    echo "[WARNING] CircuitPython filesystem not detected. Flashing OS..."
    if [[ -f "$CIRCUITPYTHON_UF2" ]]; then
        echo "[WAIT] Copying CircuitPython UF2 file to Pico..."
        cp -f "$CIRCUITPYTHON_UF2" "$DEST_DIR/"
        sync

        echo "[WAIT] Waiting for Pico to reboot and mount CIRCUITPY..."
        TIMEOUT=20
        COUNTER=0
        while [[ ! -d "$LIB_DEST" && $COUNTER -lt $TIMEOUT ]]; do
            sleep 1
            ((COUNTER++))
        done

        if [[ ! -d "$LIB_DEST" ]]; then
            mkdir -p "$LIB_DEST"
        fi
    else
        echo "[ERROR] CircuitPython firmware file not found at '$CIRCUITPYTHON_UF2'. Pass --uf2 <path>." >&2
        exit 1
    fi
fi

if [[ ! -d "$LIB_DEST" ]]; then
    echo "[ERROR] '$LIB_DEST' is still inaccessible. Ensure your GP0/GND setup jumper wire is attached." >&2
    exit 1
fi

if [[ ! -d "$BUNDLE_LIB_DIR" ]]; then
    echo "[ERROR] Adafruit bundle lib directory not found at '$BUNDLE_LIB_DIR'. Pass --bundle-lib <path>." >&2
    exit 1
fi

# 1. Copy required library folders
echo "[COPY] Copying library folders..."
for FOLDER in adafruit_hid asyncio adafruit_wsgi; do
    SRC="${BUNDLE_LIB_DIR%/}/${FOLDER}"
    if [[ -d "$SRC" ]]; then
        cp -rf "$SRC" "$LIB_DEST/"
    else
        echo "[WARN] Missing library folder: $SRC" >&2
    fi
done

# 2. Copy standalone library modules (.mpy)
echo "[COPY] Copying library modules..."
for MODULE in adafruit_debouncer.mpy adafruit_ticks.mpy; do
    SRC="${BUNDLE_LIB_DIR%/}/${MODULE}"
    if [[ -f "$SRC" ]]; then
        cp -f "$SRC" "$LIB_DEST/"
    else
        echo "[WARN] Missing library module: $SRC" >&2
    fi
done

# 3. Copy core pico-ducky Python scripts to the root of the drive
echo "[DEPLOY] Deploying Pico-Ducky scripts to $DEST_DIR..."
cp -f "${REPO_DIR%/}"/*.py "$DEST_DIR/"
cp -f "${REPO_DIR%/}"/*.dd "$DEST_DIR/"
sync

echo "[OK] Pico-Ducky files successfully deployed!"
