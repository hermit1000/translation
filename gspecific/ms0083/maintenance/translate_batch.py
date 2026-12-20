"""Save one reviewed translation file after checking its byte/control limits."""
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[3]))
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from collections import Counter
from datetime import datetime
import json
from pathlib import Path
import re

from module.content import Content
from module.font_table import FontTable
from gspecific.ms0083.dialogue import rebuild
from gspecific.ms0083.write_scripts import text_encoder

ROOT = Path('C:/work_han/workspace1')
CODE = Path(__file__).resolve().parents[3]
PRINTF = re.compile(r'%(?:[-+ #0]*\d*(?:\.\d+)?[hlL]?[diuoxXfFeEgGcsnp]|%)')


def control_tokens(text):
    """Ignore escaped display commas while preserving real pause commands."""
    result = []
    index = 0
    while index < len(text):
        char = text[index]
        if char == '%' and index + 1 < len(text):
            if text[index + 1] != ',':
                result.append(text[index:index + 2])
            index += 2
            continue
        if char in '#$' and index + 1 < len(text) and text[index + 1].isascii() and text[index + 1].isalnum():
            result.append(text[index:index + 2])
            index += 2
            continue
        if char in '@_<>,[]{}':
            result.append(char)
        index += 1
    return Counter(result)


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def save(path, document):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8', newline='\r\n') as stream:
        stream.write(json.dumps(document, ensure_ascii=False, indent=2) + '\n')


def log(name, count, **details):
    path = ROOT / 'reverse/ms0083/translation_progress.json'
    progress = load(path) if path.exists() else {}
    progress[name] = dict(entries=count, saved=datetime.now().isoformat(timespec='seconds'), **details)
    save(path, progress)
    print(name, count, details, flush=True)


def encode_fixed(text, font):
    result = []
    raw = bytearray()
    for char in text:
        if char == '％':
            code = font.get_code('%')
            if code != '8193':
                raise ValueError('Unexpected fullwidth percent mapping')
            result.append('%')
            raw.extend(bytes.fromhex(code))
        elif char == '#':
            result.append('{ms0083_hash}')
            raw.append(35)
        elif 32 <= ord(char) < 127:
            result.append('|' + font.get_char_ascii(f'{ord(char):02X}'))
            raw.append(ord(char))
        else:
            code = font.get_code(char)
            if code is None:
                raise ValueError(f'Unmapped glyph {char!r}')
            raw.extend(bytes.fromhex(code))
            result.append(char)
    return ''.join(result), bytes(raw)


def fixed(name, translations):
    metadata = next(row for row in load(ROOT / 'reverse/ms0083/fixed_json_extraction.json')['files'] if row['file'] == name)
    font = FontTable(CODE / 'font_table/font_table-kor-jin.json',
                     custom_char_path=ROOT / 'script-pc98/custom_char.json')
    original = load(ROOT / 'script-pc98' / (name + '_jpn.json'))
    result = {}
    errors = []
    for item in metadata['ranges']:
        key = item['address']
        address = key.split('=')[0]
        if address not in translations:
            raise ValueError(f'Missing translation {name}:{address}')
        text = translations[address]
        source = item['original_text']
        if Counter(PRINTF.findall(text)) != Counter(PRINTF.findall(source)):
            raise ValueError(f'Printf controls changed: {address}')
        if Counter(re.findall(r'#(?:%c|[0-9A-F])', text)) != Counter(re.findall(r'#(?:%c|[0-9A-F])', source)):
            raise ValueError(f'Color controls changed: {address}')
        if text.count('@') != source.count('@'):
            raise ValueError(f'Line controls changed: {address}')
        encoded, raw = encode_fixed(text, font)
        padding = item['exact_bytes'] - len(raw)
        if padding < 0:
            errors.append((address, len(raw), item['exact_bytes'], text))
            continue
        trailing = len(text) - len(text.rstrip('@'))
        padded = text[:-trailing] + ' ' * padding + text[-trailing:] if trailing else text + ' ' * padding
        encoded, raw = encode_fixed(padded, font)
        if len(raw) != item['exact_bytes']:
            raise ValueError('Fixed byte size differs')
        result[key] = encoded
    if errors:
        raise ValueError(errors)
    if set(result) != set(original) or len(translations) != len(result):
        raise ValueError('Fixed translation entry set differs')
    save(ROOT / 'script-pc98' / (name + '_kor.json'), result)
    log(name, len(result), byte_lengths_verified=True)


def lang(number, lines):
    name = f'TALK{number:03d}.TP'
    path = ROOT / 'script-pc98/TALK' / (name + '_lang.json')
    document = load(path)
    if len(lines) != len(document['entries']):
        raise ValueError(f'{name}: {len(lines)} lines != {len(document["entries"])} entries')
    for entry, translated in zip(document['entries'], lines):
        if not translated:
            raise ValueError(f'Empty translation {name}:{entry["id"]}')
        if translated == '@keep':
            entry['translation'] = translated
            continue
        source = entry['original']
        if Counter(PRINTF.findall(translated)) != Counter(PRINTF.findall(source)):
            raise ValueError(f'Printf controls changed: {name}:{entry["id"]}')
        # Keep ASCII engine macros and line/message control markers.
        if control_tokens(translated) != control_tokens(source):
            raise ValueError(f'Engine markers changed: {name}:{entry["id"]} {source!r} -> {translated!r}')
        entry['translation'] = translated
    info = load(path.with_name(name + '_info.json'))
    data = (ROOT / 'jpn-pc98/TALK' / name).read_bytes()
    encode = text_encoder('kor-jin', CODE / 'font_table/font_table-kor-jin.json', ROOT)
    _, report = rebuild('TALK/' + name, data, info, document, encode)
    save(path, document)
    log('TALK/' + name, len(lines), **report)


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('kind', choices=('fixed', 'lang'))
    parser.add_argument('name')
    parser.add_argument('translation_file', type=Path)
    args = parser.parse_args()
    translations = load(args.translation_file)
    if args.kind == 'fixed':
        fixed(args.name, translations)
    else:
        lang(int(args.name), translations)
