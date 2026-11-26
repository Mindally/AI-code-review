#!/usr/bin/env python

import argparse
import json
import sys
import os
from pathlib import Path

import requests


DEFAULT_MODEL = "yandex/YandexGPT-5-Lite-8B-instruct-GGUF"
DEFAULT_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434/api/generate")


SYSTEM_PREAMBLE = """Ты — опытный эксперт по платформе 1С:Предприятие 8 и языку 1С.
Тебе дают изменения в коде (git diff) и список автоматических диагностик
BSL Language Server, относящихся к этим изменениям.

Твоя задача:
1. Объяснить, в чём именно проблема у каждой диагностики и чем она опасна.
2. Дать конкретное исправление (фрагмент кода до/после или чёткое указание).
3. Если BSL LS что-то пропустил, но в diff видна явная проблема (запрос в цикле,
   отсутствие проверки на NULL, отсутствие транзакции) — добавь своё замечание.

Строгие правила:
- Опирайся ТОЛЬКО на строки, которые реально есть в diff и диагностиках.
- Не придумывай номера строк, которых нет в diff.
- Не пересказывай весь код вокруг — только то, что изменено.
- Если проблем нет — так и скажи: «Существенных замечаний нет».
- Отвечай по-русски, структурированно, без воды.
"""


def build_prompt(latest: dict, diags: dict) -> str:
    parts = [SYSTEM_PREAMBLE, "", "=" * 60, "КОНТЕКСТ КОММИТА", "=" * 60]
    parts.append(f"Автор: {latest['author']['name']} <{latest['author']['email']}>")
    parts.append(f"Сообщение: {latest.get('message', '')}")
    parts.append(f"Файлы: {', '.join(latest.get('changed_bsl_files', []))}")

    parts += ["", "=" * 60, "DIFF (только изменения)", "=" * 60,
              "```diff", latest['diff'].rstrip(), "```"]

    diag_by_file = diags.get('diagnostics', {})
    if diag_by_file:
        parts += ["", "=" * 60, "ДИАГНОСТИКИ BSL LANGUAGE SERVER", "=" * 60,
                  "Формат: [строка] КОД — сообщение (on_added_line — на новой строке)"]
        for rel, items in diag_by_file.items():
            parts.append(f"\nФайл: {rel}")
            for d in items:
                mark = "NEW" if d['on_added_line'] else "CTX"
                parts.append(
                    f"  [{mark}] стр.{d['line']}: {d['code']} — {d['message']}"
                )
    else:
        parts += ["", "Автоматических диагностик по изменённым строкам нет."]

    parts += ["", "=" * 60, "ЗАДАЧА", "=" * 60,
              "Дай ревью по пунктам: сначала диагностики BSL LS (если есть), "
              "затем собственные замечания по diff. Для каждого пункта — "
              "почему это проблема и как исправить."]
    return "\n".join(parts)


def call_ollama(prompt: str, model: str, url: str, timeout: int) -> str:
    print(f"→ Отправляю в Ollama: model={model}, prompt={len(prompt)} символов")
    try:
        r = requests.post(
            url,
            json={
                'model': model,
                'prompt': prompt,
                'stream': False,
                'options': {'temperature': 0.2, 'num_predict': 1500},
            },
            timeout=timeout,
        )
    except requests.exceptions.ConnectionError:
        raise SystemExit(
            '! Не удаётся подключиться к Ollama.\n'
            '  Проверь: ollama serve запущен и модель скачана '
            f'(ollama pull {model}).'
        )

    if r.status_code != 200:
        raise SystemExit(f'! Ollama вернул {r.status_code}: {r.text[:500]}')

    data = r.json()
    if 'response' not in data:
        raise SystemExit(f"! В ответе нет 'response': {data}")
    return data['response'].strip()


def to_markdown(latest: dict, diags: dict, review_text: str) -> str:
    a = latest['author']
    totals = diags.get('totals', {})
    lines = [
        f"# ИИ-ревью коммита `{latest['commit'][:10]}`",
        "",
        f"- **Автор:** {a['name']} <{a['email']}>",
        f"- **Сообщение:** {latest.get('message', '')}",
        f"- **Файлы:** {', '.join(latest.get('changed_bsl_files', []))}",
        f"- **Диагностик BSL LS:** {totals.get('diagnostics', 0)} "
        f"(на новых строках: {totals.get('on_added_lines', 0)})",
        "",
        "## Ревью",
        "",
        review_text,
    ]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description='Этап 4: LLM-ревью через Ollama')
    ap.add_argument('--project-root', default='.')
    ap.add_argument('--model', default=DEFAULT_MODEL)
    ap.add_argument('--url', default=DEFAULT_URL)
    ap.add_argument('--timeout', type=int, default=600)
    args = ap.parse_args()

    out = Path(args.project_root).resolve() / 'out'
    latest_p = out / 'latest.json'
    diags_p = out / 'diagnostics_latest.json'

    if not latest_p.exists():
        raise SystemExit(f'Нет {latest_p} — сначала должен отработать post-commit.')
    if not diags_p.exists():
        raise SystemExit(f'Нет {diags_p} — сначала запусти bsl_analyze.py.')

    latest = json.loads(latest_p.read_text(encoding='utf-8'))
    diags = json.loads(diags_p.read_text(encoding='utf-8'))

    prompt = build_prompt(latest, diags)
    review = call_ollama(prompt, args.model, args.url, args.timeout)

    short = latest['commit'][:10]
    payload = {
        'commit': latest['commit'],
        'author': latest['author'],
        'message': latest.get('message'),
        'model': args.model,
        'prompt_chars': len(prompt),
        'review': review,
        'bsl_diagnostics_totals': diags.get('totals', {}),
    }
    (out / f'review_{short}.json').write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8'
    )

    md = to_markdown(latest, diags, review)
    (out / f'review_{short}.md').write_text(md, encoding='utf-8')
    (out / 'review_latest.md').write_text(md, encoding='utf-8')

    print(f"\n✓ Сохранено: out/review_{short}.md")
    print('─' * 60)
    print(review[:1500] + ('...' if len(review) > 1500 else ''))


if __name__ == '__main__':
    main()