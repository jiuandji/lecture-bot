#!/usr/bin/env bash
set -euo pipefail

LA="$HOME/Library/LaunchAgents"

for label in com.evgenij.lecture-digest com.evgenij.lecture-bot; do
    plist="$LA/${label}.plist"
    if [[ -f "$plist" ]]; then
        launchctl unload "$plist" 2>/dev/null || true
        rm -f "$plist"
        echo "unloaded: $label"
    fi
done

echo "Готово. Бот не будет запускаться автоматически."
