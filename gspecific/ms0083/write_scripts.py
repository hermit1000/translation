"""Validate/rebuild bounded variable-length TP translations."""

import argparse
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from gspecific.ms0083.common import CODE_ROOT, DEFAULT_WORKSPACE, read_json, write_json, write_outputs
from gspecific.ms0083.dialogue import rebuild


def text_encoder(encoding, font_path, workspace):
    if encoding == "cp932":
        return lambda text: text.encode("cp932")
    from module.font_table import FontTable

    font = FontTable(font_path, custom_char_path=workspace / "script-pc98/custom_char.json")

    def encode(text):
        output = bytearray()
        for char in text:
            if 32 <= ord(char) < 127:
                output.append(ord(char))
                continue
            code = font.get_code(char)
            if code is None:
                raise ValueError(f"Unmapped font character: {char!r}")
            pair = bytes.fromhex(code)
            if len(pair) != 2 or not (0x81 <= pair[0] <= 0x9F or 0xE0 <= pair[0] <= 0xEF):
                raise ValueError(f"Character is not a valid Shift-JIS lead pair: {char!r}")
            if pair[1] < 0x40 or pair[1] == 0x7F or pair[1] > 0xFC:
                raise ValueError(f"Invalid Shift-JIS trail byte: {char!r}")
            output.extend(pair)
        return bytes(output)

    return encode


def rebuild_document(workspace, path, document, encoder=None):
    """Validate one language document against its paired info and original TP."""
    source_name = path.name.removesuffix("_lang.json")
    name = "TALK/" + source_name
    source = (workspace / "jpn-pc98" / name).read_bytes()
    info = read_json(path.with_name(source_name + "_info.json"))
    raw, details = rebuild(name, source, info, document, encoder)
    return raw, dict(file=name, **details)


def write_scripts(workspace, check_only=False, encoding="kor-jin", font_path=None):
    paths = sorted((workspace / "script-pc98/TALK").glob("*.TP_lang.json"))
    if not paths:
        raise ValueError("No script-pc98/TALK/*.TP_lang.json files found")
    outputs, reports = [], []
    encoder = None
    for path in paths:
        lang = read_json(path)
        if any(entry.get("translation") not in ("", "@keep") for entry in lang["entries"]):
            if encoder is None:
                encoder = text_encoder(
                    encoding, font_path or CODE_ROOT / "font_table/font_table-kor-jin.json", workspace
                )
        raw, details = rebuild_document(workspace, path, lang, encoder)
        outputs.append((details["file"], raw))
        reports.append(details)
    copied = 0
    if not check_only:
        copied = write_outputs(workspace, outputs)
    write_json(workspace / "reverse/ms0083/lang_validation.json", reports)
    return dict(
        files=len(paths),
        wrote=0 if check_only else len(outputs),
        runtime_copied=copied,
        translated=sum(row["translated"] for row in reports),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument("--check-only", action="store_true")
    parser.add_argument("--encoding", choices=("kor-jin", "cp932"), default="kor-jin")
    parser.add_argument("--font-table", type=Path)
    args = parser.parse_args()
    print(write_scripts(args.workspace.resolve(), args.check_only, args.encoding, args.font_table))


if __name__ == "__main__":
    main()
