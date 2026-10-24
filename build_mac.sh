#!/bin/bash
# Builds the Mac versions:
#   dist/Czechit Clock.app      - the clock (double-click; settings live in ~/Library/Application Support/Czechit Clock)
#   dist/CzechitClockConsole    - same program from Terminal (--list-ports, --sniff, --replay ...)
#   dist/RS485Capture        - RJ45 bus capture tool (double-click opens it in Terminal)
# Needs Python 3.10+ from python.org (or Homebrew). Run:  bash build_mac.sh
set -e
cd "$(dirname "$0")"

PY=${PYTHON:-python3}
$PY -m venv .venv-mac
source .venv-mac/bin/activate
python -m pip install --upgrade pip
python -m pip uninstall -y pygame >/dev/null 2>&1 || true
python -m pip install -r requirements.txt pyinstaller

rm -rf build dist

python -m PyInstaller --noconfirm --windowed --name "Czechit Clock" \
    --osx-bundle-identifier pro.czechit.clock \
    --add-data "config.json:." czechit_clock.py
python -m PyInstaller --noconfirm --onefile --console --name CzechitClockConsole czechit_clock.py
python -m PyInstaller --noconfirm --onefile --console --name RS485Capture rs485_capture.py

cp config.json dist/config.json
cp -R samples dist/samples
cp README.md LIMITIMER_RJ45_PROTOCOL.md dist/ 2>/dev/null || true

# self-built apps are unsigned: clear the quarantine flag so macOS opens them
xattr -dr com.apple.quarantine "dist/Czechit Clock.app" dist/CzechitClockConsole dist/RS485Capture 2>/dev/null || true

ARCH=$(uname -m)
(cd dist && ditto -c -k --keepParent "Czechit Clock.app" "../Czechit_Clock_mac_${ARCH}.zip")
echo
echo "Done. Apps are in the dist folder (built for ${ARCH})."
echo "  dist/Czechit Clock.app     - the clock"
echo "  dist/CzechitClockConsole   - Terminal version (--list-ports, --replay ...)"
echo "  dist/RS485Capture       - bus capture tool"
echo "Zipped app: Czechit_Clock_mac_${ARCH}.zip"
