#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="${1:-$SCRIPT_DIR/repo_1c}"
HOOKS_SRC="$SCRIPT_DIR/hooks"
HOOKS_DST="$REPO/.git/hooks"

if [ ! -d "$REPO/.git" ]; then
    echo "! Git-репозиторий не найден: $REPO"
    echo "  Сначала выполните: python gitconverter_emulator.py"
    exit 1
fi

if [ ! -d "$HOOKS_SRC" ]; then
    echo "! Папка с хуками не найдена: $HOOKS_SRC"
    exit 1
fi

echo "Устанавка хуков из $HOOKS_SRC → $HOOKS_DST"
for hook in "$HOOKS_SRC"/*; do
    [ -e "$hook" ] || continue
    name="$(basename "$hook")"
    cp "$hook" "$HOOKS_DST/$name"
    chmod +x "$HOOKS_DST/$name"
    echo "  [+] $name"
done
echo "Готово."