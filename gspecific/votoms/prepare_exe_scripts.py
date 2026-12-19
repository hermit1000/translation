"""Extract Votoms EXE data strings into common fixed-address JSON pairs."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import struct

from module.font_table import FontTable
from gspecific.votoms.prepare_scripts import DEFAULT_WORKSPACE, write_json


CODE_ROOT = Path(__file__).resolve().parents[2]
HIRAGANA_TABLE = 'あいうえおかきくけこさしすせそたちつてとなにぬねのはひふへほまみむめもやゆよらりるれろわん'.encode('cp932')
ASCII_LABELS = {'None', 'Stop', 'Nmov', 'Hmov', 'N-Go', 'H-Go', 'DAYS',
                'NEAR', 'MID', 'FAR', 'CN', 'CM', 'PP', 'CF', 'SD', 'PG',
                'PA', 'CP', 'CA', 'PN', 'PM', 'NONE'}
PRINTF = re.compile(r'%(?:[-+ #0]*\d*(?:\.\d+)?[hlL]?[diuoxXfFeEgGcsnp]|%)')


def data_start(data):
    if data[:2] != b'MZ' or len(data) < 28:
        raise ValueError('Expected an MZ executable')
    header = struct.unpack_from('<H', data, 8)[0] * 16
    ip, cs = struct.unpack_from('<HH', data, 20)
    entry = header + cs * 16 + ip
    startup = data[entry:entry + 32]
    # Both Votoms executables start with mov dx,initial_DS, then mov ds,dx.
    if len(startup) < 5 or startup[0] != 0xBA or b'\x8e\xda' not in startup[3:]:
        raise ValueError('Unrecognized Votoms startup')
    start = header + struct.unpack_from('<H', startup, 1)[0] * 16
    if not header <= start < len(data):
        raise ValueError('Initial DS is outside the executable')
    return start


def fixed_text(raw, font):
    result = []
    i = 0
    while i < len(raw):
        value = raw[i]
        if 0x81 <= value <= 0x9F or 0xE0 <= value <= 0xEF:
            code = raw[i:i + 2].hex().upper()
            char = font.get_char(code)
            if len(code) != 4 or char is None or font.get_code(char) != code:
                raise ValueError(f'Unmapped double-byte code: {code}')
            result.append(char)
            i += 2
        elif 0x20 <= value <= 0x7E or 0xA1 <= value <= 0xDF or value in (10, 13):
            code = f'{value:02X}'
            char = font.get_char_ascii(code)
            if char is None or font.get_code_ascii(char) != code:
                raise ValueError(f'Unmapped single-byte code: {code}')
            result.append('|' + char)
            i += 1
        else:
            raise ValueError(f'Non-text byte: {value:02X}')
    text = ''.join(result)
    if any(c in text for c in '#{}'):
        raise ValueError('Common JSON metacharacter collision')
    codes = font.get_codes(text)
    if None in codes or bytes.fromhex(''.join(codes)) != raw:
        raise ValueError('Common font mapping is not reversible')
    return text


def is_translatable(text):
    if any(0x3040 <= ord(c) <= 0x30FF or 0x4E00 <= ord(c) <= 0x9FFF
           or 0xFF21 <= ord(c) <= 0xFF5A for c in text):
        return True
    if text in ASCII_LABELS:
        return True
    # Reviewed English UI labels and diagnostics, excluding filenames/commands.
    return bool(re.search(r'[A-Za-z]{2,}', text) and (' ' in text or text.endswith(':'))
                and not text.startswith('Borland C++'))


def extract_strings(data, font, *, dos_dollar=False):
    start = data_start(data)
    strings, records, rejected = {}, [], []
    table_start = data.find(b'MENU\x00SAVE\x00LOAD\x00', start)
    table_end = data.find(b'DP\x00', table_start) + 3 if table_start >= 0 else -1
    if table_start >= 0 and table_end <= table_start:
        raise ValueError('Unrecognized script command table ending')
    separator = (rb'[^\x00-\x09\x0b\x0c\x0e-\x1f\x7f$]+' if dos_dollar
                 else rb'[^\x00-\x09\x0b\x0c\x0e-\x1f\x7f]+')
    for match in re.finditer(separator, data[start:]):
        offset = start + match.start()
        raw = match[0]
        if table_start <= offset < table_end:
            continue
        if raw.startswith(HIRAGANA_TABLE):
            rejected.append(dict(start=offset, reason='halfwidth kana to fullwidth hiragana conversion table'))
            continue
        try:
            plain = raw.decode('cp932')
        except UnicodeDecodeError:
            continue
        if not is_translatable(plain):
            continue
        if dos_dollar and plain.isascii() and not plain.startswith('INSTALL.EXE version '):
            continue  # PROMPT and CD are generated batch commands, not display text.
        try:
            text = fixed_text(raw, font)
        except ValueError as error:
            rejected.append(dict(start=offset, text=plain, reason=str(error)))
            continue
        end = offset + len(raw)
        if end == len(data):
            rejected.append(dict(start=offset, text=plain, reason='unterminated field'))
            continue
        key = f'{offset:05X}={end - 1:05X}'
        strings[key] = text
        records.append(dict(address=key, text=plain, max_bytes=len(raw), original_hex=raw.hex(),
                            following_byte=f'{data[end]:02X}', printf_tokens=PRINTF.findall(plain)))
    return start, strings, records, rejected


def merge_existing(current, extracted, *, original=False):
    ranges = [tuple(int(v, 16) for v in key.split('=')) for key in current]
    merged = dict(current)
    for key, text in extracted.items():
        if key in current:
            if original and current[key] != text:
                raise ValueError(f'Existing source text differs: {key}')
            continue
        start, end = (int(v, 16) for v in key.split('='))
        if any(a <= end and start <= b for a, b in ranges):
            raise ValueError(f'Existing curated range overlaps extracted string: {key}')
        merged[key] = text
        ranges.append((start, end))
    return dict(sorted(merged.items()))


def migrate_pair(original, translated, extracted, data, font):
    """Join old line spans without discarding translations or source controls."""
    if set(original) != set(translated):
        raise ValueError('Original/translation address sets differ')
    old = sorted((int(k.split('=')[0], 16), int(k.split('=')[1], 16) + 1, k)
                 for k in original)
    result_jpn, result_kor, consumed = {}, {}, set()
    for key, text in extracted.items():
        start, last = (int(v, 16) for v in key.split('='))
        end = last + 1
        position, pieces = start, []
        for a, b, old_key in old:
            if a >= end or b <= start:
                continue
            if not start <= a < b <= end:
                raise ValueError(f'Cannot migrate partial overlap: {old_key} -> {key}')
            if a < position or original[old_key] != fixed_text(data[a:b], font):
                raise ValueError(f'Existing original differs or overlaps: {old_key}')
            pieces.append(fixed_text(data[position:a], font))
            pieces.append(translated[old_key])
            position = b
            consumed.add(old_key)
        pieces.append(fixed_text(data[position:end], font))
        result_jpn[key] = text
        result_kor[key] = ''.join(pieces)
        if font.check_length_from_sentence(result_kor[key]) != end - start:
            raise ValueError(f'Translated length differs: {key}')
    for _, _, key in old:
        if key not in consumed:
            result_jpn[key] = original[key]
            result_kor[key] = translated[key]
    return dict(sorted(result_jpn.items())), dict(sorted(result_kor.items()))


def prepare(workspace, check_only=False):
    custom = workspace / 'script-pc98/custom_char.json'
    font = FontTable(CODE_ROOT / 'font_table/font_table-jpn.json',
                     custom_char_path=custom if custom.exists() else None)
    for code in ['0A', '0D']:
        if font.get_char_ascii(code) is None:
            raise ValueError(f'Add a {code} single-byte mapping to {custom} before extracting line breaks')
    pending, reports = [], []
    for name in ['MAIN.EXE', 'INSTALL.EXE']:
        source = workspace / 'jpn-pc98' / name
        data = source.read_bytes()
        start, strings, records, rejected = extract_strings(data, font, dos_dollar=name == 'INSTALL.EXE')
        if not strings:
            raise ValueError(f'No strings found: {name}')
        reports.append(dict(file=name, size=len(data), sha256=hashlib.sha256(data).hexdigest(),
                            data_start=f'{start:05X}', count=len(strings), roundtrip=True,
                            entries=records, rejected=rejected))
        print(f'{name}: {len(strings)} strings, initial DS at {start:05X}')
        original_path = workspace / 'script-pc98' / f'{name}_jpn.json'
        translated_path = workspace / 'script-pc98' / f'{name}_kor.json'
        if original_path.exists() != translated_path.exists():
            raise ValueError(f'Incomplete EXE JSON pair: {name}')
        if original_path.exists():
            original = json.loads(original_path.read_text(encoding='utf-8'))
            translated = json.loads(translated_path.read_text(encoding='utf-8'))
            documents = migrate_pair(original, translated, strings, data, font)
        else:
            documents = strings, strings
        for suffix, document in zip(['jpn', 'kor'], documents):
            path = workspace / 'script-pc98' / f'{name}_{suffix}.json'
            current = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
            if not path.exists() or current != document:
                pending.append((path, document))
    if not check_only:
        for path, document in pending:
            path.parent.mkdir(parents=True, exist_ok=True)
            write_json(path, document)
        path = workspace / 'reverse/votoms/exe_script_audit.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        write_json(path, dict(files=reports, policy='fixed addresses; include CR/LF; preserve NUL and DOS dollar terminators'))
    print(f'{"Would create/update" if check_only else "Created/updated"} {len(pending)} JSON files')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument('--check-only', action='store_true')
    args = parser.parse_args()
    prepare(args.workspace.resolve(), args.check_only)


if __name__ == '__main__':
    main()
