import contextlib
from io import StringIO
import json
from pathlib import Path
import struct
import tempfile
import unittest

from module.font_table import FontTable
from gspecific.gatchaman.prepare_exe_scripts import (
    CODE_ROOT, encode_fixed, extract_data, extract_inline, prepare,
)


def executable(payload=b''):
    raw = bytearray(256)
    raw[:2] = b'MZ'
    struct.pack_into('<H', raw, 8, 2)
    raw[32:37] = bytes.fromhex('ba04008eda')
    raw[96:96 + len(payload)] = payload
    return raw


class GacchaExeTests(unittest.TestCase):
    def setUp(self):
        self.font = FontTable(CODE_ROOT / 'font_table/font_table-jpn.json')
        self.font.set_custom_char({'0A': '␂', '0D': '␍'})

    def test_ansi_and_terminators_remain_outside_editing_range(self):
        payload = b'\x1b[31m' + 'テスト%d'.encode('cp932') + b'\r\n\0'
        raw = executable(payload)
        strings, report = extract_data('MAIN.EXE', raw, self.font)
        self.assertEqual(len(strings), 1)
        value = next(iter(strings.values()))
        entry = report['entries'][0]
        self.assertEqual(entry['address'], '00065=0006E')
        self.assertEqual(entry['printf_tokens'], ['%d'])
        self.assertEqual(encode_fixed(value, self.font), payload[5:-1])
        self.assertEqual(entry['following_byte'], '00')

    def test_inline_blocks_preserve_every_instruction(self):
        raw = executable()
        text = 'エラー'.encode('cp932')
        block = b''.join(b'\xb2' + bytes([c]) + b'\xcd\x21' for c in text)
        raw[40:42 + len(block)] = b'\xb4\x02' + block
        strings, report = extract_inline(raw)
        self.assertEqual(len(strings), 1)
        self.assertEqual(report['entries'][0]['byte_offsets'], list(range(43, 42 + len(block), 4)))
        self.assertEqual(encode_fixed(next(iter(strings.values())), self.font), block)

    def test_install_generated_commands_are_excluded(self):
        raw = executable(b'copy %s %s >nul\0')
        strings, report = extract_data('INSTALL.EXE', raw, self.font)
        self.assertEqual(strings, {})
        self.assertEqual(len(report['excluded']), 1)

    def test_check_only_and_existing_translation_preservation(self):
        with tempfile.TemporaryDirectory(prefix='gaccha-exe-') as directory:
            workspace = Path(directory)
            source = workspace / 'jpn-pc98'
            source.mkdir()
            for name in ('MAIN.EXE', 'INSTALL.EXE'):
                (source / name).write_bytes(executable('テスト'.encode('cp932') + b'\0'))
            raw = executable()
            block = b''.join(b'\xb2' + bytes([c]) + b'\xcd\x21' for c in 'エラー'.encode('cp932'))
            raw[40:42 + len(block)] = b'\xb4\x02' + block
            (source / 'GACCHA.EXE').write_bytes(raw)
            with contextlib.redirect_stdout(StringIO()):
                prepare(workspace, check_only=True)
                self.assertFalse((workspace / 'script-pc98').exists())
                prepare(workspace)
                path = workspace / 'script-pc98/MAIN.EXE_kor.json'
                doc = json.loads(path.read_text(encoding='utf-8'))
                key = next(iter(doc))
                doc[key] = '試験中'
                path.write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8')
                before = path.read_bytes()
                prepare(workspace)
                self.assertEqual(path.read_bytes(), before)
                original = workspace / 'script-pc98/MAIN.EXE_jpn.json'
                original.write_text('{}', encoding='utf-8')
                with self.assertRaisesRegex(ValueError, 'source/address set differs'):
                    prepare(workspace)


if __name__ == '__main__':
    unittest.main()
