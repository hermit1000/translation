import pytest

from gspecific.nobu5.text_regions import MAIN_NAMES_END, ascii_syntax_ok, main_names, scenario_women


def test_scenario_princess_names_are_not_omitted_after_castle_table():
    data = bytearray(0x710C)
    data[0x6AA6:0x6AA8] = "市".encode("cp932")
    assert scenario_women(data) == {"06AA6=06AA7": "市"}


def test_scenario_princess_reserved_terminator_is_protected():
    data = bytearray(0x710C)
    data[0x6AAE] = 1
    with pytest.raises(ValueError, match="Invalid scenario princess record"):
        scenario_women(data)


def test_castle_name_does_not_include_preceding_record_fields():
    data = bytearray(MAIN_NAMES_END)
    data[0x57F0C:0x57F12] = b"\x2d\x3e" + "玉縄".encode("cp932")
    entries = main_names(bytes(data))
    assert entries == {"57F0E=57F11": "玉縄"}


def test_person_table_rejects_wrong_layout():
    data = bytearray(MAIN_NAMES_END)
    data[0x52452 + 0x0A] = 1
    with pytest.raises(ValueError, match="Invalid person record"):
        main_names(bytes(data))


@pytest.mark.parametrize("text", ["|-|>玉縄", "|(|Cどの城に退却しますか", "|D雲塩音芽"])
def test_pointer_prefix_is_not_text_syntax(text):
    assert not ascii_syntax_ok(text)


@pytest.mark.parametrize("text", [
    "|␊|C|7|␁|␊|*|␊|=|_|_ディスクエラー",
    "|␊|=|8|A|%|s軍の勝利",
    "|␂キャンセル：右クリック|(|E|S|C|)",
    "|%|2|0|s家|_朝廷参内の図",
])
def test_real_controls_and_format_arguments_are_preserved(text):
    assert ascii_syntax_ok(text)
