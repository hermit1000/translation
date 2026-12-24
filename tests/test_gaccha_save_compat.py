import struct
import unittest
from gspecific.gatchaman.dialogue import encode_jis
from gspecific.gatchaman.save_compat import repair_bytes,checkpoint,SAVE_SIZE


class SaveCompatibilityTests(unittest.TestCase):
    def script(self,slot=0):return encode_jis('あいう')+struct.pack('<3H',0,0x15,slot)+encode_jis('え')+struct.pack('<2H',0,0x3a)

    def test_changes_only_last_two_bytes(self):
        saved=bytearray([17]*SAVE_SIZE);struct.pack_into('<3H',saved,SAVE_SIZE-6,1,144,1110)
        result,report=repair_bytes(bytes(saved),self.script(),0)
        self.assertEqual(result[:-2],saved[:-2])
        self.assertEqual(struct.unpack_from('<H',result,SAVE_SIZE-2)[0],6)
        self.assertEqual(report['scene'],144)

    def test_missing_slot_is_rejected(self):
        with self.assertRaises(ValueError):checkpoint(self.script(1),0)

    def test_ambiguous_slot_is_rejected(self):
        with self.assertRaises(ValueError):checkpoint(self.script()+self.script(),0)

    def test_wrong_size_and_mode_are_rejected(self):
        with self.assertRaises(ValueError):repair_bytes(b'bad',self.script(),0)
        with self.assertRaises(ValueError):repair_bytes(bytes(SAVE_SIZE),self.script(),0)


if __name__=='__main__':unittest.main()
