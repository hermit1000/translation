"""Extract reviewed EXE text and table names into standard fixed-address JSON.

Run from the workspace with the translation code folder on PYTHONPATH.
The output ranges cover original text bytes only, excluding terminating NULs.
"""
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[3]))
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
import hashlib
import json
from pathlib import Path
import re

from module.content import Content
from module.font_table import FontTable
from module.script import Script


WORKSPACE = Path('C:/work_han/workspace1')
CODE_ROOT = Path(__file__).resolve().parents[3]
TABLES = {'MACH.BIN': 42, 'PILOT.BIN': 48, 'WEAPON.BIN': 25}
# Reviewed display-string area in this GAME.EXE. Binary tables interleaved here
# are excluded by strict decoding, printable text and minimum-length checks.
EXE_TEXT_START, EXE_TEXT_END = 0x160B0, 0x17520


def load(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8', newline='\r\n') as stream:
        stream.write(json.dumps(value, ensure_ascii=False, indent=2) + '\n')


def standard_text(raw, font, words):
    result = []
    position = 0
    while position < len(raw):
        value = raw[position]
        size = 2 if 0x81 <= value <= 0x9f or 0xe0 <= value <= 0xef else 1
        block = raw[position:position + size]
        if len(block) != size:
            raise ValueError('Truncated text glyph')
        code = block.hex().upper()
        char = font.get_char(code) if size == 2 else font.get_char_ascii(code)
        reverse = (font.get_code(char) if size == 2 else font.get_code_ascii(char)) if char else None
        if char is None or reverse != code or char in '#{}|':
            token = 'ms0083_hash' if code == '23' else 'ms0083_raw_' + code
            if token in words and words[token].upper() != code:
                raise ValueError(f'Custom word collision: {token}')
            words[token] = code
            result.append('{' + token + '}')
        else:
            result.append(char if size == 2 else '|' + char)
        position += size
    return ''.join(result)


def encoded_text(text, font, words):
    content = Content.parse(text)
    if content.is_hex:
        return bytes.fromhex(content.hex_codes)
    output = bytearray()
    for index, part in enumerate(re.split(r'\{([^}]+)\}', content.text)):
        if index % 2:
            output.extend(bytes.fromhex(words[part]))
        elif part:
            codes = font.get_codes(part)
            if None in codes:
                raise ValueError('Unmapped glyph in JSON')
            output.extend(bytes.fromhex(''.join(codes)))
    return bytes(output)


def exe_spans(data):
    if len(data) != 101848 or data[:2] != b'MZ':
        raise ValueError('Unrecognized GAME.EXE version')
    result = []
    for match in re.finditer(rb'[^\x00-\x1f\x7f]+', data[EXE_TEXT_START:EXE_TEXT_END]):
        raw = match[0]
        offset = EXE_TEXT_START + match.start()
        if len(raw) < 4 or data[offset + len(raw)] != 0:
            continue
        try:
            plain = raw.decode('cp932')
        except UnicodeDecodeError:
            continue
        if not all(char.isprintable() or char == '\u3000' for char in plain):
            continue
        if not any('\u3040' <= char <= '\u30ff' or '\u4e00' <= char <= '\u9fff'
                   or '\uff66' <= char <= '\uff9f' for char in plain):
            continue
        result.append((offset, raw, 'exe-display-string'))
    if len(result) != 108:
        raise ValueError(f'Reviewed EXE extraction changed: {len(result)} strings')
    return result


def name_spans(data, stride):
    if len(data) % stride:
        raise ValueError('Invalid name table record size')
    result = []
    for offset in range(0, len(data), stride):
        record = data[offset:offset + stride]
        if b'\0' not in record:
            raise ValueError(f'Name has no terminator: {offset:X}')
        raw = record.split(b'\0', 1)[0]
        if raw in (b'', b'_'):
            continue  # Reserved empty/underscore record is not a translation.
        plain = raw.decode('cp932')
        if not all(char.isprintable() or char == '\u3000' for char in plain):
            raise ValueError('Non-text data in a name')
        result.append((offset, raw, 'table-name'))
    return result


def main():
    words_path = WORKSPACE / 'script-pc98/custom_word.json'
    words = load(words_path) if words_path.exists() else {}
    font = FontTable(CODE_ROOT / 'font_table/font_table-jpn.json',
                     custom_char_path=WORKSPACE / 'script-pc98/custom_char.json')
    pending, reports = [], []
    names = ['GAME.EXE'] + ['ETC/' + name for name in TABLES]
    for name in names:
        data = (WORKSPACE / 'jpn-pc98' / name).read_bytes()
        spans = exe_spans(data) if name == 'GAME.EXE' else name_spans(data, TABLES[Path(name).name])
        document, entries = {}, []
        for offset, raw, kind in spans:
            key = f'{offset:05X}={offset + len(raw) - 1:05X}'
            document[key] = standard_text(raw, font, words)
            if encoded_text(document[key], font, words) != raw or data[offset + len(raw)] != 0:
                raise ValueError(f'Original text round-trip differs: {name}:{key}')
            entries.append(dict(address=key, original_text=raw.decode('cp932'),
                                exact_bytes=len(raw), nul_offset=offset + len(raw), kind=kind))
        for folder in ('script_init-pc98', 'script-pc98'):
            base = WORKSPACE / folder / name
            jpn = base.with_name(base.name + '_jpn.json')
            kor = base.with_name(base.name + '_kor.json')
            if jpn.exists() != kor.exists():
                raise ValueError(f'Incomplete JSON pair: {base}')
            if jpn.exists() and load(jpn) != document:
                raise ValueError(f'Existing original differs: {jpn}')
            if kor.exists() and set(load(kor)) != set(document):
                raise ValueError(f'Existing translation addresses differ: {kor}')
            for path in (jpn, kor):
                if not path.exists():
                    pending.append((path, document))
        reports.append(dict(file=name, source_sha256=hashlib.sha256(data).hexdigest(),
                            entries=len(entries), ranges=entries,
                            byte_roundtrip=True, nul_excluded=True,
                            capacity_policy='original text byte range only; no padding inferred'))
    # Preflight every range before creating any document.
    for path, document in pending:
        for key, text in document.items():
            first, last = (int(value, 16) for value in key.split('='))
            if len(encoded_text(text, font, words)) != last - first + 1:
                raise ValueError(f'JSON byte length differs: {path}:{key}')
    for folder in ('script_init-pc98', 'script-pc98'):
        path = WORKSPACE / folder / 'custom_word.json'
        current = load(path) if path.exists() else {}
        for key, value in current.items():
            if key in words and words[key] != value:
                raise ValueError(f'Custom word collision: {key}')
        merged = dict(current, **words)
        if current != merged:
            pending.append((path, merged))
    for path, document in pending:
        save(path, document)
    for name in names:
        source = (WORKSPACE / 'jpn-pc98' / name).read_bytes()
        script_path = WORKSPACE / 'script-pc98' / name
        script_path = script_path.with_name(script_path.name + '_jpn.json')
        if Script(str(script_path)).validate_with_binary(font, binary_data=source, custom_words=words):
            raise ValueError(f'Common Script validation failed: {name}')
    report_path = WORKSPACE / 'reverse/ms0083/fixed_json_extraction.json'
    save(report_path, dict(files=reports, custom_words=words, generated_documents=len(pending)))
    print({row['file']: row['entries'] for row in reports})
    print(f'Created {len(pending)} JSON files; common Script source validation passed')


if __name__ == '__main__':
    main()
