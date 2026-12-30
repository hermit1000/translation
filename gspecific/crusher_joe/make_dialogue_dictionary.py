"""Collect exact original/translation pairs from Crusher Joe DAG language files."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

if __package__:
    from .paths import DEFAULT_WORKSPACE
else:
    from paths import DEFAULT_WORKSPACE


def language_paths(workspace: Path) -> list[Path]:
    paths = sorted((workspace/'script-pc98').glob('*.DAG_lang.json'))
    if not paths:
        raise ValueError('No *.DAG_lang.json files found')
    return paths


def load_language(path: Path) -> dict:
    document = json.loads(path.read_text(encoding='utf-8-sig'))
    if document.get('format') != 'crusher-joe-dag-lang-v2':
        raise ValueError(f'Unsupported language format: {path}')
    for section in ('paragraphs', 'entries'):
        if not isinstance(document.get(section), list):
            raise ValueError(f'Missing {section}: {path}')
        for item in document[section]:
            if not all(isinstance(item.get(key), str) for key in ('id','original','translation')):
                raise ValueError(f'Invalid language item: {path}')
    return document


def iter_items(document):
    for section in ('paragraphs', 'entries'):
        for item in document[section]:
            yield section, item


def write_json(path: Path, document):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')


def build_dictionary(paths: list[Path]) -> tuple[dict, int, int]:
    dictionary = {}
    entries = translated = 0
    for path in paths:
        for section, item in iter_items(load_language(path)):
            original, value = item['original'], item['translation']
            entries += 1
            translated += bool(value.strip()) and value != '@keep'
            entry = dictionary.setdefault(original, dict(count=0, reference=0, translated=[], references=[]))
            entry['reference'] += 1
            entry['references'].append(f"{path.name}:{section}:{item['id']}")
            if value not in entry['translated']:
                entry['translated'].append(value)
                entry['count'] = len(entry['translated'])
    return dictionary, entries, translated


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument('--output-dir', type=Path)
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    try:
        paths = language_paths(workspace)
        dictionary, entries, translated = build_dictionary(paths)
    except (ValueError, OSError) as error:
        parser.error(str(error))
    conflicts = {key: {'translated': value['translated']}
                 for key, value in dictionary.items() if value['count'] > 1}
    output = args.output_dir.resolve() if args.output_dir else workspace
    write_json(output/'dictionary.json', dictionary)
    write_json(output/'annoying.json', conflicts)
    print(f'lang files: {len(paths)}; entries and paragraphs: {entries}; translated: {translated}')
    print(f'dictionary keys: {len(dictionary)}; conflicting keys: {len(conflicts)}')
    print(f"wrote {output/'dictionary.json'} and {output/'annoying.json'}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
