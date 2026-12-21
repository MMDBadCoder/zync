#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
base="${XDG_DATA_HOME:-$HOME/.local/share}/zync/venv"
bin="$HOME/.local/bin"
mkdir -p "$bin"
if [[ -e "$bin/zync" && "$(readlink "$bin/zync" || true)" != "$base/bin/zync" ]]; then
  echo "Another program already uses $bin/zync. Install with pipx in a separate location." >&2
  exit 1
fi
python3 -m venv "$base"
"$base/bin/python" -m pip install --upgrade .
ln -sfn "$base/bin/zync" "$bin/zync"
echo "Start with $bin/zync"
