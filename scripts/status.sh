#!/usr/bin/env bash
set -uo pipefail

echo "=== launchd ==="
launchctl list | grep -E "com\.evgenij\.lecture" || echo "(не запущено)"

echo
echo "=== state.json ==="
if [[ -f "$HOME/.bot_state/state.json" ]]; then
    python3 -c "import json; s=json.load(open('$HOME/.bot_state/state.json')); print(f\"version: {s.get('version')}, files: {len(s.get('files',{}))}, last_run: {s.get('last_run_at')}\")"
else
    echo "(state.json пока нет)"
fi

echo
echo "=== шпаргалки ==="
ls -1 "$HOME/Desktop/шпаргалки/"*.md 2>/dev/null | wc -l | awk '{print $1, "файлов"}'

echo
echo "=== последний лог ==="
LAST_LOG=$(ls -t "$HOME/Desktop/шпаргалки/.logs/"run-*.log 2>/dev/null | head -1 || true)
if [[ -n "${LAST_LOG:-}" ]]; then
    echo "$LAST_LOG (последние 10 строк):"
    tail -10 "$LAST_LOG"
else
    echo "(логов нет)"
fi
