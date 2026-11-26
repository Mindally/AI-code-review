import argparse
import shutil
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

VERSIONS = [
    {
        "src": "Module_v1.bsl",
        "dst": "src/Module.bsl",
        "author_name": "Иванов Иван",
        "author_email": "ivanov@example.com",
        "message": "Первая версия модуля из хранилища",
        "days_ago": 3,
    },
    {
        "src": "Module_v2.bsl",
        "dst": "src/Module.bsl",
        "author_name": "Петрова Мария",
        "author_email": "petrova@example.com",
        "message": "Добавлена проверка на пустую номенклатуру",
        "days_ago": 2,
    },
    {
        "src": "Module_v3.bsl",
        "dst": "src/Module.bsl",
        "author_name": "Сидоров Алексей",
        "author_email": "sidorov@example.com",
        "message": "Запрос вынесен из цикла, добавлен массив ссылок",
        "days_ago": 1,
    },
]


def run(cmd, cwd=None, check=True):
    print(f"  $ {' '.join(cmd)}")
    result = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if check and result.returncode != 0:
        print(f"  ! Ошибка: {result.stderr.strip()}")
        sys.exit(1)
    return result


def ensure_repo(repo_path: Path):
    """Инициализирует Git-репозиторий, если его ещё нет, и ставит хуки."""
    if (repo_path / ".git").exists():
        print(f"[i] Репозиторий уже существует: {repo_path}")
        _install_hooks(repo_path)
        return

    print(f"[+] Инициализирую Git-репозиторий: {repo_path}")
    repo_path.mkdir(parents=True, exist_ok=True)

    run(["git", "init", "-b", "main"], cwd=repo_path)
    run(["git", "config", "user.name", "GitConverter Emulator"], cwd=repo_path)
    run(["git", "config", "user.email", "emulator@example.com"], cwd=repo_path)

    run(["git", "config", "--local", "--unset", "core.hooksPath"],
        cwd=repo_path, check=False)

    _install_hooks(repo_path)


def _install_hooks(repo_path: Path):
    hooks_src = (Path(__file__).resolve().parent / 'hooks')
    hooks_dst = repo_path.resolve() / '.git' / 'hooks'

    if not hooks_src.is_dir():
        return

    hooks_dst.mkdir(parents=True, exist_ok=True)

    installed = []
    for hook in hooks_src.iterdir():
        if not hook.is_file():
            continue
        dst = hooks_dst / hook.name
        try:
            shutil.copy2(hook, dst)
            dst.chmod(0o755)
            installed.append(hook.name)
        except Exception as e:
            print(f"  ! Не удалось установить {hook.name}: {e}")
    if installed:
        print(f"[i] Установлены хуки: {installed}")


def commit_version(repo_path: Path, examples_path: Path, version: dict, index: int):
    src = examples_path / version["src"]
    if not src.exists():
        print(f"  ! Не найден исходный файл: {src}")
        sys.exit(1)

    dst = repo_path / version["dst"]
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    print(f"[{index}] Версия «{version['src']}» → {version['dst']}")

    run(["git", "add", version["dst"]], cwd=repo_path)
    
    commit_date = (datetime.now() - timedelta(days=version["days_ago"])).isoformat()

    env = {
        "GIT_AUTHOR_NAME": version["author_name"],
        "GIT_AUTHOR_EMAIL": version["author_email"],
        "GIT_COMMITTER_NAME": version["author_name"],
        "GIT_COMMITTER_EMAIL": version["author_email"],
        "GIT_AUTHOR_DATE": commit_date,
        "GIT_COMMITTER_DATE": commit_date,
    }

    import os
    full_env = {**os.environ, **env}
    print(f"  $ git commit -m \"{version['message']}\" (автор: {version['author_email']})")
    result = subprocess.run(
        ["git", "commit", "-m", version["message"]],
        cwd=repo_path,
        capture_output=True,
        text=True,
        env=full_env,
    )
    if result.returncode != 0:
        print(f"  ! Ошибка коммита: {result.stderr.strip()}")
        sys.exit(1)


def push(repo_path: Path, remote: str, branch: str):

    print(f"[→] Отправка в репозиторий: {remote} {branch}")
    run(["git", "push", "-u", remote, branch], cwd=repo_path, check=False)


def main():
    parser = argparse.ArgumentParser(description="Эмулятор 1С:ГитКонвертера")
    parser.add_argument("--repo", default="repo_1c", help="Путь к Git-репозиторию (по умолчанию: repo_1c)")
    parser.add_argument("--examples", default="examples", help="Путь к папке с версиями (по умолчанию: examples)")
    parser.add_argument("--push", nargs=2, metavar=("REMOTE", "BRANCH"),
                        help="Опционально: push в удалённый репозиторий, напр. --push origin main")
    args = parser.parse_args()

    repo_path = Path(args.repo).resolve()
    examples_path = Path(args.examples).resolve()

    if not examples_path.exists():
        print(f"! Папка с версиями не найдена: {examples_path}")
        sys.exit(1)

    print("=" * 60)
    print("Эмуляция 1С:ГитКонвертера")
    print(f"  Источник версий: {examples_path}")
    print(f"  Репозиторий:     {repo_path}")
    print("=" * 60)

    ensure_repo(repo_path)

    for i, version in enumerate(VERSIONS, start=1):
        commit_version(repo_path, examples_path, version, i)

    print("\nИстория коммитов создана:")
    run(["git", "log", "--oneline", "--decorate"], cwd=repo_path)

    if args.push:
        push(repo_path, args.push[0], args.push[1])

if __name__ == "__main__":
    main()