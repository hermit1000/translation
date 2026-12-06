"""Winning1 명사 사전의 바이트 정보를 갱신하고 kor를 *_kor.json에 적용한다.

코드폴더에서 ``python -m gspecific.winning1.apply_noun_dictionary``로 실행한다.
인수를 생략하면 C:/work_han/workspace3에 적용한다. ``--dry-run``은 변경 내용을
검사하고 건수만 출력한다. 사전의 kor 표기는 변환하지 않고 그대로 복사한다.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from module.font_table import FontTable


DEFAULT_WORKSPACE = Path("C:/work_han/workspace3")
DICTIONARIES = ("farm_labels", "horse_names", "person_names", "place_names", "race_names")
ADDRESS_LINE = re.compile(
    r'^(?P<head>[ \t]*"(?P<address>[0-9A-F]+=[0-9A-F]+)"[ \t]*:[ \t]*)'
    r'"(?:[^"\\]|\\.)*"(?P<tail>,?[ \t]*(?:\r?\n)?)$'
)
CUSTOM_WORD = re.compile(r"\{([^{}]+)\}")


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def fields(dictionary_name: str, entry: dict, address: str):
    if dictionary_name == "person_names":
        for field in entry["fields"].values():
            yield field["address"], field
    else:
        yield address, entry


def render_dictionary(path: Path, dictionary: dict) -> bytes | None:
    original = path.read_bytes()
    text = original.decode("utf-8")
    indent = len(re.search(r'(?m)^([ \t]+)"', text).group(1))
    newline = "\r\n" if b"\r\n" in original else "\n"
    trailing_newline = text.endswith(("\r\n", "\n"))
    rendered = json.dumps(dictionary, ensure_ascii=False, indent=indent).replace("\n", newline)
    if trailing_newline:
        rendered += newline
    data = rendered.encode("utf-8")
    return data if data != original else None


def plan(workspace: Path) -> tuple[dict[Path, dict[str, str]], dict[Path, bytes], Counter]:
    script_dir = workspace / "script-pc98"
    noun_dir = workspace / "pc98_noun_dictionary"
    custom_words = read_json(script_dir / "custom_word.json")
    updates: dict[Path, dict[str, str]] = defaultdict(dict)
    dictionary_updates: dict[Path, bytes] = {}
    counts = Counter()
    jpn_cache = {}
    kor_cache = {}

    for dictionary_name in DICTIONARIES:
        dictionary_path = noun_dir / f"{dictionary_name}.json"
        dictionary = read_json(dictionary_path)
        for source, entries in dictionary.items():
            jpn_path = script_dir / f"{source}_jpn.json"
            kor_path = script_dir / f"{source}_kor.json"
            if jpn_path not in jpn_cache:
                jpn_cache[jpn_path] = read_json(jpn_path)
                kor_cache[kor_path] = read_json(kor_path)
            jpn_script = jpn_cache[jpn_path]
            kor_script = kor_cache[kor_path]

            for address, entry in entries.items():
                for field_address, field in fields(dictionary_name, entry, address):
                    label = f"{dictionary_name}: {source} {field_address}"
                    if jpn_script.get(field_address) != field["jpn"]:
                        raise ValueError(f"원문 불일치: {label}")
                    start, end = (int(part, 16) for part in field_address.split("="))
                    if end - start + 1 != field["capacity_bytes"]:
                        raise ValueError(f"주소 용량 불일치: {label}")
                    if field_address not in kor_script:
                        raise ValueError(f"한국어 대본 주소 없음: {label}")

                    missing = set(CUSTOM_WORD.findall(field["kor_candidate"])) - custom_words.keys()
                    if missing:
                        raise ValueError(f"후보 custom_word 누락 {sorted(missing)}: {label}")
                    candidate_bytes = FontTable.check_length_from_sentence(None, field["kor_candidate"], custom_words)
                    status = "fits" if candidate_bytes <= field["capacity_bytes"] else "overflow"
                    if field["candidate_bytes"] != candidate_bytes or field["status"] != status:
                        field["candidate_bytes"] = candidate_bytes
                        field["status"] = status
                        counts["metadata_changed"] += 1

                    value = field["kor"]
                    if value is None:
                        counts["null_skipped"] += 1
                        continue
                    missing = set(CUSTOM_WORD.findall(value)) - custom_words.keys()
                    if missing:
                        raise ValueError(f"custom_word 누락 {sorted(missing)}: {label}")
                    if FontTable.check_length_from_sentence(None, value, custom_words) != field["capacity_bytes"]:
                        raise ValueError(f"한국어 바이트 길이 불일치: {label}")
                    previous = updates[kor_path].get(field_address)
                    if previous is not None and previous != value:
                        raise ValueError(f"사전 간 번역 충돌: {label}")
                    updates[kor_path][field_address] = value
                    counts["eligible"] += 1
                    if kor_script[field_address] == value:
                        counts["already_equal"] += 1
                    else:
                        counts["changed"] += 1
                if dictionary_name == "person_names":
                    status = "fits" if all(field["status"] == "fits" for field in entry["fields"].values()) else "overflow"
                    if entry["status"] != status:
                        entry["status"] = status
                        counts["metadata_changed"] += 1
        data = render_dictionary(dictionary_path, dictionary)
        if data is not None:
            dictionary_updates[dictionary_path] = data
    return updates, dictionary_updates, counts


def render_updates(path: Path, values: dict[str, str]) -> bytes | None:
    original = path.read_bytes()
    lines = original.decode("utf-8").splitlines(keepends=True)
    found = set()
    for index, line in enumerate(lines):
        match = ADDRESS_LINE.fullmatch(line)
        if match is None:
            continue
        address = match.group("address")
        if address in values:
            lines[index] = match.group("head") + json.dumps(values[address], ensure_ascii=False) + match.group("tail")
            found.add(address)
    if found != values.keys():
        raise ValueError(f"대본 줄을 찾지 못함: {path}: {sorted(values.keys() - found)}")
    rendered = "".join(lines).encode("utf-8")
    return rendered if rendered != original else None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    updates, dictionary_updates, counts = plan(args.workspace)
    rendered = {path: data for path, values in updates.items() if (data := render_updates(path, values)) is not None}
    if not args.dry_run:
        for path, data in dictionary_updates.items():
            path.write_bytes(data)
        for path, data in rendered.items():
            path.write_bytes(data)
    action = "적용 예정" if args.dry_run else "적용 완료"
    print(f"{action}: {counts['changed']}개 주소, {len(rendered)}개 파일")
    print(f"이미 일치: {counts['already_equal']}개, null 건너뜀: {counts['null_skipped']}개")
    print(f"사전 바이트/상태 {action}: {counts['metadata_changed']}개 필드, {len(dictionary_updates)}개 파일")
    for path in dictionary_updates:
        print(path.relative_to(args.workspace))
    for path in rendered:
        print(path.relative_to(args.workspace))


if __name__ == "__main__":
    main()
