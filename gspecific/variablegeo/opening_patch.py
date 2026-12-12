"""Prepare OP key-skip, one-shot VGOPSW, and HDVG batch files without building EXEs."""
from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import shutil
import struct


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8', newline='\r\n') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=4)
        stream.write('\n')


def near(at, target):
    return b'\xe8' + struct.pack('<h', target - at - 3)


def op_plan(original):
    assert original[0x452:0x460] == bytes.fromhex('833e41270074f9c70641270000c3')
    assert original[0x332:0x334] == bytes.fromhex('ebbd')
    header = struct.unpack_from('<H', original, 8)[0] * 16
    minimum = struct.unpack_from('<H', original, 10)[0] * 16
    # Cover ALL original BSS and stack before appending executable bytes.
    # OP writes globals beginning exactly at its original on-disk EOF.
    helper = (len(original) + minimum + 15) & ~15
    ss, sp = struct.unpack_from('<HH', original, 14)
    assert helper >= header + ss * 16 + sp
    code = bytearray.fromhex('50 53 b401 cd18 0aff 7409 b400 cd18 5b58 e90000 5b58 833e412700 c3')
    assert code[16] == 0xE9
    struct.pack_into('<h', code, 17, 0x334 - (helper + 19))
    image = original + bytes(helper - len(original)) + code
    size = len(image)
    patches = [(2, struct.pack('<HH', size % 512, (size + 511) // 512),
                'OP expanded image size; original code/data/stack addresses unchanged'),
               (0x332, b'\x90\x90', 'OP normal completion: cleanup and return to batch'),
               (0x452, near(0x452, helper) + b'\x90\x90',
                'OP timer wait: key check then original timer condition')]
    return bytes(image), patches, helper


def launcher_plan(original):
    assert original[0x2C8:0x2CE] == bytes.fromhex('837efc017418')
    body = bytearray(original[0x2C8:0x2CE])
    for command, filename in ((0xB6, 0xB7), (0xC2, 0xC3)):
        body.extend(b'\x68' + struct.pack('<H', command))
        body.extend(b'\x68' + struct.pack('<H', filename) + b'\x0e')
        body.extend(near(0x2C8 + len(body), 0x200))
        body.extend(b'\x59\x59')
    assert 0x2C8 + len(body) == 0x2E6
    body.extend(bytes.fromhex('8be55dcb9090'))
    assert len(body) == 0x24
    return [(0x2C8, bytes(body), 'VGOPSW: SSEL then OP once; return to batch instead of repeating OP')]


def applied(original, patches):
    result = bytearray(original)
    for offset, raw, _ in patches:
        result[offset:offset + len(raw)] = raw
    return bytes(result)


def verify(op, launcher):
    from unicorn import Uc, UC_ARCH_X86, UC_MODE_16, UC_HOOK_CODE, UC_HOOK_INTR
    from unicorn.x86_const import (UC_X86_REG_AX, UC_X86_REG_BX, UC_X86_REG_CS,
                                  UC_X86_REG_DS, UC_X86_REG_IP, UC_X86_REG_SS,
                                  UC_X86_REG_SP, UC_X86_REG_BP, UC_X86_REG_DX)

    def machine(exe):
        uc = Uc(UC_ARCH_X86, UC_MODE_16)
        uc.mem_map(0, 0x200000)
        header = struct.unpack_from('<H', exe, 8)[0] * 16
        image = bytearray(exe[header:])
        count, table = struct.unpack_from('<H', exe, 6)[0], struct.unpack_from('<H', exe, 24)[0]
        for i in range(count):
            offset, segment = struct.unpack_from('<HH', exe, table + i * 4)
            pos = segment * 16 + offset
            struct.pack_into('<H', image, pos, (struct.unpack_from('<H', image, pos)[0] + 0x1000) & 65535)
        uc.mem_write(0x10000, bytes(image))
        for register, value in ((UC_X86_REG_CS, 0x1000), (UC_X86_REG_SS, 0x8000), (UC_X86_REG_SP, 0xFF00)):
            uc.reg_write(register, value)
        return uc, header

    outcomes = []
    for pending, entry in ((False, 0x452), (True, 0x452), (False, 0x332)):
        uc, header = machine(op)
        ds = 0x114E
        uc.reg_write(UC_X86_REG_DS, ds)
        uc.reg_write(UC_X86_REG_AX, 0x1234)
        uc.reg_write(UC_X86_REG_BX, 0x5678)
        uc.mem_write(0x8FF00, struct.pack('<H', 0xFFF0))
        uc.mem_write(ds * 16 + 0x2741, b'\x01\x00')
        uc.mem_write(ds * 16 + 0x2728, struct.pack('<HH', 0x4567, 0x2345))
        events = []

        def interrupt(uc, number, _):
            ax = uc.reg_read(UC_X86_REG_AX)
            if number == 0x18:
                if ax >> 8 == 1:
                    bx = uc.reg_read(UC_X86_REG_BX)
                    uc.reg_write(UC_X86_REG_BX, (bx & 255) | (0x100 if pending else 0))
                else:
                    assert ax >> 8 == 0 and pending
                    events.append('consume key')
            elif number == 0x21 and ax == 0x250A:
                assert uc.reg_read(UC_X86_REG_DS) == 0x2345
                assert uc.reg_read(UC_X86_REG_DX) == 0x4567
                events.append('restore IRQ vector')
            elif number == 0xD2:
                assert ax & 255 == 0
                events.append('stop sound')
            elif number == 0x21 and ax == 0x4C00:
                events.append('DOS exit')
                uc.emu_stop()
            else:
                raise AssertionError((number, hex(ax)))

        def hook(uc, address, size, _):
            file = address - 0x10000 + header
            if address == 0x1FFF0:
                events.append('timer returned')
                uc.emu_stop()
            elif file in (0x1112, 0x166A):
                events.append('stop IRQ' if file == 0x1112 else 'screen cleanup')
                stack = uc.reg_read(UC_X86_REG_SP)
                ip = int.from_bytes(uc.mem_read(0x80000 + stack, 2), 'little')
                uc.reg_write(UC_X86_REG_SP, stack + 2)
                uc.reg_write(UC_X86_REG_IP, ip)

        uc.hook_add(UC_HOOK_INTR, interrupt)
        uc.hook_add(UC_HOOK_CODE, hook)
        uc.emu_start(0x10000 + entry - header, 0x1FFF1, count=10000)
        if not pending and entry == 0x452:
            assert events == ['timer returned'], events
            assert uc.reg_read(UC_X86_REG_AX) == 0x1234 and uc.reg_read(UC_X86_REG_BX) == 0x5678
            assert uc.mem_read(ds * 16 + 0x2741, 2) == b'\0\0'
        else:
            assert events == (['consume key'] if pending else []) + [
                'stop IRQ', 'restore IRQ vector', 'stop sound', 'screen cleanup', 'DOS exit'], events
        outcomes.append(events)

    for error in (0, 1):
        uc, header = machine(launcher)
        bp = 0xFE00
        uc.reg_write(UC_X86_REG_BP, bp)
        uc.reg_write(UC_X86_REG_SP, bp - 6)
        uc.mem_write(0x80000 + bp, struct.pack('<HHH', 0, 0xFFF0, 0x1000))
        uc.mem_write(0x80000 + bp - 4, struct.pack('<H', error))
        calls = []
        returned = []

        def launcher_hook(uc, address, size, _):
            if address == 0x1FFF0:
                returned.append(True)
                uc.emu_stop()
            elif address == 0x10000:  # near entry 0000, called as far via PUSH CS
                stack = uc.reg_read(UC_X86_REG_SP)
                ip, cs, filename, command = struct.unpack('<HHHH', bytes(uc.mem_read(0x80000 + stack, 8)))
                calls.append((filename, command))
                uc.reg_write(UC_X86_REG_SP, stack + 4)
                uc.reg_write(UC_X86_REG_CS, cs)
                uc.reg_write(UC_X86_REG_IP, ip)

        uc.hook_add(UC_HOOK_CODE, launcher_hook)
        uc.emu_start(0x10000 + 0x2C8 - header, 0x1FFF1, count=10000)
        assert returned and calls == ([] if error else [(0xB7, 0xB6), (0xC3, 0xC2)]), calls
        outcomes.append(calls)
    return outcomes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('workspace', type=Path)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    work = args.workspace.resolve()
    original = (work / 'jpn-pc98/OP.EXE').read_bytes()
    launcher = (work / 'jpn-pc98/VGOPSW.EXE').read_bytes()
    expanded, patches, helper = op_plan(original)
    lp = launcher_plan(launcher)
    report = {'original_OP_size': len(original), 'patched_OP_size': len(expanded),
              'helper_file_offset': f'{helper:05X}', 'verification': verify(applied(expanded, patches), applied(launcher, lp)),
              'game_EXEs_written': False, 'live_test': 'pending'}
    if args.apply:
        backup = work / 'backup' / ('before_VG_opening_' + datetime.now().strftime('%Y%m%d_%H%M%S'))
        backup.mkdir(parents=True)
        for name, source, changes in [('OP.EXE', original, patches), ('VGOPSW.EXE', launcher, lp)]:
            if name == 'OP.EXE':
                changes = changes + [(helper, expanded[helper:], 'OP key-check helper; storage supplied by zero_padding')]
            for lang in ('jpn', 'kor'):
                path = work / f'script-pc98/{name}_{lang}.json'
                shutil.copy2(path, backup / path.name)
                document = json.loads(path.read_text(encoding='utf-8'))
                for offset, raw, comment in changes:
                    data = (source[offset:offset + len(raw)] if offset < len(source) else bytes(len(raw))) if lang == 'jpn' else raw
                    document[f'{offset:05X}={offset + len(raw) - 1:05X}'] = '0x:' + data.hex().upper() + '#' + comment
                if name == 'OP.EXE':
                    document.pop('binary_input', None)
                    document['zero_padding'] = f'{len(original):05X}:{len(expanded)-len(original):05X}'
                save(path, document)
        resource = work / 'binary_inputs-pc98/OP.EXE/OP.expanded.EXE'
        if resource.exists():
            shutil.copy2(resource, backup / resource.name)
            resource.unlink()
        # Only edit working/output batches; never change jpn-pc98 originals.
        batch_paths = [work / 'kor-pc98/HDVG.BAT', work / 'kor-pc98-dosbox-x/HDVG.BAT']
        for index, path in enumerate(batch_paths):
            if path.exists():
                shutil.copy2(path, backup / f'{index}_HDVG.BAT')
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'@echo off\r\nunchi -p -e\r\npcmdrv\r\nfmp3 -m -2\r\nvgopsw\r\nvgsw\r\nfmp3 -r\r\npcmdrv -r\r\nunchi -r\r\n')
        report['backup'] = str(backup)
        report['generated_image_sha256'] = hashlib.sha256(expanded).hexdigest()
        report['expansion'] = 'JSON zero_padding and inline raw code; no external binary required'
        report['batches'] = [str(p) for p in batch_paths]
    save(work / 'reverse/vg/opening_patch_validation.json', report)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
