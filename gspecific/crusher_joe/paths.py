"""Shared paths for Crusher Joe tools and isolated development copies."""
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parent
CODE_ROOT = PACKAGE_ROOT.parents[1]
if not (CODE_ROOT/'module/font_table.py').is_file():
    CODE_ROOT = Path(r'C:\work_han\translation')
DEFAULT_WORKSPACE = Path(r'C:\work_han\workspace1')
DEFAULT_FONT_TABLE = CODE_ROOT/'font_table/font_table-kor-jin.json'
DATA_DIR = PACKAGE_ROOT/'data'
