"""Collect editable page dialogue and uncovered lang entries into a dictionary."""
import argparse
import json
from pathlib import Path
import sys

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from gspecific.gatchaman.lang_encoding import LANG_FORMATS
from gspecific.gatchaman.prepare_scripts import DEFAULT_WORKSPACE, json_bytes


def load_language(path):
    document = json.loads(path.read_text(encoding='utf-8-sig'))
    if (not isinstance(document, dict) or document.get('format') not in LANG_FORMATS
            or not isinstance(document.get('entries'), list)):
        raise ValueError(f'Invalid Gatchaman lang document: {path}')
    if document.get('source') != path.name.removesuffix('_lang.json'):
        raise ValueError(f'Unexpected source name: {path}')
    identifiers = set()
    for entry in document['entries']:
        if not isinstance(entry, dict) or any(not isinstance(entry.get(key), str)
                                              for key in ('id', 'original', 'translation')):
            raise ValueError(f'Invalid lang entry: {path}')
        if entry['id'] in identifiers:
            raise ValueError(f'Duplicate entry ID: {path}:{entry["id"]}')
        identifiers.add(entry['id'])
    return document


def build_dictionary(paths):
    dictionary = {}
    entries = translated = 0
    for path in paths:
        for editable_path, _, items in editable_documents(path):
            for item, original in items:
                value = item['translation']
                entries += 1
                translated += bool(value.strip()) and value != '@keep'
                entry = dictionary.setdefault(original, dict(count=0, reference=0, translated=[], references=[]))
                entry['reference'] += 1
                entry['references'].append(f'{editable_path.name}:{item["id"]}')
                if value not in entry['translated']:
                    entry['translated'].append(value)
                    entry['count'] = len(entry['translated'])
    return dictionary, entries, translated


def editable_documents(path):
    """Return real editable documents; page-owned rows are never edited twice."""
    if path.name.endswith('_pages.json'):
        from gspecific.gatchaman.page_storage import editable_items, FORMAT
        pages = json.loads(path.read_text(encoding='utf-8-sig'))
        if pages.get('format') != FORMAT:
            raise ValueError(f'Expected compact page document: {path}')
        raw = (path.parent.parent/'jpn-pc98'/pages['source']).read_bytes()
        return [(path, pages, editable_items(raw, pages))]
    lang = load_language(path)
    pages_path = path.with_name(lang['source'] + '_pages.json')
    if not pages_path.exists():
        return [(path, lang, [(e, e['original']) for e in lang['entries']])]
    from gspecific.gatchaman.dialogue_pages import blocks_document
    raw = (path.parent.parent/'jpn-pc98'/lang['source']).read_bytes()
    pages = json.loads(pages_path.read_text(encoding='utf-8-sig'))
    expected = blocks_document(lang['source'], raw, lang['entries'])
    for key in ('format','source','source_sha256'):
        if pages.get(key) != expected[key]:
            raise ValueError(f'Invalid dialogue page metadata: {pages_path}')
    if not isinstance(pages.get('blocks'), list) or len(pages['blocks']) != len(expected['blocks']):
        raise ValueError(f'Dialogue page block count differs: {pages_path}')
    by_id = {e['id']: e for e in lang['entries']}
    covered = set()
    page_items = []
    for block, original_block in zip(pages['blocks'], expected['blocks']):
        if (not isinstance(block, dict) or not isinstance(block.get('translation'),str)
                or any(block.get(k) != original_block[k] for k in ('id','entry_ids','source_translations'))):
            raise ValueError(f'Dialogue pages stale or IDs modified: {pages_path}')
        covered.update(block['entry_ids'])
        # Japanese source rows have no word separator; concatenate exactly.
        original = ''.join(by_id[i]['original'] for i in block['entry_ids'])
        page_items.append((block, original))
    uncovered = [(e,e['original']) for e in lang['entries'] if e['id'] not in covered]
    return [(pages_path,pages,page_items),(path,lang,uncovered)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument('--output-dir', type=Path)
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    from gspecific.gatchaman.page_storage import scenario_paths
    paths = scenario_paths(workspace)
    if not paths:
        parser.error('No *_lang.json files found; run prepare_scripts first')
    dictionary, entries, translated = build_dictionary(paths)
    conflicts = {key: {'translated': entry['translated']} for key, entry in dictionary.items() if entry['count'] > 1}
    output = args.output_dir.resolve() if args.output_dir else workspace
    output.mkdir(parents=True, exist_ok=True)
    (output / 'dictionary.json').write_bytes(json_bytes(dictionary))
    (output / 'annoying.json').write_bytes(json_bytes(conflicts))
    print(f'lang files: {len(paths)}; entries: {entries}; translated: {translated}')
    print(f'dictionary keys: {len(dictionary)}; conflicting keys: {len(conflicts)}')
    print(f'wrote {output / "dictionary.json"} and {output / "annoying.json"}')


if __name__ == '__main__':
    main()
