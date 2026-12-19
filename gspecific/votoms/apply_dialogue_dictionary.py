"""Apply unique Votoms dictionary candidates after DAT/TX rebuild validation."""
import argparse
import json
from pathlib import Path
import sys

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from gspecific.votoms.make_dialogue_dictionary import load_language
from gspecific.votoms.lang_encoding import rebuild
from gspecific.votoms.prepare_exe_scripts import CODE_ROOT
from gspecific.votoms.prepare_scripts import DEFAULT_WORKSPACE, write_json
from module.font_table import FontTable


def load_candidates(path):
    document = json.loads(path.read_text(encoding='utf-8'))
    candidates = {}
    for original, entry in document.items():
        if not isinstance(entry, dict) or not isinstance(entry.get('translated'), list):
            continue
        values = list(dict.fromkeys(value for value in entry['translated'] if isinstance(value, str) and value.strip()))
        if len(values) == 1:
            candidates[original] = values[0]
    return candidates


def plan_updates(paths, candidates):
    updates = []
    total = 0
    for path in paths:
        document = load_language(path)
        changed = []
        for entry in document['entries']:
            candidate = candidates.get(entry['original'])
            if candidate is None or candidate == entry['translation']:
                continue
            entry['translation'] = candidate
            changed.append(entry['id'])
        if changed:
            updates.append((path, document, changed))
            total += len(changed)
    return updates, total


def validate_updates(workspace, updates, font):
    for path, document, _ in updates:
        name = path.name.removesuffix('_lang.json')
        if Path(name).name != name or document.get('source_info') != name + '_info.json':
            raise ValueError(f'Invalid source_info: {path.name}')
        info = json.loads(path.with_name(document['source_info']).read_text(encoding='utf-8'))
        if info.get('source') != name:
            raise ValueError(f'Info source differs: {path.name}')
        raw = (workspace / 'jpn-pc98' / name).read_bytes()
        try:
            rebuild(raw, info, document, font)
        except ValueError as error:
            raise ValueError(f'{path.name}: {error}') from error


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument('--dictionary', type=Path, help='default: workspace/annoying.json')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--dry-run', action='store_true', help='preview without writing')
    mode.add_argument('--apply', action='store_true', help='write changes (also the default)')
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    paths = sorted((workspace / 'script-pc98').glob('*_lang.json'))
    if not paths:
        parser.error('No *_lang.json files found')
    dictionary = args.dictionary.resolve() if args.dictionary else workspace / 'annoying.json'
    candidates = load_candidates(dictionary)
    updates, total = plan_updates(paths, candidates)
    font = FontTable(CODE_ROOT / 'font_table/font_table-kor-jin.json',
                     custom_char_path=workspace / 'script-pc98/custom_char.json')
    validate_updates(workspace, updates, font)
    if not args.dry_run:
        for path, document, _ in updates:
            write_json(path, document)
    action = 'would update' if args.dry_run else 'updated'
    print(f'{action} {total} entries in {len(updates)} files; usable dictionary keys: {len(candidates)}')
    for path, _, identifiers in updates:
        print(f"{path.name}: {', '.join(identifiers)}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
