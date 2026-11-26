#!/usr/bin/env python

import markdown
import argparse
import json
import os
import smtplib
import ssl
import sys
from email.message import EmailMessage
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


def load_out(out_dir: Path):
    review_md = out_dir / 'review_latest.md'
    latest_p = out_dir / 'latest.json'
    diags_p = out_dir / 'diagnostics_latest.json'
    for p in (review_md, latest_p, diags_p):
        if not p.exists():
            raise SystemExit(f'Нет {p} — сначала должны отработать '
                             f'предыдущие этапы (хук → bsl_analyze → ai_review).')
    return (review_md.read_text(encoding='utf-8'),
            json.loads(latest_p.read_text(encoding='utf-8')),
            json.loads(diags_p.read_text(encoding='utf-8')))


def build_message(latest: dict, diags: dict, review_md: str) -> EmailMessage:
    a = latest['author']
    short = latest['commit'][:10]
    totals = diags.get('totals', {})
    override = os.getenv('EMAIL_RECIPIENT_OVERRIDE', '').strip()
    real_recipient = a['email']
    recipient = override or real_recipient

    header_lines = [
        f'Коммит:  {latest["commit"]}',
        f'Автор:   {a["name"]} <{real_recipient}>',
        f'Тема:    {latest.get("message", "")}',
        f'Файлы:   {", ".join(latest.get("changed_bsl_files", []))}',
        f'BSL LS:  {totals.get("diagnostics", 0)} диагностик '
        f'(на новых строках: {totals.get("on_added_lines", 0)})',
    ]
    if override and override != real_recipient:
        header_lines.append(
            f'[ДЕМО] Настоящий автор — {real_recipient}; '
            f'письмо перенаправлено на {override}.'
        )

    plain_body = '\n'.join(header_lines) + '\n\n' + ('=' * 60) + '\n\n' + review_md

    header_html = '<pre style="font-family:Consolas,monospace;background:#f5f5f5;' \
                  'padding:12px;border-radius:6px;font-size:13px;">' \
                  + '\n'.join(header_lines).replace('<', '&lt;') + '</pre>'

    review_html = markdown.markdown(
        review_md,
        extensions=['fenced_code', 'tables', 'sane_lists'],
    )

    html_body = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"></head>
<body style="font-family:Arial,sans-serif;color:#222;max-width:760px;margin:0 auto;padding:20px;">
{header_html}
<hr style="border:none;border-top:1px solid #ddd;margin:20px 0;">
<div style="font-size:14px;line-height:1.55;">
{review_html}
</div>
<hr style="border:none;border-top:1px solid #ddd;margin:20px 0;">
<p style="font-size:12px;color:#888;">
Письмо сформировано автоматически: 1С:ГитКонвертер (эмуляция) → Git → BSL Language Server → YandexGPT 5 Lite.
</p>
</body></html>"""

    msg = EmailMessage()
    msg['Subject'] = f'[AI-ревью 1С] {short} — {latest.get("message", "")[:60]}'
    msg['From'] = os.environ['EMAIL_SENDER']
    msg['To'] = recipient
    msg.set_content(plain_body)
    msg.add_alternative(html_body, subtype='html')
    return msg


def send(msg: EmailMessage, dry_run: bool):
    if dry_run:
        print('--- DRY RUN ---')
        print(f'From: {msg["From"]}')
        print(f'To:   {msg["To"]}')
        print(f'Subj: {msg["Subject"]}')
        print('--- body (первые 800 символов) ---')
        print(msg.get_content()[:800])
        print('--- конец ---')
        print('Письмо НЕ отправлено (--dry-run).')
        return

    host = os.environ['SMTP_HOST']
    port = int(os.environ['SMTP_PORT'])
    user = os.environ['EMAIL_SENDER']
    password = os.environ['EMAIL_PASSWORD']

    context = ssl.create_default_context()
    print(f'→ Подключаюсь к {host}:{port} …')
    with smtplib.SMTP(host, 587, timeout=60) as srv:
        srv.ehlo()
        srv.starttls(context=context)
        srv.ehlo()
        srv.login(user, password)
        srv.send_message(msg)
    print(f'✓ Письмо отправлено на {msg["To"]}')


def main():
    ap = argparse.ArgumentParser(description='Этап 5: отправка ревью на почту')
    ap.add_argument('--project-root', default='.')
    ap.add_argument('--dry-run', action='store_true',
                    help='показать письмо, но не отправлять')
    args = ap.parse_args()

    required = ['EMAIL_SENDER', 'SMTP_HOST', 'SMTP_PORT']
    if not args.dry_run:
        required.append('EMAIL_PASSWORD')
    missing = [k for k in required if not os.getenv(k)]
    if missing:
        raise SystemExit(f'! Не заданы переменные в .env: {", ".join(missing)}')

    review_md, latest, diags = load_out(Path(args.project_root).resolve() / 'out')
    msg = build_message(latest, diags, review_md)
    send(msg, dry_run=args.dry_run)


if __name__ == '__main__':
    main()