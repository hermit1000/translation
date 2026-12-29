"""Extract Japanese text from inspected RK.EXE string regions."""

import argparse
import json
import re
from pathlib import Path

from gspecific.genmu.extract_assets import write_json


# File offsets inspected as CP932 string tables; exclude executable code.
TEXT_RANGES = ((0x1A5E9, 0x1BE92), (0x1C6A8, 0x1C806))


def extract_exe_text(workspace):
    data = (workspace / 'jpn-pc98' / 'RK.EXE').read_bytes()
    entries = []
    for start, end in TEXT_RANGES:
        for match in re.finditer(rb'[^\x00]+\x00', data[start:end]):
            raw = match.group()[:-1]
            try:
                original = raw.decode('cp932')
            except UnicodeDecodeError:
                continue
            if not any('\u3000' <= c <= '\u9fff' or '\uff01' <= c <= '\uff60' for c in original):
                continue
            if not all(c.isprintable() or c in '\r\n\t\x07\x1b\u3000' for c in original):
                continue
            if original.encode('cp932') != raw:
                raise ValueError('Non-reversible EXE text')
            offset = start + match.start()
            entries.append({'id': f'{offset:06X}', 'offset': offset,
                            'size': len(raw) + 1, 'original': original,
                            'translation': ''})
    document = {'format': 'raika-exe-lang-v1', 'source': 'RK.EXE',
                'encoding': 'cp932', 'entries': entries}
    output = workspace / 'script-pc98' / 'RK.EXE_lang.json'
    if output.exists():
        existing = json.loads(output.read_text(encoding='utf-8'))
        if ({key: value for key, value in existing.items() if key != 'entries'}
                != {key: value for key, value in document.items() if key != 'entries'}):
            raise ValueError(f'Existing source differs: {output}')
        previous = {entry['id']: entry for entry in existing['entries']}
        if len(previous) != len(existing['entries']) or previous.keys() - {entry['id'] for entry in entries}:
            raise ValueError(f'Existing source entries disappeared: {output}')
        for entry in entries:
            old = previous.get(entry['id'])
            if old is None:
                continue
            if {key: value for key, value in old.items() if key != 'translation'} != {
                    key: value for key, value in entry.items() if key != 'translation'}:
                raise ValueError(f"Existing source differs: {output}:{entry['id']}")
            entry['translation'] = old['translation']
    write_json(output, document)
    saved = json.loads(output.read_text(encoding='utf-8'))
    for entry in saved['entries']:
        raw = entry['original'].encode('cp932') + b'\x00'
        if data[entry['offset']:entry['offset'] + entry['size']] != raw:
            raise ValueError(f"Source verification failed: {entry['id']}")
    print(f'Verified {len(entries)} RK.EXE strings: {output}')
    return len(entries)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, required=True)
    extract_exe_text(parser.parse_args().workspace)


if __name__ == '__main__':
    main()
