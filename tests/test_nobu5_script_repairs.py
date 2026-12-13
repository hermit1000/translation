import pytest

from gspecific.nobu5.apply_pk_coverage import fill_main_text
from gspecific.nobu5.common import ROOT, register_raw_patch, write_script_documents
from gspecific.nobu5.records import (
    SN_REGION_COUNT,
    SN_REGION_END,
    SN_REGION_START,
    SN_REGION_STRIDE,
    extract_region_records,
)
from gspecific.nobu5.text_regions import VERIFIED_MAIN_UI
from module.font_table import FontTable


@pytest.fixture
def main_text():
    source = bytearray(0x5C151)
    for start, end, expected, _ in VERIFIED_MAIN_UI:
        source[start:end] = expected.encode("cp932")
    tables = {}
    for lang, name in (("jpn", "font_table-jpn.json"), ("kor", "font_table-kor-jin.json")):
        table = FontTable(ROOT / "font_table" / name)
        table.set_custom_char({"00": "␀", "0000": "␀", "0A": "␂", "1B": "␊", "20": "_"})
        tables[lang] = table
    words = {"jpn": {}, "kor": {"은-는": "B4C2B4C2"}}
    return bytes(source), tables, words


def test_reviewed_text_repair_is_repeatable_and_preserves_edits(main_text):
    source, tables, words = main_text
    jpn, kor, changes = fill_main_text(source, {}, {}, tables, words)
    assert len(changes) == 4
    # A valid user edit of equal byte length must survive future repairs.
    kor["5BC8C=5BC8F"] = "전투"
    next_jpn, next_kor, changes = fill_main_text(source, jpn, kor, tables, words)
    assert changes == []
    assert (next_jpn, next_kor) == (jpn, kor)


def test_reviewed_text_repair_rejects_missing_terminator_without_mutation(main_text):
    source, tables, words = main_text
    source = bytearray(source)
    source[VERIFIED_MAIN_UI[-1][1]] = 1
    jpn, kor = {}, {}
    with pytest.raises(ValueError, match="terminator"):
        fill_main_text(source, jpn, kor, tables, words)
    assert jpn == kor == {}


def test_reviewed_text_repair_rejects_overlapping_entries(main_text):
    source, tables, words = main_text
    with pytest.raises(ValueError, match="overlaps"):
        fill_main_text(source, {"59526=5952A": "0x:0000000000"}, {}, tables, words)


def test_raw_patch_rejects_partial_overlap_without_changing_document():
    doc = {"00010=00013": "0x:01020304# original"}
    with pytest.raises(ValueError, match="Overlapping patch"):
        register_raw_patch(doc, 0x12, b"\x90\x90", "overlap")
    assert doc == {"00010=00013": "0x:01020304# original"}


def test_script_batch_detects_concurrent_edit_before_any_write(tmp_path):
    a, b = tmp_path / "a.json", tmp_path / "b.json"
    a.write_bytes(b"{}")
    b.write_bytes(b"{}")
    originals = {a: a.read_bytes(), b: b.read_bytes()}
    b.write_bytes(b'{"edited":true}')
    with pytest.raises(ValueError, match="Concurrent file edit"):
        write_script_documents({a: {"new": 1}, b: {}}, tmp_path, "test", originals=originals)
    assert a.read_bytes() == b"{}"
    assert b.read_bytes() == b'{"edited":true}'
    assert not (tmp_path / "backup").exists()


def test_castle_extraction_includes_first_seven_and_last_record():
    data = bytearray(SN_REGION_END)
    for index in range(SN_REGION_COUNT):
        start = SN_REGION_START + index * SN_REGION_STRIDE + 6
        data[start : start + 2] = "原".encode("cp932")
    entries = extract_region_records(bytes(data))
    assert len(entries) == 173
    for index in [0, 6, 7, 172]:
        start = SN_REGION_START + index * SN_REGION_STRIDE + 6
        assert entries[f"{start:05X}={start + 1:05X}"] == "原"
