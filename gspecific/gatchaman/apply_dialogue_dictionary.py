"""Apply unique dictionary candidates after Gatchaman lang encoder validation."""
import argparse
import json
from pathlib import Path
import sys

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from gspecific.gatchaman.lang_encoding import rebuild
from gspecific.gatchaman.make_dialogue_dictionary import editable_documents
from gspecific.gatchaman.prepare_scripts import DEFAULT_WORKSPACE, json_bytes
from gspecific.gatchaman.write_scripts import DEFAULT_FONT, load_font, read_resource


def load_candidates(path):
    document = json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(document, dict):
        raise ValueError('Dictionary must be an object keyed by original text')
    candidates = {}
    for original, entry in document.items():
        if not isinstance(entry, dict) or not isinstance(entry.get('translated'), list):
            continue
        values = list(dict.fromkeys(value for value in entry['translated']
                                    if isinstance(value, str) and value.strip()))
        if len(values) == 1:
            candidates[original] = values[0]
    return candidates


def plan_updates(paths, candidates):
    updates, total = [], 0
    for path in paths:
        for editable_path, document, items in editable_documents(path):
            changed = []
            for entry, original in items:
                value = candidates.get(original)
                if value is None or value == entry['translation']:
                    continue
                entry['translation'] = value
                changed.append(entry['id'])
            if changed:
                updates.append((editable_path, document, changed))
                total += len(changed)
    return updates, total


def apply_dictionary(workspace, dictionary_path=None, *, dry_run=False, font_path=DEFAULT_FONT,
                     encoding='font-table'):
    from gspecific.gatchaman.page_storage import scenario_paths
    paths = scenario_paths(workspace)
    if not paths:
        raise ValueError('No *_lang.json files found')
    dictionary_path = dictionary_path if dictionary_path is not None else workspace/'annoying.json'
    candidates = load_candidates(dictionary_path)
    updates, total = plan_updates(paths, candidates)
    font = load_font(workspace, font_path, encoding)
    # Validate the combined page/lang proposal before saving any file.
    proposed = {path: document for path, document, _ in updates}
    affected = {document['source'] for _, document, _ in updates}
    for name in sorted(affected):
        lang_path = workspace/'script-pc98'/(name+'_lang.json')
        pages_path = workspace/'script-pc98'/(name+'_pages.json')
        resource_path = lang_path if lang_path.exists() else pages_path
        name, raw, info, original_lang = read_resource(workspace, resource_path)
        lang = proposed.get(lang_path, original_lang)
        pages = proposed.get(pages_path)
        if pages is None and pages_path.exists():
            pages = json.loads(pages_path.read_text(encoding='utf-8-sig'))
        try:
            rebuild(name, raw, info, lang, font, dialogue_pages=pages)
        except (ValueError, UnicodeError) as error:
            raise ValueError(f'{name}: {error}') from error
    if not dry_run:
        for path, document, _ in updates:
            path.write_bytes(json_bytes(document))
    print(f'{"Would update" if dry_run else "Updated"} {total} entries in {len(updates)} files; '
          f'usable dictionary keys: {len(candidates)}')
    for path, _, identifiers in updates:
        print(f'{path.name}: {", ".join(identifiers)}')
    return dict(files=len(updates), entries=total, usable_keys=len(candidates), dry_run=dry_run)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument('--dictionary', type=Path, help='default: workspace/annoying.json only')
    parser.add_argument('--font-table', type=Path, default=DEFAULT_FONT)
    parser.add_argument('--encoding', choices=('font-table', 'cp932'), default='font-table')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--dry-run', action='store_true')
    mode.add_argument('--apply', action='store_true', help='write JSON changes (also the default)')
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    dictionary = args.dictionary.resolve() if args.dictionary else None
    apply_dictionary(workspace, dictionary, dry_run=args.dry_run,
                     font_path=args.font_table.resolve(), encoding=args.encoding)


if __name__ == '__main__':
    main()
