"""Review exact punctuation-only patches and validate each TP before saving."""
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[3]))
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from datetime import datetime
import shutil
import sys

from translate_batch import ROOT, CODE, load, save, control_tokens
from gspecific.ms0083.dialogue import rebuild
from gspecific.ms0083.write_scripts import text_encoder

CATALOG = ROOT / 'reverse/ms0083/punctuation_candidates.json'


def initialize():
    if CATALOG.exists():
        raise ValueError('Punctuation review already initialized')
    backup = ROOT / 'reverse/ms0083/punctuation_backup' / datetime.now().strftime('%Y%m%d_%H%M%S')
    seen, records = {}, []
    for path in sorted((ROOT / 'script-pc98/TALK').glob('*_lang.json')):
        target = backup / path.name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
        for entry in load(path)['entries']:
            if '、' not in entry['original'] or entry['translation'] in ('', '@keep'):
                continue
            pair = (entry['original'], entry['translation'])
            if pair not in seen:
                seen[pair] = len(records)
                records.append(dict(index=len(records) + 1, original=entry['original'],
                                    before=entry['translation'], references=[]))
            records[seen[pair]]['references'].append(dict(file=path.name, id=entry['id']))
    save(CATALOG, dict(backup=str(backup), records=records))
    print('review pairs:', len(records), 'backup:', backup)


def apply(patch_path):
    records = {str(item['index']): item for item in load(CATALOG)['records']}
    updates = {}
    for key, anchors in load(patch_path).items():
        record = records[key]
        after = record['before']
        for anchor in anchors:
            if anchor not in after:
                raise ValueError(f'Anchor not found: {key}: {anchor}')
            after = after.replace(anchor, anchor + '%,', 1)
        if after.replace('%,', '') != record['before'].replace('%,', ''):
            raise ValueError('Patch changes more than punctuation')
        if control_tokens(after) != control_tokens(record['before']):
            raise ValueError('Patch changes engine controls')
        for ref in record['references']:
            updates.setdefault(ref['file'], {})[ref['id']] = (record, after)
    encode = text_encoder('kor-jin', CODE / 'font_table/font_table-kor-jin.json', ROOT)
    reports = []
    for filename, replacements in sorted(updates.items()):
        path = ROOT / 'script-pc98/TALK' / filename
        document = load(path)
        changed = 0
        for entry in document['entries']:
            if entry['id'] not in replacements:
                continue
            record, after = replacements[entry['id']]
            if entry['original'] != record['original']:
                raise ValueError('Original changed since review')
            if entry['translation'] == after:
                continue
            if entry['translation'] != record['before']:
                raise ValueError(f'Translation changed during review: {filename}:{entry["id"]}')
            entry['translation'] = after
            changed += 1
        info = load(path.with_name(filename.replace('_lang.json', '_info.json')))
        source_name = filename.removesuffix('_lang.json')
        raw = (ROOT / 'jpn-pc98/TALK' / source_name).read_bytes()
        _, validation = rebuild('TALK/' + source_name, raw, info, document, encode)
        if changed:
            save(path, document)
        reports.append(dict(file=filename, changed_entries=changed, **validation))
    report = ROOT / 'reverse/ms0083/punctuation_review.json'
    existing = load(report) if report.exists() else []
    save(report, existing + reports)
    print('saved', sum(row['changed_entries'] for row in reports), 'entries in', len(reports), 'files')


if __name__ == '__main__':
    if sys.argv[1] == 'initialize':
        initialize()
    elif sys.argv[1] == 'show':
        first, last = int(sys.argv[2]), int(sys.argv[3])
        for item in load(CATALOG)['records']:
            if first <= item['index'] <= last:
                print(item['index'], '|', item['original'], '|', item['before'])
    elif sys.argv[1] == 'apply':
        apply(sys.argv[2])
