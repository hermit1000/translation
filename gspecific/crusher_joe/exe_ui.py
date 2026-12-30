"""Rebuild the known CJXSD executable as a relocated, uncompressed DOS MZ.

The original unpacker is emulated; its relocation loop supplies the actual
relocation addresses. No game initialization or DOS services are executed.
"""
import hashlib
import json
import re
from pathlib import Path
import struct

SOURCE_SHA256 = '8b1fe7d010cb035f250fcf31b3ccad318a59aa8c86a1a8cb9150bb5659dc5ce2'
IMAGE_SIZE = 0x17C70
ENTRY_IP = 0x7885
PACK_SEGMENT = 0x17C7
RELOC_IP = 0x155C
EXIT_IP = 0x156F


def word(data, at):
    return struct.unpack_from('<H', data, at)[0]


def load_mz(raw, base):
    """Apply the DOS loader's segment fixups to an MZ load image."""
    if raw[:2] != b'MZ':
        raise ValueError('Not an MZ executable')
    image = bytearray(raw[word(raw, 8)*16:])
    for n in range(word(raw, 6)):
        offset, segment = struct.unpack_from('<HH', raw, word(raw, 24)+n*4)
        at = segment*16+offset
        if at+2 > len(image):
            raise ValueError('MZ relocation outside load image')
        struct.pack_into('<H', image, at, (word(image, at)+base)&0xFFFF)
    return bytes(image)


def unpack(raw, base=0x1000):
    if hashlib.sha256(raw).hexdigest() != SOURCE_SHA256:
        raise ValueError('Unsupported CJXSD.EXE: source SHA256 differs')
    from unicorn import Uc, UC_ARCH_X86, UC_MODE_16, UC_HOOK_CODE, UC_HOOK_INTR
    from unicorn.x86_const import (UC_X86_REG_CS, UC_X86_REG_IP,
        UC_X86_REG_SS, UC_X86_REG_SP, UC_X86_REG_DS, UC_X86_REG_ES,
        UC_X86_REG_BX)
    machine = Uc(UC_ARCH_X86, UC_MODE_16)
    machine.mem_map(0, 0x200000)
    machine.mem_write(base*16, load_mz(raw, base))
    registers = [(UC_X86_REG_CS, base+word(raw, 22)),
                 (UC_X86_REG_IP, word(raw, 20)),
                 (UC_X86_REG_SS, base+word(raw, 14)),
                 (UC_X86_REG_SP, word(raw, 16)),
                 (UC_X86_REG_DS, base-16), (UC_X86_REG_ES, base-16)]
    for register, value in registers:
        machine.reg_write(register, value)
    relocations = []
    finished = []
    pack_start = (base+PACK_SEGMENT)*16
    def relocation(u, address, size, _):
        if bytes(u.mem_read(address, size)) != b'\x26\x01\x2f':
            raise ValueError('Unexpected unpacker relocation instruction')
        at = u.reg_read(UC_X86_REG_ES)*16+u.reg_read(UC_X86_REG_BX)-base*16
        if not 0 <= at <= IMAGE_SIZE-2:
            raise ValueError('Unpacker relocation outside output image')
        relocations.append(at)
    def stop(u, address, size, _):
        expected = b'\xea'+struct.pack('<HH', ENTRY_IP, base)
        if bytes(u.mem_read(address, size)) != expected:
            raise ValueError('Unexpected unpacker exit')
        if (u.reg_read(UC_X86_REG_SS) != base+word(raw, 14)
                or u.reg_read(UC_X86_REG_SP) != word(raw, 16)
                or u.reg_read(UC_X86_REG_DS) != base-16
                or u.reg_read(UC_X86_REG_ES) != base-16):
            raise ValueError('Unpacker exit registers differ from MZ startup state')
        finished.append(True)
        u.emu_stop()
    def interrupt(u, number, _):
        raise ValueError(f'Unexpected interrupt in unpacker: {number:02X}')
    machine.hook_add(UC_HOOK_CODE, relocation,
                     begin=pack_start+RELOC_IP, end=pack_start+RELOC_IP)
    machine.hook_add(UC_HOOK_CODE, stop,
                     begin=pack_start+EXIT_IP, end=pack_start+EXIT_IP)
    machine.hook_add(UC_HOOK_INTR, interrupt)
    machine.emu_start(base*16+word(raw, 20), 0, count=2000000)
    if not finished or len(relocations) != 1822 or len(set(relocations)) != 1822:
        raise ValueError('Incomplete unpacking or unexpected relocation count')
    loaded = bytes(machine.mem_read(base*16, IMAGE_SIZE))
    image = bytearray(loaded)
    for at in relocations:
        struct.pack_into('<H', image, at, (word(image, at)-base)&0xFFFF)
    return bytes(image), relocations, loaded


