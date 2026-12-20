"""Verify runtime copies through both script and image writers."""
from pathlib import Path
import shutil
import struct
import unittest
from uuid import uuid4

from PIL import Image

from gspecific.ms0083.common import write_json, write_outputs
from gspecific.ms0083.decode_images import decode_images
from gspecific.ms0083.dialogue import create_documents
from gspecific.ms0083.dlz import encode_dlz
from gspecific.ms0083.write_images import write_images
from gspecific.ms0083.write_scripts import write_scripts


WORKSPACE = Path('C:/work_han/workspace1')


class RuntimeCopyTests(unittest.TestCase):
    def setUp(self):
        self.root = WORKSPACE / '.tmp' / ('ms0083-runtime-test-' + uuid4().hex)
        self.root.mkdir(parents=True)

    def tearDown(self):
        resolved = self.root.resolve()
        if not resolved.is_relative_to((WORKSPACE / '.tmp').resolve()):
            raise ValueError('Refusing cleanup outside test root')
        shutil.rmtree(resolved)

    def script_fixture(self, number=1, translation=''):
        name = f'TALK{number:03d}.TP'
        payload = '原文'.encode('cp932')
        record = b'\x1f' + bytes([len(payload) + 6]) + b'\x01\0\0' + payload + b'\0'
        header = bytearray(520)
        header[:4] = b'TAK\0'
        struct.pack_into('<HHH', header, 4, 521 + len(record), 1, 520)
        data = bytes(header) + record + b'\0'
        source = self.root / 'jpn-pc98/TALK' / name
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_bytes(data)
        info, lang = create_documents('TALK/' + name, data)
        lang['entries'][0]['translation'] = translation
        folder = self.root / 'script-pc98/TALK'
        write_json(folder / (name + '_info.json'), info)
        write_json(folder / (name + '_lang.json'), lang)
        return name, data

    def test_only_recorded_files_are_copied_with_relative_paths(self):
        sentinel = self.root / 'kor-pc98-dosbox-x/SAVE01.DAT'
        sentinel.parent.mkdir(parents=True)
        sentinel.write_bytes(b'keep save')
        stale = self.root / 'kor-pc98/UNRELATED.DAT'
        stale.parent.mkdir()
        stale.write_bytes(b'not in this batch')
        outputs = [('TALK/TEST.TP', b'dialogue'), (Path('CG/CG100.PAC'), b'image')]
        self.assertEqual(write_outputs(self.root, outputs), 2)
        for relative, data in outputs:
            self.assertEqual((self.root / 'kor-pc98' / relative).read_bytes(), data)
            self.assertEqual((self.root / 'kor-pc98-dosbox-x' / relative).read_bytes(), data)
        self.assertEqual(sentinel.read_bytes(), b'keep save')
        self.assertFalse((self.root / 'kor-pc98-dosbox-x/UNRELATED.DAT').exists())

    def test_script_check_only_and_successful_copy(self):
        name, data = self.script_fixture()
        checked = write_scripts(self.root, check_only=True)
        self.assertEqual((checked['wrote'], checked['runtime_copied']), (0, 0))
        self.assertFalse((self.root / 'kor-pc98').exists())
        self.assertFalse((self.root / 'kor-pc98-dosbox-x').exists())
        written = write_scripts(self.root)
        self.assertEqual((written['wrote'], written['runtime_copied']), (1, 1))
        for folder in ('kor-pc98', 'kor-pc98-dosbox-x'):
            self.assertEqual((self.root / folder / 'TALK' / name).read_bytes(), data)
        write_scripts(self.root, check_only=True)
        self.assertEqual((self.root / 'kor-pc98-dosbox-x/TALK' / name).read_bytes(), data)

    def test_invalid_batch_neither_writes_nor_copies(self):
        self.script_fixture(1)
        self.script_fixture(2, 'あ' * 125)
        with self.assertRaisesRegex(ValueError, 'exceeds limit'):
            write_scripts(self.root, encoding='cp932')
        self.assertFalse((self.root / 'kor-pc98').exists())
        self.assertFalse((self.root / 'kor-pc98-dosbox-x').exists())

    def test_image_check_only_and_repacked_archive_copy(self):
        header = bytearray(16)
        header[:4] = b'XLE\0'
        struct.pack_into('<IHHH', header, 4, 72, 8, 1, 1)
        palette = bytes(value for value in range(16) for _ in range(3))
        xle = bytes(header) + palette + b'\x01\0' * 4
        packed = encode_dlz(xle, b'\x9d\x89dlz\0' + b'\0' * 7)
        block = b'FPACK\0' + struct.pack('<HI', 1, 40 + len(packed)) + b'\0' * 4
        block += b'TEST.t1'.ljust(16, b'\0') + struct.pack('<II', 40, len(packed)) + packed
        source = self.root / 'jpn-pc98/CG/CG100.PAC'
        source.parent.mkdir(parents=True)
        source.write_bytes(struct.pack('<II', 8, len(block)) + block)
        self.assertEqual(decode_images(self.root)['images'], 1)
        original = next((self.root / 'image-pc98/CG/CG100.PAC').glob('*.jpn.png'))
        edited = original.with_name(original.name.replace('.jpn.png', '.kor.png'))
        with Image.open(original) as png:
            png.putpixel((0, 0), 15)
            png.save(edited)
        checked = write_images(self.root, check_only=True)
        self.assertEqual((checked['wrote'], checked['runtime_copied']), (0, 0))
        self.assertFalse((self.root / 'kor-pc98').exists())
        self.assertFalse((self.root / 'kor-pc98-dosbox-x').exists())
        written = write_images(self.root)
        self.assertEqual((written['wrote'], written['runtime_copied']), (1, 1))
        output = (self.root / 'kor-pc98/CG/CG100.PAC').read_bytes()
        self.assertEqual(output, (self.root / 'kor-pc98-dosbox-x/CG/CG100.PAC').read_bytes())
        self.assertNotEqual(output, source.read_bytes())


if __name__ == '__main__':
    unittest.main()
