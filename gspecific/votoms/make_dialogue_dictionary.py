"""Collect exact original/translation pairs from Votoms DAT/TX lang JSON."""
import argparse
import json
from pathlib import Path
import sys

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from gspecific.votoms.dialogue import FORMAT
from gspecific.votoms.prepare_scripts import DEFAULT_WORKSPACE, write_json


def load_language(path):
    document = json.loads(path.read_text(encoding='utf-8'))
    if document.get('format') != FORMAT or not isinstance(document.get('entries'), list):
        raise ValueError(f'Invalid Votoms language document: {path}')
    for entry in document['entries']:
        if any(not isinstance(entry.get(key), str) for key in ('id', 'original', 'translation')):
            raise ValueError(f'Invalid language entry: {path}')
    return document


def build_dictionary(paths):
    dictionary = {}
    entries = translated = 0
    for path in paths:
        for item in load_language(path)['entries']:
            original, value = item['original'], item['translation']
            entries += 1
            translated += bool(value.strip()) and value != '@keep'
            entry = dictionary.setdefault(original, dict(count=0, reference=0, translated=[], references=[]))
            entry['reference'] += 1
            entry['references'].append(f"{path.name}:{item['id']}")
            if value not in entry['translated']:
                entry['translated'].append(value)
                entry['count'] = len(entry['translated'])
    return dictionary, entries, translated


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument('--output-dir', type=Path)
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    paths = sorted((workspace / 'script-pc98').glob('*_lang.json'))
    if not paths:
        parser.error('No *_lang.json files found; run prepare_scripts first')
    output = args.output_dir.resolve() if args.output_dir else workspace
    dictionary, entries, translated = build_dictionary(paths)
    conflicts = {key: {'translated': entry['translated']} for key, entry in dictionary.items() if entry['count'] > 1}
    output.mkdir(parents=True, exist_ok=True)
    write_json(output / 'dictionary.json', dictionary)
    write_json(output / 'annoying.json', conflicts)
    print(f'lang files: {len(paths)}; entries: {entries}; translated: {translated}')
    print(f'dictionary keys: {len(dictionary)}; conflicting keys: {len(conflicts)}')
    print(f"wrote {output / 'dictionary.json'} and {output / 'annoying.json'}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
