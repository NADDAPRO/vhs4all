#!/usr/bin/env bash
# One-time setup of a Debian 13 (trixie) dev VM, or a Raspberry Pi OS (trixie) Pi,
# for running VHS4all from a git checkout. Safe to re-run.
set -euo pipefail
cd "$(dirname "$0")/.."

PKGS=(
  git ffmpeg mpv cage v4l-utils
  python3 python3-venv python3-pytest
  python3-pyside6.qtcore python3-pyside6.qtgui python3-pyside6.qtqml python3-pyside6.qtquick
  qml6-module-qtquick qml6-module-qtquick-window qml6-module-qtqml-workerscript
  qt6-wayland
  fonts-dejavu-core fonts-noto-color-emoji
  openssh-server
)

sudo apt-get update
# Install what exists; report anything this Debian release doesn't have.
missing=()
avail=()
for p in "${PKGS[@]}"; do
  if apt-cache show "$p" >/dev/null 2>&1; then avail+=("$p"); else missing+=("$p"); fi
done
sudo apt-get install -y "${avail[@]}"

if ! python3 -c "import PySide6.QtQuick" 2>/dev/null; then
  echo ">> PySide6 not available from apt; using a venv with pip instead (.venv/)"
  python3 -m venv --system-site-packages .venv
  .venv/bin/pip install --upgrade pip PySide6-Essentials
  echo ">> Run the app with: .venv/bin/python -m vhs4all --windowed"
fi

mkdir -p ~/.config/vhs4all
[ -f ~/.config/vhs4all/config.toml ] || cp config/config.example.toml ~/.config/vhs4all/config.toml

if [ ${#missing[@]} -gt 0 ]; then
  echo ">> Not found in apt (tell Claude if the app doesn't start): ${missing[*]}"
fi
echo ">> Done. Next: tools/make_sample_media.sh   then   python3 -m vhs4all --windowed"
