"""Fixed-size system/save messages embedded in the two Raidy executables."""

from copy import deepcopy
import json
import re

from gspecific.raidy.scripts import sha256


MESSAGES = [
    ("ドライブＡに", "드라이브Ａ에", 2, [(4, "Ａ")]),
    ("０をいれてマウスボタンをクリックしてください。", "０을 넣고 마우스 버튼을 눌러 주세요.", 1, [(0, "０")]),
    ("をいれてマウスボタンをクリックしてください。", "을 넣고 마우스 버튼을 눌러 주세요.", 1, []),
    ("ディスクが書き込み禁止になっています。", "디스크가 쓰기 금지 상태입니다.", 1, []),
    ("セーブが終了しました。", "저장했습니다.", 1, []),
    ("システムディスク", "시스템 디스크", 1, []),
    ("データディスク", "데이터 디스크", 1, []),
]


def create_documents(executable, edition):
    entries, records = [], []
    for original, translation, count, protected in MESSAGES:
        raw = original.encode("cp932")
        matches = list(re.finditer(re.escape(b"\xFF" + raw + b"\0"), executable))
        if len(matches) != count:
            raise ValueError(f"Unexpected embedded message occurrences: {original}")
        for match in matches:
            start = match.start() + 1
            entry_id = f"system:{start:05X}"
            entries.append(dict(id=entry_id, kind="system", original=original,
                                translation=translation, limits=dict(exact_bytes=len(raw))))
            records.append(dict(id=entry_id, start=start, end=start + len(raw),
                                original_hex=raw.hex(), terminator_hex="00",
                                protected=[dict(position=pos, character=char,
                                                original_hex=char.encode("cp932").hex()) for pos, char in protected]))
    entries.sort(key=lambda e: e["id"])
    records.sort(key=lambda r: r["start"])
    info = dict(format="raidy-exe-info-v1", edition=edition,
                source_sha256=sha256(executable), entries=records)
    lang = dict(format="raidy-exe-lang-v1", edition=edition, entries=entries)
    return info, lang


def load_documents(workspace, executable, edition, executable_name, *, lang_document=None):
    suffix = "-cd" if edition == "cd" else ""
    folder = workspace / f"script-pc98{suffix}"
    expected_info, defaults = create_documents(executable, edition)
    info_path = folder / f"{executable_name}_info.json"
    lang_path = folder / f"{executable_name}_lang.json"
    info = json.loads(info_path.read_text(encoding="utf-8-sig")) if info_path.exists() else expected_info
    lang = (deepcopy(lang_document) if lang_document is not None else
            json.loads(lang_path.read_text(encoding="utf-8-sig")) if lang_path.exists() else defaults)
    if info != expected_info:
        raise ValueError("Embedded-message info does not match source EXE")
    probe, expected = deepcopy(lang), deepcopy(defaults)
    for document in (probe, expected):
        for entry in document["entries"]:
            if not isinstance(entry.get("translation"), str):
                raise ValueError("Embedded-message translation must be a string")
            entry["translation"] = ""
    if probe != expected:
        raise ValueError("Embedded-message IDs, originals or limits changed")
    return info, lang, [(info_path, info), (lang_path, lang)]


def rebuild(executable, info, lang, encoder):
    output = bytearray(executable)
    entries = {e["id"]: e for e in lang["entries"]}
    changes = []
    for record in info["entries"]:
        start, end = record["start"], record["end"]
        if executable[start:end].hex() != record["original_hex"] or executable[end] != 0:
            raise ValueError("Embedded-message bytes changed")
        entry = entries[record["id"]]
        if entry["translation"] in ("", "@keep"):
            continue
        payload = encoder.encode(entry["translation"])
        if len(payload) > end - start:
            raise ValueError(f"Embedded message exceeds {end - start} bytes: {entry['id']}")
        for protected in record["protected"]:
            at = protected["position"] * 2
            if payload[at:at + 2].hex() != protected["original_hex"]:
                raise ValueError(f"Dynamic drive/disk glyph moved: {entry['id']}")
        payload += encoder.glyph(" ") * ((end - start - len(payload)) // 2)
        if len(payload) != end - start:
            raise ValueError("Embedded-message padding size differs")
        output[start:end] = payload
        changes.append(dict(id=entry["id"], original=entry["original"], translation=entry["translation"],
                            start=start, exact_bytes=end - start, encoded_hex=payload.hex()))
    allowed = {pos for r in info["entries"] for pos in range(r["start"], r["end"])}
    if len(output) != len(executable) or any(a != b and pos not in allowed for pos, (a, b) in enumerate(zip(executable, output))):
        raise ValueError("Executable bytes outside system messages changed")
    return bytes(output), changes
