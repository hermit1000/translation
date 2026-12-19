"""Extract Votoms DAT dialogue and TX descriptions without overwriting translations."""
import argparse
import json
from pathlib import Path

from gspecific.votoms.dialogue import create_documents


DEFAULT_WORKSPACE = Path(__file__).resolve().parents[3] / 'workspace2'


def write_json(path, value):
    with path.open('w', encoding='utf-8', newline='\r\n') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write('\n')


def prepare(workspace):
    source_root = workspace / 'jpn-pc98'
    if not source_root.is_dir():
        raise ValueError(f'Missing source directory: {source_root}')
    destination = workspace / 'script-pc98'
    pending, report = [], []
    for source in sorted(source_root.iterdir()):
        if source.suffix not in {'.DAT', '.TX'}:
            continue
        raw = source.read_bytes()
        if source.suffix == '.DAT' and not raw.startswith(b'[000]'):
            report.append(dict(file=source.name, skipped='binary DAT; not dialogue script'))
            continue
        info, lang = create_documents(source.name, raw)
        for suffix, document in [('info', info), ('lang', lang)]:
            path = destination / f'{source.name}_{suffix}.json'
            if path.exists():
                existing = json.loads(path.read_text(encoding='utf-8'))
                if suffix == 'lang':
                    if not isinstance(existing.get('entries'), list):
                        raise ValueError(f'Invalid existing language document: {path}')
                    existing = dict(existing, entries=[dict(e, translation='') for e in existing['entries']])
                if existing != document:
                    raise ValueError(f'Existing document differs: {path}')
            else:
                pending.append((path, document))
        report.append(dict(file=source.name, size=len(raw), entries=len(lang['entries']),
                           kinds={kind: sum(e['kind'] == kind for e in lang['entries'])
                                  for kind in sorted({e['kind'] for e in lang['entries']})},
                           roundtrip=True))
    if not any('entries' in row for row in report):
        raise ValueError('No Votoms scripts found')
    destination.mkdir(parents=True, exist_ok=True)
    for path, document in pending:
        write_json(path, document)
    report_path = workspace / 'reverse/votoms/script_audit.json'
    report_path.parent.mkdir(parents=True, exist_ok=True)
    write_json(report_path, report)
    selected = [row for row in report if 'entries' in row]
    print(f'Checked {len(selected)} files, {sum(row["entries"] for row in selected)} entries; created {len(pending)} JSON files')
    print(f'Edit: {destination}/*_lang.json')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, default=DEFAULT_WORKSPACE)
    args = parser.parse_args()
    prepare(args.workspace.resolve())


if __name__ == '__main__':
    main()