def make_mz(source, image, relocations):
    header_size = ((28+4*len(relocations)+15)//16)*16
    total = header_size+len(image)
    # Preserve the original total minimum allocation despite the larger image.
    original_paragraphs = (len(source)-word(source, 8)*16+15)//16
    image_paragraphs = (len(image)+15)//16
    minimum = max(0, original_paragraphs+word(source, 10)-image_paragraphs)
    maximum = max(minimum, original_paragraphs+word(source, 12)-image_paragraphs)
    header = bytearray(header_size)
    struct.pack_into('<14H', header, 0, 0x5A4D, total%512,
        (total+511)//512, len(relocations), header_size//16, minimum,
        maximum, word(source, 14), word(source, 16), 0, ENTRY_IP, 0, 28, 0)
    for i, at in enumerate(relocations):
        struct.pack_into('<HH', header, 28+i*4, at&15, at>>4)
    return bytes(header)+image


def build_executable(root, encoder):
    raw = (root/'jpn-pc98/CJXSD.EXE').read_bytes()
    image, relocations, loaded = unpack(raw)
    other_image, other_relocations, other_loaded = unpack(raw, 0x1234)
    if image != other_image or relocations != other_relocations:
        raise ValueError('Unpacked image is not independent of load segment')
    pristine = make_mz(raw, image, relocations)
    if load_mz(pristine, 0x1000) != loaded or load_mz(pristine, 0x1234) != other_loaded:
        raise ValueError('Rebuilt MZ does not reproduce the original load image')
    lang = json.loads((root/'script-pc98/CJXSD.EXE.runtime_ui_lang.json').read_text(encoding='utf-8-sig'))
    info = json.loads((root/'script-pc98/CJXSD.EXE.runtime_ui_info.json').read_text(encoding='utf-8-sig'))
    if lang['format'] != 'crusher-joe-runtime-ui-lang-v1' or lang['source_info'] != 'CJXSD.EXE.runtime_ui_info.json':
        raise ValueError('Unexpected runtime UI JSON format')
    patched = bytearray(image)
    edits = []
    seen = set()
    for row in lang['entries']:
        original = bytes.fromhex(row['original_hex'])
        source = info['sources'][row['source']]
        dump = (root/source['path']).read_bytes()
        if hashlib.sha256(dump).hexdigest() != source['sha256']:
            raise ValueError('Runtime reference dump changed')
        if dump[row['offset']:row['offset']+len(original)] != original:
            raise ValueError(f"Runtime source text changed: {row['id']}")
        if original.decode('cp932').rstrip('　 ') != row['original'].rstrip('　 '):
            raise ValueError(f"Runtime original text changed: {row['id']}")
        prefix = bytes.fromhex(row.get('context_prefix_hex',''))
        suffix = bytes.fromhex(row.get('context_suffix_hex',''))
        content = prefix+original+suffix
        needle = bytes([len(content)])+content
        displacement = 1+len(prefix)
        if prefix or suffix:
            reference_start = row['offset']-displacement
            if (row.get('length_prefix_offset') != reference_start
                    or dump[reference_start:reference_start+len(needle)] != needle):
                raise ValueError(f"UI decoration context changed: {row['id']}")
        matches = [match.start() for match in re.finditer(re.escape(needle),image)]
        if 'match_index' in row:
            references = [match.start()+displacement for match in re.finditer(re.escape(needle),dump)]
            index = row['match_index']
            count = row.get('match_count')
            if (count not in (2,4) or len(matches) != count or len(references) != count
                    or not isinstance(index,int) or not 0 <= index < count
                    or references[index] != row['offset']):
                raise ValueError(f"Repeated UI string match changed: {row['id']}")
            at = matches[index]+displacement
        else:
            if len(matches) != 1:
                raise ValueError(f"Runtime text has no unique EXE match: {row['id']}")
            at = matches[0]+displacement
        if row['limits']['max_bytes'] != len(original):
            raise ValueError(f"Runtime byte limit changed: {row['id']}")
        positions = set(range(at, at+len(original)))
        if seen & positions or any(p in positions or p+1 in positions for p in relocations):
            raise ValueError('Text overlaps another edit or MZ relocation')
        seen.update(positions)
        if row['translation'] in ('', '@keep'):
            continue
        if any(ord(c)<32 for c in row['translation']):
            raise ValueError(f"Control character in UI text: {row['id']}")
        payload = encoder(row['translation'])
        if len(payload) > len(original):
            raise ValueError(f"UI text exceeds {len(original)} bytes: {row['id']}")
        spare = len(original)-len(payload)
        payload += b'\x81\x40'*(spare//2)+b' '*(spare%2)
        patched[at:at+len(original)] = payload
        edits.append(dict(id=row['id'], image_offset=at, bytes=len(original)))
    if len(lang['entries']) != 99:
        raise ValueError('Runtime UI entry count changed')
    result = make_mz(raw, bytes(patched), relocations)
    for base in (0x1000, 0x1234, 0x2000):
        expected = bytearray(load_mz(pristine, base))
        for edit in edits:
            a, n = edit['image_offset'], edit['bytes']
            expected[a:a+n] = patched[a:a+n]
        if load_mz(result, base) != expected:
            raise ValueError('Patched MZ load verification failed')
    return result, dict(source_sha256=SOURCE_SHA256,
        output_sha256=hashlib.sha256(result).hexdigest(), output_bytes=len(result),
        relocation_count=len(relocations), entry_cs=0, entry_ip=ENTRY_IP,
        load_segments_checked=['1000','1234','2000'],
        emulator_gameplay_tested=False, edits=edits)
