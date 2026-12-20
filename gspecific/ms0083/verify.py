"""Verify codecs against the source corpus and exercise CLIs in an isolated workspace."""

import argparse
from copy import deepcopy
import hashlib
from pathlib import Path
import random
import shutil
import struct
import tempfile

from PIL import Image

from .archives import cg_members, replace_cg
from .common import DEFAULT_WORKSPACE, read_json, write_json
from .decode_images import decode_images, images
from .dialogue import branch_indices, create_documents, operands, parse, rebuild
from .dlz import decode_dlz, encode_dlz
from .prepare_scripts import prepare
from .write_images import write_images
from .write_scripts import write_scripts
from .xle import decode_xle, encode_xle


def rejected(operation):
    try:
        operation()
    except ValueError:
        return
    raise AssertionError("Invalid input was accepted")


def verify(workspace):
    source = workspace / "jpn-pc98"
    hashes = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in source.rglob("*") if p.is_file()}
    if not hashes:
        raise ValueError("Empty source folder")
    report = dict(tp_files=0, text_entries=0, absolute_targets=0, dlz_blocks=0, xle_images=0, archives=0)
    for path in sorted((source / "TALK").glob("*.TP")):
        name = "TALK/" + path.name
        data = path.read_bytes()
        info, lang = create_documents(name, data)
        assert rebuild(name, data, info, lang)[0] == data
        translated = deepcopy(lang)
        for entry in translated["entries"]:
            if entry["kind"] == "text":
                entry["translation"] = "\u3000" + entry["original"]
        rebuilt, _ = rebuild(name, data, info, translated)
        old_records, new_records = parse(data), parse(rebuilt)
        mapping = {old[0]: new[0] for old, new in zip(old_records, new_records)}
        assert len(old_records) == len(new_records)
        for index, target in enumerate(struct.unpack_from("<256H", data, 8)):
            assert struct.unpack_from("<H", rebuilt, 8 + 2 * index)[0] == (mapping[target] if target else 0)
        for (offset, raw), (new_offset, new) in zip(old_records, new_records):
            assert mapping[offset] == new_offset
            if raw[0] == 0x1F:
                assert new[5:-1].decode("cp932") == "\u3000" + raw[5:-1].decode("cp932")
            if raw[0]:
                args, new_args = operands(raw), operands(new)
                for index in branch_indices(raw[0], len(args)):
                    arg = args[index]
                    if not arg["variable"] and arg["value"] >= 256:
                        assert new_args[index]["value"] == mapping[arg["value"]]
                        report["absolute_targets"] += 1
        bad = deepcopy(lang)
        bad["entries"][0]["original"] += "x"
        rejected(lambda: rebuild(name, data, info, bad))
        bad = deepcopy(lang)
        for entry in bad["entries"]:
            if entry["kind"] == "text":
                entry["translation"] = "Ａ" * 125
        rejected(lambda: rebuild(name, data, info, bad))
        report["tp_files"] += 1
        report["text_entries"] += len(lang["entries"])
    template = None
    for path in sorted(hashes):
        data = path.read_bytes()
        position = 0
        while True:
            offset = data.find(b"\x9d\x89dlz\0", position)
            if offset < 0:
                break
            size = int.from_bytes(data[offset + 6 : offset + 8], "little") + 13
            packed = data[offset : offset + size]
            raw, _ = decode_dlz(packed)
            assert decode_dlz(encode_dlz(raw, packed))[0] == raw
            template = packed
            report["dlz_blocks"] += 1
            position = offset + size
    if template is None:
        raise ValueError("No DLZ source blocks found")
    for raw in (b"", b"A", b"A" * 1000, bytes(range(256)) * 40, random.Random(7).randbytes(4096)):
        assert decode_dlz(encode_dlz(raw, template))[0] == raw
    rejected(lambda: decode_dlz(template[:-1]))
    for path in sorted((source / "CG").glob("*.PAC")):
        data = path.read_bytes()
        assert replace_cg(data, {}) == data
        for image in images(data):
            original = decode_xle(image["xle"])
            assert decode_xle(encode_xle(image["pixels"], image["xle"])) == original
            changed = bytes([image["pixels"][0] ^ 15]) + image["pixels"][1:]
            assert decode_xle(encode_xle(changed, image["xle"]))[2] == changed
            report["xle_images"] += 1
        report["archives"] += 1
    temporary_root = workspace / ".tmp"
    temporary_root.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="ms0083-verify-", dir=temporary_root) as directory:
        test = Path(directory)
        shutil.copytree(source, test / "jpn-pc98")
        prepared = prepare(test)
        assert prepared["entries"] == report["text_entries"]
        assert prepare(test)["created_documents"] == 0
        assert write_scripts(test, check_only=True)["wrote"] == 0
        assert not (test / "kor-pc98").exists()
        assert not (test / "kor-pc98-dosbox-x").exists()
        write_scripts(test)
        for path in (test / "kor-pc98/TALK").glob("*.TP"):
            assert path.read_bytes() == (source / "TALK" / path.name).read_bytes()
            assert path.read_bytes() == (test / "kor-pc98-dosbox-x/TALK" / path.name).read_bytes()
        lang_path = test / "script-pc98/TALK/TALK001.TP_lang.json"
        lang = read_json(lang_path)
        entry = next(e for e in lang["entries"] if e["kind"] == "text")
        entry["translation"] = "\u3000" + entry["original"]
        write_json(lang_path, lang)
        prepare(test)
        assert read_json(lang_path) == lang  # Extract again without erasing edits.
        write_scripts(test, encoding="cp932")
        assert (test / "kor-pc98/TALK/TALK001.TP").stat().st_size == (source / "TALK/TALK001.TP").stat().st_size + 2
        assert decode_images(test)["images"] == report["xle_images"]
        jpn_png = next((test / "image-pc98/CG/CG100.PAC").glob("*.jpn.png"))
        edited = jpn_png.with_name(jpn_png.name.replace(".jpn.png", ".kor.png"))
        with Image.open(jpn_png) as png:
            original_pixel = png.getpixel((0, 0))
            png.putpixel((0, 0), original_pixel ^ 15)
            png.save(edited)
        assert write_images(test, check_only=True)["wrote"] == 0
        assert not (test / "kor-pc98/CG").exists()
        assert not (test / "kor-pc98-dosbox-x/CG").exists()
        assert write_images(test)["images"] == 1
        assert (test / "kor-pc98/CG/CG100.PAC").read_bytes() == (test / "kor-pc98-dosbox-x/CG/CG100.PAC").read_bytes()
        old = list(cg_members((source / "CG/CG100.PAC").read_bytes()))
        new = list(cg_members((test / "kor-pc98/CG/CG100.PAC").read_bytes()))
        member_offset = int(jpn_png.name.split(".")[0], 16)
        for before, after in zip(old, new):
            if before["offset"] == member_offset:
                pixels = decode_xle(decode_dlz(after["data"])[0])[2]
                assert pixels[0] == original_pixel ^ 15
            else:
                assert before["data"] == after["data"]
        report["isolated_workflow"] = "passed"
    assert all(hashlib.sha256(path.read_bytes()).hexdigest() == value for path, value in hashes.items())
    report["source_hashes_unchanged"] = len(hashes)
    write_json(workspace / "reverse/ms0083/tool_verification.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    args = parser.parse_args()
    print(verify(args.workspace.resolve()), flush=True)


if __name__ == "__main__":
    main()
