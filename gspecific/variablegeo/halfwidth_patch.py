"""VG.EXE shared dialogue reader: ASCII 8px and double-byte 16px, fixed size."""
from __future__ import annotations

import argparse
from datetime import datetime
import json
from pathlib import Path
import shutil
import struct

from .opening_patch import save


class Code:
    def __init__(self, base):
        self.base, self.data, self.labels, self.fixups = base, bytearray(), {}, []

    @property
    def address(self):
        return self.base + len(self.data)

    def emit(self, value):
        self.data.extend(bytes.fromhex(value))

    def label(self, name):
        self.labels[name] = self.address

    def branch(self, opcode, target, size=1):
        self.emit(opcode)
        self.fixups.append((len(self.data), target, size))
        self.data.extend(bytes(size))

    def finish(self):
        for position, target, size in self.fixups:
            address = self.labels[target] if isinstance(target, str) else target
            offset = address - self.base - position - size
            self.data[position:position + size] = offset.to_bytes(size, 'little', signed=True)
        return bytes(self.data)


def plan(original):
    start, end, far_entry = 0x7CDA, 0x7F1E, 0x7DFE
    assert original[start:start+6] == bytes.fromhex('558bec83ec06')
    assert original[far_entry:far_entry+6] == bytes.fromhex('558bec83ec04')
    code = Code(start)
    segments = []

    def far(segment, offset):
        code.emit('9a')
        code.data.extend(struct.pack('<H', offset))
        segments.append(code.address)
        code.data.extend(struct.pack('<H', segment))

    # Near-data and far-data entry points keep the original far-call ABI.
    code.emit('55 8bec 57 56 06 1e07 8b7606')
    code.branch('e8', 'loop', 2)
    code.emit('07 5e5f5d cb')
    code.label('loop')
    code.emit('268a04 0ac0')
    code.branch('0f84', 'done', 2)
    code.emit('3c6e')
    code.branch('0f84', 'newline', 2)
    far(0x159A, 9)
    far(0x159A, 9)
    code.emit('268b04 3c80')
    code.branch('72', 'narrow')
    code.emit('86e0 83c602 bb0200')
    code.branch('eb', 'character')
    code.label('narrow')
    code.emit('32e4 46 bb0100')
    code.label('character')
    code.emit('8bf8 53 a12a20 03062220 c1e003 8bd8 a12c20 03062420 c1e004 8bd0')
    # Match all four original shadow/foreground calls, including color and
    # coordinates. The native glyph renderer already supports 8px ASCII.
    code.emit('43 42 33c9')
    code.branch('e8', 'draw', 2)
    code.emit('43')
    code.branch('e8', 'draw', 2)
    code.emit('83eb02 4a 8b0e2020')
    code.branch('e8', 'draw', 2)
    code.emit('43')
    code.branch('e8', 'draw', 2)
    code.emit('5b 011e2220 a12620 2b062a20 3b062220')
    code.branch('7d', 'again')
    code.emit('c70622200000 ff062420 a12820 2b062c20 3b062420')
    code.branch('7d', 'again')
    code.emit('0e')
    code.branch('e8', 0x7C9C, 2)
    code.label('again')
    code.branch('e9', 'loop', 2)
    code.label('newline')
    code.emit('46 c70622200000 ff062420')
    code.branch('e9', 'loop', 2)
    code.label('done')
    code.emit('c3')
    code.label('draw')
    code.emit('50 53 51 52 57 51 52 53')
    far(0x197F, 0x4F8)
    code.emit('83c408 5a595b58 c3')
    assert code.address <= far_entry
    code.data.extend(b'\x90' * (far_entry - code.address))
    code.emit('55 8bec 57 56 c47606')
    code.branch('e8', 'loop', 2)
    code.emit('5e5f5d cb')

    header = struct.unpack_from('<H', original, 8)[0] * 16
    table, count = struct.unpack_from('<H', original, 24)[0], struct.unpack_from('<H', original, 6)[0]
    entries = []
    for i in range(count):
        entry = table + i * 4
        offset, segment = struct.unpack_from('<HH', original, entry)
        absolute = header + segment * 16 + offset
        if start <= absolute < end:
            assert segment == 0x525
            entries.append(entry)
    assert len(entries) == 12
    # Keep the existing relocation count. Unused records point at unreachable
    # segment words, not live instructions or arbitrary NOPs.
    while len(segments) < len(entries):
        segments.append(code.address)
        code.data.extend(struct.pack('<H', 0x197F))
    body = code.finish()
    assert len(body) <= end - start
    patches = [(start, body.ljust(end-start, b'\x90'), 'VG near/far dialogue: ASCII 1-byte/8px; double-byte 16px; n remains newline')]
    for index, (entry, absolute) in enumerate(zip(entries, segments)):
        offset = absolute - header - 0x525 * 16
        role = ('첫 번째 대기 호출', '두 번째 대기 호출', '공통 글리프 호출')[index] if index < 3 else f'미사용 슬롯 {index - 2} 보존'
        comment = f'VG 반각 공통 출력기(07CDA=07F1D, EXE/TXT 전체 대사) MZ 재배치: {role}; 대상 코드 {absolute:05X}'
        patches.append((entry, struct.pack('<H', offset), comment))
    rows = 0x1B877
    assert original[rows:rows+32] == b''.join(bytes([r, r % 2]) for r in range(16))
    patches.append((rows, b''.join(bytes([r, 0]) for r in range(16)), 'VG ASCII: full 8x16 glyph height'))
    return sorted(patches), {'near': start, 'far': far_entry, 'labels': code.labels, 'row_table': rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('workspace', type=Path)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    work = args.workspace.resolve()
    original = (work / 'jpn-pc98/VG.EXE').read_bytes()
    patches, profile = plan(original)
    from .verify_halfwidth import verify
    report = verify(original, patches, profile, work)
    if args.apply:
        backup = work / 'backup' / ('before_VG_halfwidth_' + datetime.now().strftime('%Y%m%d_%H%M%S'))
        backup.mkdir(parents=True)
        for language in ('jpn', 'kor'):
            path = work / f'script-pc98/VG.EXE_{language}.json'
            shutil.copy2(path, backup / path.name)
            data = json.loads(path.read_text(encoding='utf-8'))
            for offset, replacement, comment in patches:
                raw = original[offset:offset+len(replacement)] if language == 'jpn' else replacement
                data[f'{offset:05X}={offset+len(raw)-1:05X}'] = '0x:' + raw.hex().upper() + '#' + comment
            save(path, data)
        report['backup'] = str(backup)
    report.update(applied=args.apply, EXEs_written=False, file_size=len(original), reserved_ASCII='n = newline')
    save(work / 'reverse/vg/halfwidth_validation.json', report)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
