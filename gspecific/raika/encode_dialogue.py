"""Build Raika NSX/EXE files from translated JSON and edited E16 PNGs."""

import argparse
import json
import re
import shutil
import struct
from pathlib import Path

from gspecific.genmu.encode_dialogue import PRINTF, encode_korean
from gspecific.genmu.extract_assets import members
from gspecific.genmu.nsx import rebuild
from gspecific.raika.encode_images import replacements_for


ARCHIVES = ('RK1.NSX', 'RK2.NSX', 'RK3.NSX')
CONTROLS = re.compile(r'/[0-9]+|name')
# Original far-pointer name table: offset words followed by relocated 0x178A.
NAME_POINTERS = {0x1A75C: 0x1A6F2, 0x1A763: 0x1A6F6, 0x1A768: 0x1A6FA,
                 0x1A76D: 0x1A6FE, 0x1A772: 0x1A702}


def translated_bytes(entry, quoted=False):
    text = entry.get('translation', '')
    if not text:
        return None
    original = entry['original']
    if PRINTF.findall(text) != PRINTF.findall(original):
        raise ValueError(f"Printf fields changed: {entry['id']}")
    if quoted and CONTROLS.findall(text) != CONTROLS.findall(original):
        raise ValueError(f"Dialogue controls changed: {entry['id']}")
    if '\x00' in text or (quoted and '"' in text):
        raise ValueError(f"Invalid text control: {entry['id']}")
    if re.findall(r'\r\n|\r|\n', text) != re.findall(r'\r\n|\r|\n', original):
        raise ValueError(f"Line breaks changed: {entry['id']}")
    for control in ('\x07', '\x1b', '\n', '\r', '\t'):
        if text.count(control) != original.count(control):
            raise ValueError(f"Control character changed: {entry['id']}")
    return encode_korean(text)


def encode_members(workspace, archive):
    original = members(workspace / 'jpn-pc98' / archive)
    changes = {}
    for path in sorted((workspace / 'script-pc98').glob(f'{archive}__*_lang.json')):
        doc = json.loads(path.read_text(encoding='utf-8'))
        name = doc.get('member')
        if name not in original:
            raise ValueError(f'Unknown source member: {path}')
        base, raw = original[name]
        if (doc.get('format') != 'raika-nsx-lang-v1' or doc.get('archive') != archive
                or doc.get('offset') != base or doc.get('size') != len(raw)
                or doc.get('encoding') != 'cp932'):
            raise ValueError(f'Document/source mismatch: {path}')
        matches = list(re.finditer(rb'\x22([^\x22]*)\x22', raw))
        entries = doc['entries']
        if len(entries) != len(matches):
            raise ValueError(f'Entry inventory changed: {path}')
        chunks = []
        cursor = 0
        for index, (entry, match) in enumerate(zip(entries, matches)):
            start, end = match.span(1)
            if (entry['id'] != f'{index:04d}' or entry['offset'] != start
                    or entry['size'] != end - start
                    or entry['original'].encode('cp932') != raw[start:end]):
                raise ValueError(f"Source mismatch: {path}:{entry['id']}")
            encoded = translated_bytes(entry, quoted=True)
            chunks.extend((raw[cursor:start], raw[start:end] if encoded is None else encoded))
            cursor = end
        chunks.append(raw[cursor:])
        result = b''.join(chunks)
        if result != raw:
            changes[name] = result
    return changes


