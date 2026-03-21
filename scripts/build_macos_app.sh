#!/bin/zsh
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT_DIR"

python3 -m pip install pyinstaller

pyinstaller \
  --noconfirm \
  --clean \
  --windowed \
  --name "Fantasy Baseball Optimizer" \
  --paths src \
  --hidden-import html \
  --hidden-import html.parser \
  --hidden-import html.entities \
  --collect-all fantasy_optimizer \
  --collect-submodules fantasy_optimizer \
  --collect-data fantasy_optimizer \
  --add-data "src/fantasy_optimizer:fantasy_optimizer" \
  --collect-all streamlit \
  --collect-all playwright \
  --add-data "app.py:." \
  --add-data "yahoo_bootstrap_helper.py:." \
  --add-data "config:config" \
  --add-data "league_settings.tsv:." \
  desktop_app.py

echo "Built macOS app bundle at dist/Fantasy Baseball Optimizer.app"
