"""Extract fixed-address EXE messages, preserving inline output instructions."""
import argparse
import hashlib
import json
from pathlib import Path
import re

from module.content import Content
from module.font_table import FontTable
from gspecific.gatchaman.prepare_scripts import DEFAULT_WORKSPACE, json_bytes
from gspecific.votoms.prepare_exe_scripts import data_start, fixed_text, is_translatable, PRINTF


CODE_ROOT = Path(__file__).resolve().parents[2]
TEXT_RUN = re.compile(rb'(?:[\x81-\x9f\xe0-\xef][\x40-\x7e\x80-\xfc]|[\x20-\x7e\xa1-\xdf\x0a\x0d])+')
ANSI_TAIL = re.compile(rb'^\[[0-9;]*[A-Za-z]')
INLINE_OUTPUT = re.compile(rb'\xb4\x02((?:\xb2.\xcd\x21)+)', re.DOTALL)


def encode_fixed(value, font):
    content = Content.parse(value)
    if content.is_hex:
        return bytes.fromhex(''.join(content.hex_codes))
    codes = font.get_codes(content.text)
    if None in codes:
        raise ValueError('Fixed text contains an unmapped character')
    return bytes.fromhex(''.join(codes))


def extract_data(name, raw, font):
    start = data_start(raw)
    strings, records, excluded = {}, [], []
    for match in TEXT_RUN.finditer(raw, start):
        offset, text_raw = match.start(), match.group()
        # Leave terminal escape sequences outside every editing span.
        ansi = ANSI_TAIL.match(text_raw) if offset and raw[offset - 1] == 0x1b else None
        if ansi:
            offset += ansi.end()
            text_raw = text_raw[ansi.end():]
        # MAIN has six coordinate pairs immediately before this message.
        # The valid Shift-JIS run alone cannot distinguish their printable bytes.
        if name == 'MAIN.EXE' and offset == 0xa86e:
            if text_raw[:12] != bytes.fromhex('2b0a350a3f0a2b2835283f28'):
                raise ValueError('MAIN coordinate table differs from the reviewed source')
            offset += 12
            text_raw = text_raw[12:]
        try:
            plain = text_raw.decode('cp932')
        except UnicodeDecodeError:
            continue
        if not is_translatable(plain):
            continue
        if name == 'INSTALL.EXE' and (offset < 0x4300 and len(plain) == 1 or
                                     plain.isascii() and not plain.endswith('\r\n')):
            excluded.append(dict(start=offset, text=plain,
                                 reason='drive-letter lookup table or generated shell command'))
            continue
        end = offset + len(text_raw)
        if end == len(raw) or raw[end] not in (0, 0x1b, 0x24):
            raise ValueError(f'Unreviewed text boundary: {name}/{offset:05X}')
        text = fixed_text(text_raw, font)
        key = f'{offset:05X}={end - 1:05X}'
        if encode_fixed(text, font) != text_raw:
            raise ValueError('Fixed-address font round trip differs from source')
        strings[key] = text
        records.append(dict(address=key, kind='data_string', text=plain,
                            original_hex=text_raw.hex(), max_bytes=len(text_raw),
                            following_byte=f'{raw[end]:02X}', printf_tokens=PRINTF.findall(plain)))
    return strings, dict(data_start=f'{start:05X}', entries=records, excluded=excluded)


def extract_inline(raw):
    """Archive text-bearing DOS AH=02 output blocks without rewriting any code."""
    strings, records = {}, []
    code_end = data_start(raw)
    for match in INLINE_OUTPUT.finditer(raw, 0, code_end):
        start, end = match.span(1)
        block = match.group(1)
        text = block[1::4].decode('cp932')
        if not is_translatable(text):
            continue
        key = f'{start:05X}={end - 1:05X}'
        strings[key] = '0x:' + block.hex().upper() + '#' + text
        records.append(dict(address=key, kind='inline_dos_output', text=text,
                            original_hex=block.hex(), max_bytes=len(block),
                            character_bytes=len(block) // 4,
                            byte_offsets=list(range(start + 1, end, 4)),
                            note='Raw archive: every character byte is inside MOV DL,imm8 / INT 21h. '
                                 'Do not replace this span with contiguous text or edit opcodes.'))
    return strings, dict(data_start=f'{code_end:05X}', entries=records, excluded=[])


