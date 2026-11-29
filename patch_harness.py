#!/usr/bin/env python3
"""Apply narrowly scoped changes to the previously reviewed final_harness.py."""
import argparse
import shutil
from pathlib import Path

PATCHES = [
    ('self.unavailable = exc.code in (401, 403, 404)', 'self.unavailable = exc.code in (401, 403, 404, 429)'),
    ('"strategy": strategies[min(already_run + round_no, len(strategies) - 1)],',
     '"strategy": (strategies[min(already_run + round_no, len(strategies) - 1)]\n'
     '                             + " Верни один компактный кандидат. Для больших тестов используй рецепт."),'),
    ('        for task in tasks:\n            statement, reference, programs = catalog[task]',
     '        for task in tasks:\n            if model.unavailable:\n                break\n            statement, reference, programs = catalog[task]'),
    ('                if model.unavailable:\n                    raise ValueError("API Qwen недоступен, прогон можно продолжить с --resume")',
     '                if model.unavailable:\n                    print("API Qwen недоступен. Сохраняем результаты; продолжение через --resume.", flush=True)\n                    break'),
]


def patch(text):
    for old, new in PATCHES:
        if new in text:
            continue
        if text.count(old) != 1:
            raise ValueError('Несовместимая версия: не найден уникальный фрагмент: ' + old.splitlines()[0])
        text = text.replace(old, new, 1)
    compile(text, 'final_harness.py', 'exec')
    return text


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('path', type=Path, nargs='?', default=Path('src/final_harness.py'))
    args = parser.parse_args()
    old = args.path.read_text(encoding='utf-8')
    new = patch(old)
    if new == old:
        print('Исправления уже установлены.')
        return
    backup = args.path.with_suffix('.py.bak')
    if not backup.exists():
        shutil.copy2(args.path, backup)
    temporary = args.path.with_suffix('.py.tmp')
    temporary.write_text(new, encoding='utf-8')
    temporary.replace(args.path)
    print('Обновлено:', args.path, '| Резервная копия:', backup)


if __name__ == '__main__':
    main()