def encode_exe(workspace):
    source = (workspace / 'jpn-pc98/RK.EXE').read_bytes()
    path = workspace / 'script-pc98/RK.EXE_lang.json'
    if not path.exists():
        return source
    doc = json.loads(path.read_text(encoding='utf-8'))
    if (doc.get('format') != 'raika-exe-lang-v1' or doc.get('source') != 'RK.EXE'
            or doc.get('encoding') != 'cp932'):
        raise ValueError(f'Invalid EXE language document: {path}')
    result = bytearray(source)
    end = 0
    padding = []
    relocated = []
    for entry in sorted(doc['entries'], key=lambda row: row['offset']):
        start, size = entry['offset'], entry['size']
        raw = entry['original'].encode('cp932') + b'\x00'
        if (start < end or start < 0 or size != len(raw) or start + size > len(source)
                or entry['id'] != f'{start:06X}' or source[start:start + size] != raw):
            raise ValueError(f"EXE source mismatch: {entry['id']}")
        end = start + size
        encoded = translated_bytes(entry)
        if encoded is None:
            continue
        encoded += b'\x00'
        if len(encoded) > size:
            if start not in NAME_POINTERS:
                raise ValueError(f"EXE text exceeds {size - 1} bytes: {entry['id']} ({len(encoded) - 1} bytes)")
            relocated.append((entry, encoded))
            continue
        result[start:end] = encoded.ljust(size, b'\x00')
        if start not in NAME_POINTERS and len(encoded) < size:
            padding.append([start + len(encoded), end])
    # Name pointers are far pointers, so their offset may target any unused
    # translated-string padding within the same 64KiB address window.
    header_size = 0
    relocation_sites = set()
    if relocated:
        header_size = struct.unpack_from('<H', source, 8)[0] * 16
        relocation_count = struct.unpack_from('<H', source, 6)[0]
        relocation_table = struct.unpack_from('<H', source, 24)[0]
        for index in range(relocation_count):
            offset, segment = struct.unpack_from('<HH', source, relocation_table + index * 4)
            relocation_sites.add(header_size + segment * 16 + offset)
    for entry, encoded in relocated:
        pointer = NAME_POINTERS[entry['offset']]
        old_offset, segment = struct.unpack_from('<HH', source, pointer)
        segment_base = header_size + segment * 16
        if (segment != 0x178A or segment_base + old_offset != entry['offset']
                or pointer + 2 not in relocation_sites):
            raise ValueError(f"Unexpected name pointer: {entry['id']}")
        allocation = next((span for span in padding
                           if span[1] - span[0] >= len(encoded)
                           and 0 <= span[0] - segment_base
                           and span[0] - segment_base + len(encoded) <= 0x10000), None)
        if allocation is None:
            raise ValueError(f"Insufficient translated-string padding for name: {entry['id']}")
        target = allocation[0]
        result[target:target + len(encoded)] = encoded
        struct.pack_into('<H', result, pointer, target - segment_base)
        allocation[0] += len(encoded)
        actual_offset, actual_segment = struct.unpack_from('<HH', result, pointer)
        actual = header_size + actual_segment * 16 + actual_offset
        if result[actual:actual + len(encoded)] != encoded:
            raise ValueError(f"Name relocation verification failed: {entry['id']}")
        print(f"EXE name: {entry['id']} -> {target:06X} ({len(encoded) - 1} bytes)", flush=True)
    if len(result) != len(source):
        raise ValueError('EXE length changed')
    return bytes(result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, default=Path('C:/work_han/workspace6'))
    parser.add_argument('--check', action='store_true', help='Validate all results without writing')
    args = parser.parse_args()
    workspace = args.workspace
    results = {}
    expected = {}
    for archive in ARCHIVES:
        source = (workspace / 'jpn-pc98' / archive).read_bytes()
        texts = encode_members(workspace, archive)
        images = replacements_for(workspace, archive)
        changes = dict(texts, **images)
        results[archive] = rebuild(source, changes)
        expected[archive] = {name: changes.get(name, data)
                             for name, (_, data) in members(workspace / 'jpn-pc98' / archive).items()}
        print(f'{archive}: {len(texts)} text members, {len(images)} images', flush=True)
    results['RK.EXE'] = encode_exe(workspace)
    # Validate every member of the rebuilt archives before publishing results.
    import tempfile
    with tempfile.TemporaryDirectory(prefix='raika-encode-') as temporary:
        for archive in ARCHIVES:
            path = Path(temporary) / archive
            path.write_bytes(results[archive])
            actual = {name: data for name, (_, data) in members(path).items()}
            if actual != expected[archive]:
                raise ValueError(f'Rebuilt archive verification failed: {archive}')
    if args.check:
        print('Validated text, EXE, images and rebuilt archives; no outputs written')
        return
    output = workspace / 'kor-pc98'
    runtime = workspace / 'kor-pc98-dosbox-x'
    output.mkdir(exist_ok=True)
    runtime.mkdir(exist_ok=True)
    for name, data in results.items():
        target = output / name
        target.write_bytes(data)
        shutil.copyfile(target, runtime / name)
        if target.read_bytes() != data or (runtime / name).read_bytes() != data:
            raise ValueError(f'Output verification failed: {name}')
        print(f'Wrote and copied: {name} ({len(data)} bytes)', flush=True)


if __name__ == '__main__':
    main()
