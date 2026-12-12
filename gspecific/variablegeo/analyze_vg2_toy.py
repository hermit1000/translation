"""Compare VG2 TOY5 streams with the unmodified VG2OP 16-bit decoder.

This diagnostic writes only a report, never game files or image assets.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import struct

from unicorn import Uc, UC_ARCH_X86, UC_MODE_16
from unicorn.x86_const import UC_X86_REG_CS, UC_X86_REG_DS, UC_X86_REG_SS, UC_X86_REG_SP

from gspecific.steamhearts.image_codec import Bits


def inspect_stream(data):
    assert data[:6] == b'TOY5\x1a\x00'
    start = 56 + struct.unpack_from('<H', data, 6)[0]
    flags = Bits(data[56:start])
    source = start
    cache = [bytes(4)] * 256
    cache_index = 0
    tuples = []
    while len(tuples) < 32000:
        if flags.read() == 0:
            value = data[source:source + 4]
            assert len(value) == 4
            source += 4
            cache[cache_index] = value
            cache_index = (cache_index + 1) & 255
            count = 1
        else:
            selector = flags.gamma()
            if selector == 1:
                value = cache[data[source]]
                source += 1
            else:
                reference = len(tuples) - (selector - 1) * 80
                assert reference >= 0
                value = tuples[reference]
            count = flags.gamma()
        tuples.extend([value] * count)
    planar = b''.join(bytes(v[p] for v in tuples[:32000]) for p in range(4))
    return planar, {
        'decoded_tuples': len(tuples), 'overflow_tuples': len(tuples) - 32000,
        'unused_literal_bytes': len(data) - source,
        'unused_literal_hex': data[source:].hex(),
        'unused_flag_bits': len(flags.data) * 8 - flags.position,
    }


def native_decode(exe, data):
    # VG2OP file 05907: CS:0007; CS base is file 05900, MZ header 00600.
    assert exe[0x595f:0x5968] == bytes.fromhex('81ff007d7203e90302')
    uc = Uc(UC_ARCH_X86, UC_MODE_16)
    uc.mem_map(0, 0x200000)
    uc.mem_write(0x10000, exe[0x600:])
    uc.mem_write(0x60000, data)
    uc.mem_write(0x8ff00, struct.pack('<5H', 0, 0x8000, 0x6000, 0, 0x7000))
    for reg, value in [(UC_X86_REG_CS, 0x1530), (UC_X86_REG_DS, 0x4000),
                       (UC_X86_REG_SS, 0x8000), (UC_X86_REG_SP, 0xff00)]:
        uc.reg_write(reg, value)
    uc.emu_start(0x15307, 0x80000, count=5000000)
    assert uc.reg_read(UC_X86_REG_CS) == 0x8000, 'native decoder did not return'
    return b''.join(bytes(uc.mem_read(base, 32000)) for base in (0xa8000, 0xb0000, 0xb8000, 0xe0000))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('workspace', type=Path)
    args = parser.parse_args()
    source = args.workspace / 'jpn-pc98'
    exe = (source / 'VG2OP.EXE').read_bytes()
    results = []
    for path in sorted(source.glob('*.TOY')):
        planar, stats = inspect_stream(path.read_bytes())
        native = native_decode(exe, path.read_bytes())
        assert planar == native, f'{path.name}: native image mismatch'
        results.append({'file': path.name, **stats, 'native_match': True,
                        'planar_sha256': hashlib.sha256(planar).hexdigest()})
    report = {'native_decoder': 'VG2OP.EXE file 05907..05B72',
              'termination_check': '0595F: CMP DI,7D00; JB 05968; else return',
              'input': 'Original jpn-pc98; no game files written',
              'verified_files': len(results),
              'unused_literals_histogram': dict(Counter(r['unused_literal_bytes'] for r in results)),
              'overflow_histogram': dict(Counter(r['overflow_tuples'] for r in results)),
              'files': results}
    out = args.workspace / 'reverse/vg2/toy_native_validation.json'
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'{len(results)} TOY5 files matched original VG2 decoder; report: {out}', flush=True)
    print('unused literals:', report['unused_literals_histogram'])
    print('overflow:', report['overflow_histogram'])


if __name__ == '__main__':
    main()
