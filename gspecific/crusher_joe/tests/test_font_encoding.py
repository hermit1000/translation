import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import unittest
from paths import DEFAULT_WORKSPACE
from font_encoding import make_encoder
from scripts import font_encoder

class FontEncodingTests(unittest.TestCase):
    def test_spaces_and_aliases(self):
        enc=make_encoder(DEFAULT_WORKSPACE)
        self.assertEqual(enc(' A '),b'_A_')
        self.assertEqual(enc(' A ',False),b' A ')
        self.assertEqual(enc('\u3000\uff01\uff1f\u00b7'),bytes.fromhex('8140213f8145'))

    def test_legacy_encoder_matches(self):
        from paths import DEFAULT_FONT_TABLE
        text='??? ? ?? 123,.'
        self.assertEqual(make_encoder(DEFAULT_WORKSPACE)(text),font_encoder(DEFAULT_WORKSPACE,DEFAULT_FONT_TABLE)(text))
