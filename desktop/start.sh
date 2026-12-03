#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "\${BASH_SOURCE[0]}")/.." && pwd)"
DESKTOP="$ROOT/desktop"

if [[ -x "$ROOT/.venv/bin/python" ]]; then
  export SOL_PYTHON="$ROOT/.venv/bin/python"
else
  export SOL_PYTHON="\${PYTHON:-python3}"
fi

if [[ ! -d "$DESKTOP/electron/node_modules/electron" ]]; then
  echo "Dependências do aplicativo ainda não instaladas."
  echo "Entre em desktop/electron e execute: npm install"
  exit 1
fi

cd "$DESKTOP/electron"
npm start