def prepare(workspace, check_only=False):
    custom_path = workspace / 'script-pc98/custom_char.json'
    custom = json.loads(custom_path.read_text(encoding='utf-8-sig')) if custom_path.exists() else {}
    font = FontTable(CODE_ROOT / 'font_table/font_table-jpn.json')
    font.set_custom_char(custom)
    for code, symbol in [('0A', '␂'), ('0D', '␍')]:
        if font.get_char_ascii(code) is None:
            if symbol in font.char2code_ascii:
                raise ValueError(f'Control symbol is already assigned: {symbol}')
            custom[code] = symbol
            font.set_custom_char({code: symbol})
    pending, reports = [], []
    for name in ('MAIN.EXE', 'INSTALL.EXE', 'GACCHA.EXE'):
        raw = (workspace / 'jpn-pc98' / name).read_bytes()
        strings, report = extract_inline(raw) if name == 'GACCHA.EXE' else extract_data(name, raw, font)
        if not strings:
            raise ValueError(f'No EXE messages found: {name}')
        original_path = workspace / 'script-pc98' / (name + '_jpn.json')
        translated_path = workspace / 'script-pc98' / (name + '_kor.json')
        if original_path.exists() != translated_path.exists():
            raise ValueError(f'Incomplete EXE JSON pair: {name}')
        translated = dict(strings)
        if original_path.exists():
            original = json.loads(original_path.read_text(encoding='utf-8-sig'))
            translated = json.loads(translated_path.read_text(encoding='utf-8-sig'))
            if original != strings or translated.keys() != strings.keys():
                raise ValueError(f'Existing EXE source/address set differs: {name}')
        rebuilt = bytearray(raw)
        for key, value in strings.items():
            first, last = (int(part, 16) for part in key.split('='))
            encoded = encode_fixed(value, font)
            if encoded != raw[first:last + 1]:
                raise ValueError(f'Original-byte mismatch: {name}/{key}')
            rebuilt[first:last + 1] = encoded
        if rebuilt != raw:
            raise ValueError(f'Unchanged reconstruction differs: {name}')
        report.update(file=name, source_sha256=hashlib.sha256(raw).hexdigest(),
                      size=len(raw), count=len(strings), unchanged_byte_match=True)
        reports.append(report)
        for folder in ('script_init-pc98', 'script-pc98'):
            for suffix, document in [('jpn', strings), ('kor', translated if folder == 'script-pc98' else strings)]:
                path = workspace / folder / f'{name}_{suffix}.json'
                if folder == 'script_init-pc98' and path.exists():
                    if json.loads(path.read_text(encoding='utf-8-sig')) != strings:
                        raise ValueError(f'Initial EXE document differs: {path}')
                elif not path.exists() or json.loads(path.read_text(encoding='utf-8-sig')) != document:
                    pending.append((path, json_bytes(document)))
        print(f'{name}: {len(strings)} fixed-address entries')
    if not custom_path.exists() or json.loads(custom_path.read_text(encoding='utf-8-sig')) != custom:
        pending.append((custom_path, json_bytes(custom)))
    audit = dict(format='gaccha-exe-audit-v1', files=reports,
                 total_entries=sum(r['count'] for r in reports),
                 policy='Inclusive fixed byte ranges. Preserve NUL/$/ANSI controls, printf tokens, '
                        'and inline instruction bytes. Korean translations must fit each original byte span.')
    if not check_only:
        pending.append((workspace / 'reverse/gaccha/exe_script_audit.json', json_bytes(audit)))
        for path, data in pending:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    print(f'{"Would create/update" if check_only else "Created/updated"} {len(pending)} documents')
    return audit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument('--check-only', action='store_true')
    args = parser.parse_args()
    prepare(args.workspace.resolve(), args.check_only)


if __name__ == '__main__':
    main()
