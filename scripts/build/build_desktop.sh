#!/usr/bin/env bash
# Construit l'installateur Windows (NSIS) et la version portable d'Archipel41.
#   ./scripts/build/build_desktop.sh
# Résultats : desktop/build/dist/Archipel41-Setup-<version>-x64.exe et Archipel41-Portable-<version>-x64.exe
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
# Python Windows en cache : reconstruit si absent OU si les dépendances ont changé (empreinte de requirements-desktop.txt).
# (Audit 1.6 : sans ce contrôle, un installateur pouvait embarquer d'anciennes versions des dépendances.)
REQ_SHA="$(sha256sum "$ROOT/web/backend/requirements-desktop.txt" | cut -d' ' -f1)"
if [ ! -d "$ROOT/desktop/build/python-win" ] || [ "$(cat "$ROOT/desktop/build/python-win/.requirements.sha256" 2>/dev/null)" != "$REQ_SHA" ]; then
  "$ROOT/scripts/build/prepare_python_win.sh"
fi
[ -d "$ROOT/desktop/build/tesseract-win" ] || "$ROOT/scripts/build/prepare_tesseract_win.sh"
"$ROOT/scripts/build/stage_backend.sh"
cd "$ROOT/desktop/electron"
npm ci --no-audit --no-fund >/dev/null
node "$ROOT/scripts/build/patch_electron_builder.cjs"
if [ "$(uname -s)" = "Linux" ]; then export A41_NO_WINE=1; fi
npx electron-builder --win --x64 --publish never
cd "$ROOT/desktop/build/dist" && sha256sum *.exe > SHA256SUMS.txt && cat SHA256SUMS.txt
