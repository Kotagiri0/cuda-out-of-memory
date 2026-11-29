#!/usr/bin/env python3
"""Stream public CodeContests training problems into SQLite and JSONL."""
import argparse
import hashlib
import json
import sqlite3
from pathlib import Path

DATASET = 'deepmind/code_contests'
LANGUAGES = {2: 'cpp', 3: 'python3', 'CPP': 'cpp', 'PYTHON3': 'python3'}


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def unpack(data, fields):
    if isinstance(data, dict):
        return (dict(zip(fields, values)) for values in zip(*(data.get(f, []) for f in fields)))
    return iter(data or [])


def solutions(data, limit):
    result, seen = [], set()
    for item in unpack(data, ['language', 'solution']):
        lang = LANGUAGES.get(item.get('language'))
        code = item.get('solution')
        if not lang or not isinstance(code, str) or not code.strip() or len(code.encode()) > 100_000:
            continue
        key = (lang, digest(code))
        if key in seen:
            continue
        seen.add(key)
        result.append({'language': lang, 'code': code})
        if len(result) >= limit:
            break
    return result


def collect_tests(row, limit):
    result, seen = [], set()
    for source in ('public_tests', 'private_tests', 'generated_tests'):
        for item in unpack(row.get(source), ['input', 'output']):
            stdin, stdout = item.get('input'), item.get('output')
            if not isinstance(stdin, str) or not isinstance(stdout, str):
                continue
            if max(len(stdin.encode()), len(stdout.encode())) > 65536:
                continue
            key = digest(json.dumps([stdin, stdout]))
            if key in seen:
                continue
            seen.add(key)
            result.append({'input': stdin, 'output': stdout, 'source': source})
            if len(result) >= limit:
                return result
    return result


def normalize(row, args):
    statement = (row.get('description') or '').strip()
    if not statement:
        return None
    correct = solutions(row.get('solutions'), args.correct)
    incorrect = solutions(row.get('incorrect_solutions'), args.incorrect)
    correct_keys = {(s['language'], s['code']) for s in correct}
    incorrect = [s for s in incorrect if (s['language'], s['code']) not in correct_keys]
    tests = collect_tests(row, args.tests)
    if not correct or not incorrect or not tests:
        return None
    return {
        'id': digest(' '.join(statement.split())),
        'dataset': DATASET, 'source_split': 'train', 'revision': args.revision,
        'source_url': 'https://huggingface.co/datasets/deepmind/code_contests',
        'name': row.get('name'), 'statement': statement, 'source': row.get('source'),
        'difficulty': row.get('difficulty'), 'rating': row.get('cf_rating'),
        'tags': row.get('cf_tags', []), 'contest_id': row.get('cf_contest_id'),
        'problem_index': row.get('cf_index'), 'time_limit': row.get('time_limit'),
        'memory_limit': row.get('memory_limit_bytes'), 'input_file': row.get('input_file'),
        'output_file': row.get('output_file'), 'correct_solutions': correct,
        'incorrect_solutions': incorrect, 'tests': tests,
    }


def export_jsonl(db, out):
    destination = out / 'code_contests.jsonl'
    temporary = destination.with_suffix('.tmp')
    with temporary.open('w', encoding='utf-8') as file:
        for (payload,) in db.execute('SELECT payload FROM problems ORDER BY id'):
            file.write(payload + '\n')
    temporary.replace(destination)
    print('JSONL:', destination, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=Path('data/training'))
    parser.add_argument('--limit', type=int, default=20000)
    parser.add_argument('--correct', type=int, default=20)
    parser.add_argument('--incorrect', type=int, default=100)
    parser.add_argument('--tests', type=int, default=100)
    parser.add_argument('--revision', default='main')
    args = parser.parse_args()
    if min(args.limit, args.correct, args.incorrect, args.tests) < 1:
        parser.error('Все числовые лимиты должны быть положительными')
    from datasets import load_dataset
    args.output.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(args.output / 'dataset.sqlite3')
    db.execute('PRAGMA journal_mode=WAL')
    db.execute('CREATE TABLE IF NOT EXISTS problems (id TEXT PRIMARY KEY, payload TEXT NOT NULL)')
    db.commit()
    total = db.execute('SELECT COUNT(*) FROM problems').fetchone()[0]
    print('Уже сохранено:', total, flush=True)
    try:
        if total < args.limit:
            dataset = load_dataset(DATASET, split='train', streaming=True, revision=args.revision)
            for row in dataset:
                item = normalize(row, args)
                if item is None:
                    continue
                payload = json.dumps(item, ensure_ascii=False)
                with db:
                    cursor = db.execute('INSERT OR IGNORE INTO problems VALUES (?, ?)', (item['id'], payload))
                if cursor.rowcount == 0:
                    continue
                total += 1
                print(f"[{total}] {item['name']} | correct={len(item['correct_solutions'])} | incorrect={len(item['incorrect_solutions'])} | tests={len(item['tests'])}", flush=True)
                if total >= args.limit:
                    break
    except KeyboardInterrupt:
        print('\nЗагрузка остановлена. Данные сохранены.')
    finally:
        try:
            export_jsonl(db, args.output)
            print('Всего задач:', db.execute('SELECT COUNT(*) FROM problems').fetchone()[0])
        finally:
            db.close()


if __name__ == '__main__':
    main()
