#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

echo "=== 1/4 Эмуляция 1С:ГитКонвертера ==="
rm -rf repo_1c out
python gitconverter_emulator.py

echo
echo "=== 2/4 BSL Language Server ==="
python bsl_analyze.py

echo
echo "=== 3/4 Ревью через YandexGPT (Ollama) ==="
python ai_review.py

echo
echo "=== 4/4 Отправка письма ==="
python email_send.py

echo
echo "=== Готово. Результаты: ==="
ls -1 out/