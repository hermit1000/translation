"""Insert translated CHRINT/VISUAL dialogue and PROFILE into GENMU II BB1.NSX."""
import argparse
import json
import os
import shutil
import struct
from pathlib import Path

from gspecific.genmu.extract_assets import members
from gspecific.genmu.nsx import rebuild
from gspecific.genmu.encode_dialogue import FONT_TABLE
from gspecific.genmu2.text_layout import format_dialogue, validate_profile_names

ALIASES = {"·": "・", "／": "/"}


def question_text(text, columns=42):
    """Drop spaces at wrapped question-line starts (21 full-width glyphs)."""
    output = []
    column = 0
    for char in text:
        if char in "\r\n":
            output.append(char)
            column = 0
            continue
        width = 1 if ord(char) < 128 else 2
        if column + width > columns:
            column = 0
        if column == 0 and char in " \u3000\t":
            continue
        output.append(char)
        column += width
    return "".join(output)


def entry_text(entry, member=None):
    text = entry.get("translation", "")
    return question_text(text) if entry.get("role") == "question" else format_dialogue(text, member)


def encode(text, codes):
    result = bytearray()
    for char in text:
        if ord(char) < 128:
            result.extend(char.encode("ascii"))
        else:
            mapped = ALIASES.get(char, char)
            if mapped not in codes:
                raise ValueError(f"Character absent from font table: {char!r}")
            result.extend(codes[mapped])
    return bytes(result)


def main_for_workspace(workspace, check=False, font_table=FONT_TABLE):
    codes = {char: bytes.fromhex(code) for code, char in json.loads(
        font_table.read_text(encoding="utf-8")).items()}
    source_path = workspace / "jpn-pc98/BB1.NSX"
    source = source_path.read_bytes()
    original = members(source_path)
    replacements = {}
    names = ["CHRINT.DEF", "VISUAL.DEF", "PROFILE.DEF"]
    names += [f"QUIZ{i}.DAT" for i in range(1, 6)]
    names += ["SPQUIZ1.DAT", "SPQUIZ3.DAT"]
    for name in names:
        base, raw = original[name]
        document = json.loads((workspace / "script-pc98" / f"BB1.NSX__{name}_lang.json").read_text(encoding="utf-8"))
        if any((document.get("format") != "genmu2-nsx-lang-v1",
                document.get("archive") != "BB1.NSX", document.get("member") != name,
                document.get("offset") != base, document.get("size") != len(raw))):
            raise ValueError(f"Document/source mismatch: {name}")
        if name == "PROFILE.DEF":
            validate_profile_names(document)
        chunks = []
        cursor = 0
        shifts = []
        total_shift = 0
        for entry in sorted(document["entries"], key=lambda e: e["offset"]):
            start, size = entry["offset"], entry["size"]
            if start < cursor or start + size > len(raw):
                raise ValueError(f"Invalid span: {name}:{entry['id']}")
            if raw[start:start + size] != entry["original"].encode("cp932"):
                raise ValueError(f"Original text changed: {name}:{entry['id']}")
            chunks.append(raw[cursor:start])
            translated = entry_text(entry, name)
            if translated:
                if "\x00" in translated:
                    raise ValueError(f"NUL in translation: {name}:{entry['id']}")
                encoded = encode(translated, codes)
                chunks.append(encoded)
                total_shift += len(encoded) - size
            else:
                chunks.append(raw[start:start + size])
            cursor = start + size
            shifts.append((cursor, total_shift))
        chunks.append(raw[cursor:])
        rebuilt = bytearray(b"".join(chunks))
        if name.endswith(".DAT"):
            count = struct.unpack_from("<H", raw)[0]
            for index in range(count):
                old_offset = struct.unpack_from("<I", raw, 2 + index * 4)[0]
                delta = 0
                for boundary, shift in shifts:
                    if boundary <= old_offset:
                        delta = shift
                    else:
                        break
                struct.pack_into("<I", rebuilt, 2 + index * 4, old_offset + delta)
                new_offset = old_offset + delta
                first = next(e for e in document["entries"] if e["question"] == index)
                text_start = new_offset + int(name.startswith("SP"))
                translated_first = entry_text(first)
                expected = encode(translated_first, codes) if translated_first else first["original"].encode("cp932")
                if rebuilt[text_start:text_start + len(expected) + 1] != expected + b"\0":
                    raise ValueError(f"Quiz offset verification failed: {name}:{index}")
        replacements[name] = bytes(rebuilt)
        print(f"{name}: {len(document['entries'])} verified entries")
    output = rebuild(source, replacements)
    if check:
        print(f"Validated output ({len(output)} bytes); no file written")
        return output
    destination = workspace / "kor-pc98/BB1.NSX"
    destination.parent.mkdir(parents=True, exist_ok=True)
    temp = destination.with_suffix(".NSX.tmp")
    temp.write_bytes(output)
    if any(members(temp)[name][1] != content for name, content in replacements.items()):
        raise ValueError("Rebuilt archive verification failed")
    os.replace(temp, destination)
    print(f"Wrote {destination}")
    dosbox = workspace / "kor-pc98-dosbox-x/BB1.NSX"
    if dosbox.parent.is_dir():
        shutil.copyfile(destination, dosbox)
        if dosbox.read_bytes() != output:
            raise ValueError("DOSBox copy verification failed")
        print(f"Copied {dosbox}")
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=Path.cwd())
    parser.add_argument("--font-table", type=Path, default=FONT_TABLE)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    main_for_workspace(args.workspace, args.check, args.font_table)


if __name__ == "__main__":
    main()
