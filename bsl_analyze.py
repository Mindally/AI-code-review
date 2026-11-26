#!/usr/bin/env python

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse, unquote


HUNK_RE = re.compile(r'@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@')


def parse_diff(diff_text: str):
    files = {}
    current = None
    new_line = 0

    for line in diff_text.splitlines():
        if line.startswith('diff --git'):
            current = None
        elif line.startswith('+++ '):
            if line.startswith('+++ b/'):
                path = line[6:]
                current = files.setdefault(path, {'added': set(), 'hunk': set()})
            else:
                current = None
        elif line.startswith('@@'):
            m = HUNK_RE.match(line)
            if m and current is not None:
                new_line = int(m.group(1))
                count = int(m.group(2)) if m.group(2) else 1
                current['hunk'].update(range(new_line, new_line + count))
        elif current is not None:
            if line.startswith('+'):
                current['added'].add(new_line)
                new_line += 1
            elif line.startswith(' '):
                new_line += 1

    return files


def url_to_path(file_url: str) -> Path:
    p = unquote(urlparse(file_url).path)
    if re.match(r'^/[A-Za-z]:', p):
        p = p[1:]
    return Path(p)


def run_bsl(jar: Path, src_dir: Path, work_dir: Path) -> dict:
    work_dir.mkdir(parents=True, exist_ok=True)
    bsl_json = work_dir / 'bsl-json.json'
    if bsl_json.exists():
        bsl_json.unlink()

    cmd = ['java', '-jar', str(jar), '--analyze',
           '--srcDir', str(src_dir), '--reporter', 'json']
    print('$', ' '.join(str(c) for c in cmd))
    proc = subprocess.run(cmd, cwd=work_dir, capture_output=True, text=True)
    if proc.returncode != 0:
        print(proc.stdout)
        print(proc.stderr, file=sys.stderr)
        raise SystemExit(f'BSL LS завершился с кодом {proc.returncode}')

    return json.loads(bsl_json.read_text(encoding='utf-8'))


def filter_by_diff(report: dict, diff_info: dict, repo_root: Path) -> dict:
    result = {}
    repo_root = repo_root.resolve()

    for fi in report.get('fileinfos', []):
        local = url_to_path(fi['path'])
        try:
            rel = local.resolve().relative_to(repo_root).as_posix()
        except ValueError:
            continue

        info = diff_info.get(rel)
        if not info:
            continue

        allowed = info['hunk']
        added = info['added']
        diags = []

        for d in fi.get('diagnostics', []):
            start = d['range']['start']['line'] + 1
            end = d['range']['end']['line'] + 1
            span = range(start, end + 1)

            if not any(ln in allowed for ln in span):
                continue

            diags.append({
                'line': start,
                'line_end': end,
                'code': d['code'],
                'severity': d['severity'],
                'message': d['message'],
                'on_added_line': any(ln in added for ln in span),
                'href': (d.get('codeDescription') or {}).get('href'),
            })

        if diags:
            result[rel] = diags

    return result


def find_jar(tools_dir: Path) -> Path:
    for pat in ('bsl-language-server-*-exec.jar',
                'bsl-language-server-*.jar',
                '*.jar'):
        jars = sorted(tools_dir.glob(pat))
        if jars:
            return jars[-1]
    raise SystemExit(
        f'Не найден JAR в {tools_dir}. '
        'Скачайте bsl-language-server-*-exec.jar с GitHub и положи туда.'
    )


def main():
    ap = argparse.ArgumentParser(description='BSL LS по diff из out/latest.json')
    ap.add_argument('--project-root', default='.', help='Корень проекта (по умолчанию: .)')
    ap.add_argument('--jar', help='Путь к JAR (иначе ищется в tools/)')
    args = ap.parse_args()

    project = Path(args.project_root).resolve()
    out_dir = project / 'out'
    latest_path = out_dir / 'latest.json'
    if not latest_path.exists():
        raise SystemExit(f'Нет {latest_path}. Сначала должен отработать post-commit.')
    latest = json.loads(latest_path.read_text(encoding='utf-8'))

    diff_info = parse_diff(latest['diff'])
    if not diff_info:
        print('В diff нет изменений — нечего анализировать.')
        return

    jar = Path(args.jar) if args.jar else find_jar(project / 'tools')
    src_dir = project / 'repo_1c' / 'src'
    repo_root = project / 'repo_1c'

    tmp = out_dir / '_bsl_tmp'
    if tmp.exists():
        shutil.rmtree(tmp)
    try:
        report = run_bsl(jar, src_dir, tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    filtered = filter_by_diff(report, diff_info, repo_root)
    short = latest['commit'][:10]

    result = {
        'commit': latest['commit'],
        'author': latest['author'],
        'message': latest.get('message'),
        'changed_bsl_files': latest['changed_bsl_files'],
        'changed_lines': {k: sorted(v['added']) for k, v in diff_info.items()},
        'hunk_lines': {k: sorted(v['hunk']) for k, v in diff_info.items()},
        'diagnostics': filtered,
        'totals': {
            'files': len(filtered),
            'diagnostics': sum(len(v) for v in filtered.values()),
            'on_added_lines': sum(
                1 for v in filtered.values() for d in v if d['on_added_line']
            ),
        },
    }

    text = json.dumps(result, ensure_ascii=False, indent=2)
    out_file = out_dir / f'diagnostics_{short}.json'
    out_file.write_text(text, encoding='utf-8')
    (out_dir / 'diagnostics_latest.json').write_text(text, encoding='utf-8')

    print(f'\nСохранено: {out_file}')
    print(f"Файлов с диагностикой: {result['totals']['files']}")
    print(f"Всего диагностик: {result['totals']['diagnostics']} "
          f"(на добавленных строках: {result['totals']['on_added_lines']})")
    for rel, ds in filtered.items():
        print(f"  {rel}: {len(ds)}")
        for d in ds[:5]:
            mark = '+' if d['on_added_line'] else ' '
            print(f"    [{mark}] стр.{d['line']:>3}  {d['code']:<30} {d['message']}")
        if len(ds) > 5:
            print(f"    ... ещё {len(ds) - 5}")


if __name__ == '__main__':
    main()