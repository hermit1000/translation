import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from paths import DEFAULT_WORKSPACE, DATA_DIR
from pathlib import Path
import unittest
from script_fixes import apply_runtime_fixes
from dialogue import decode

ROOT = DEFAULT_WORKSPACE


class ScriptFixTests(unittest.TestCase):
    def test_actual_scene_changes_exactly_one_byte(self):
        original = (ROOT/'jpn-pc98/CJ_SC14C.DAG').read_bytes()
        result, fixes = apply_runtime_fixes('CJ_SC14C.DAG',original)
        self.assertEqual(len(result),len(original))
        self.assertEqual(sum(a!=b for a,b in zip(result,original)),1)
        self.assertEqual(len(fixes),1)
        self.assertEqual(decode(result)[fixes[0]['offset']],ord('0'))
        self.assertNotIn(b'\tpon\t15,4\r\n',decode(result))

    def test_second_application_does_not_change_output(self):
        original = (ROOT/'jpn-pc98/CJ_SC14C.DAG').read_bytes()
        fixed,_ = apply_runtime_fixes('CJ_SC14C.DAG',original)
        self.assertEqual(apply_runtime_fixes('CJ_SC14C.DAG',fixed),(fixed,[]))

    def test_unrelated_scene_is_untouched(self):
        original = (ROOT/'jpn-pc98/CJ_SC01A.DAG').read_bytes()
        self.assertEqual(apply_runtime_fixes('CJ_SC01A.DAG',original),(original,[]))

    def test_unknown_context_is_rejected(self):
        with self.assertRaisesRegex(ValueError,'context changed'):
            apply_runtime_fixes('CJ_SC14C.DAG',b'unknown')

    def test_ending_gap_preserves_file_length_and_other_bytes(self):
        original = (ROOT/'jpn-pc98/CJ_SC15C.DAG').read_bytes()
        result,fixes = apply_runtime_fixes('CJ_SC15C.DAG',original)
        self.assertEqual(len(result),len(original))
        self.assertEqual(sum(a!=b for a,b in zip(result,original)),2)
        self.assertEqual(len(fixes),1)
        self.assertNotIn(b'\\n\\n\r\n\\M12,13;',decode(result))
        self.assertIn(b'\\n  \r\n\\M12,13;',decode(result))
        self.assertEqual(apply_runtime_fixes('CJ_SC15C.DAG',result),(result,[]))


if __name__=='__main__':unittest.main()
