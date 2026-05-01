#!/usr/bin/env bash
set -euo pipefail

HERE="$(cd "$(dirname "$0")/.." && pwd)"
LA="$HOME/Library/LaunchAgents"
mkdir -p "$LA"

for label in com.evgenij.lecture-digest com.evgenij.lecture-bot; do
    src="$HERE/launchd/${label}.plist"
    dst="$LA/${label}.plist"
    cp "$src" "$dst"
    launchctl unload "$dst" 2>/dev/null || true
    launchctl load "$dst"
    echo "loaded: $label"
done

echo
echo "Готово. Проверь статус: bash $HERE/scripts/status.sh"
