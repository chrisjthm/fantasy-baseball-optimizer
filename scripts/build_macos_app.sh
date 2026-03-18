#!/bin/zsh
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT_DIR"

python3 -m pip install pyinstaller

pyinstaller \
  --noconfirm \
  --windowed \
  --name "Fantasy Baseball Optimizer" \
  --paths src \
  --collect-submodules fantasy_optimizer \
  --collect-data fantasy_optimizer \
  --collect-all streamlit \
  --collect-all playwright \
  --add-data "app.py:." \
  --add-data "config:config" \
  --add-data "league_settings.tsv:." \
  desktop_app.py

echo "Built macOS app bundle at dist/Fantasy Baseball Optimizer.app"
