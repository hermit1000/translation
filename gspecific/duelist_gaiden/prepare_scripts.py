"""Extract Gaiden variable text and fixed EXE fields; preserve existing translations."""

import argparse
from pathlib import Path
import hashlib, json, struct
from module.font_table import FontTable
from gspecific.duelist_gaiden.acmp import decode as decode_acmp
from gspecific.fq.fq3.unpack_main import unpack

CODE_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_WORKSPACE = Path(r"C:\work_han\workspace11")
CHARACTERS = ("CHIZURU", "REIKA", "KIRIKO", "MAI", "ELZA", "GOLD", "TAKEGAMI", "MIYUKI", "RYUHOU", "EMILY")


def executable_layout(source_root):
    if (source_root / "DGA.EXE").exists():
        source = (source_root / "DGA.EXE").read_bytes()
        data, _ = unpack(source)
        return "DGA.EXE", source, data, 0x1A370
    source = (source_root / "DG.EXE").read_bytes()
    return "DG.EXE", source, source, 0xB0F0


def resource_names(source_root):
    if not (source_root / "DGA.EXE").exists():
        return ("MSG.BIN", "DEMO.TXL", "STAFF.TXT", "README.DOC")
    # Some existing archives were extracted with Windows CP949 filenames.
    expected = "README\u03b1.DOC"
    manual = expected if (source_root / expected).exists() else expected.encode("cp932").decode("cp949")
    if not (source_root / manual).exists():
        raise ValueError("Alpha manual README-alpha.DOC was not found")
    return ("MSG.BIN", "DEMO.TXL", "STAFF.TXT", manual)


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((json.dumps(obj, ensure_ascii=False, indent=2) + "\n").replace("\n", "\r\n").encode("utf-8"))


def create_documents(source_root, source_font):
    SRC = source_root
    font = FontTable(source_font)
    docs = {}
    audit = {}
    exe_name, exe_source, exe_data, base = executable_layout(SRC)
    alpha = exe_name == "DGA.EXE"

    def resource(name, entries, records, **extra):
        data = (SRC / name).read_bytes()
        docs[name + "_lang.json"] = {
            "format": "duellist-gaiden-lang-v1",
            "source_info": name + "_info.json",
            "entries": entries,
        }
        docs[name + "_info.json"] = {
            "format": "duellist-gaiden-info-v1",
            "source": name,
            "encoding": "cp932",
            "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "end_convention": "exclusive",
            "entries": records,
            **extra,
        }
        decoded = decode_acmp(data)
        if decoded != data:
            docs[name + "_info.json"].update(compression="ACMP", decoded_size=len(decoded))
        audit[name] = {"editable_entries": len(entries), "source_bytes": len(data), "roundtrip": True}

    def entry(ident, text, kind, **extra):
        return dict(id=ident, kind=kind, original=text, translation="", **extra)

    data = decode_acmp((SRC / "MSG.BIN").read_bytes())
    entries = []
    records = []
    rebuilt = bytearray()
    pos = 0
    slot = 0
    while pos < len(data):
        end = data.index(0, pos)
        raw = data[pos:end]
        text = raw.decode("cp932")
        if not (text.encode("cp932") == raw):
            raise ValueError('prepare_scripts.py:83: validation failed')
        ident = f"dialogue:{slot:05d}"
        editable = bool(raw) and (not alpha or slot % 4 < 2)
        if editable:
            context = dict(group=slot // 16, pair_in_group=(slot % 16) // 2, line_in_pair=slot % 2)
            if alpha:
                winner, loser, field = slot // 40, (slot % 40) // 4, slot % 4
                context = dict(group=winner, pair_in_group=loser, line_in_pair=field,
                    winner=CHARACTERS[winner], loser=CHARACTERS[loser],
                    role="victory" if field == 0 else "defeat")
            entries.append(
                entry(ident, text, "dialogue", **context)
            )
        records.append(
            dict(
                id=ident if editable else None,
                slot=slot,
                start=pos,
                end=end,
                original_hex=raw.hex(),
                terminator_hex="00",
                preserve_empty=not bool(raw),
            )
        )
        if alpha:
            records[-1]["field"] = ("victory", "defeat", "victory_voice", "defeat_voice")[slot % 4]
            if not editable:
                if not text.lower().endswith(".a16"):
                    raise ValueError(f"Expected an immutable voice filename in slot {slot}")
        rebuilt.extend(raw + b"\0")
        slot += 1
        pos = end + 1
    expected_slots = 400 if alpha else 112
    if not (rebuilt == data and slot == expected_slots):
        raise ValueError('prepare_scripts.py:116: validation failed')
    resource(
        "MSG.BIN", entries, records, storage="sequential-nul-slots", slot_count=expected_slots,
        group_count=10 if alpha else 7, slots_per_group=40 if alpha else 16
    )
    # DEMO archive directory uses paragraph units for both offsets and lengths.
    data = (SRC / "DEMO.TXL").read_bytes()
    entries = []
    records = []
    rebuilt = bytearray(data)
    for table in range(0, 512, 16):
        name = data[table : table + 12].split(b"\0")[0]
        if not name:
            continue
        name = name.decode("ascii")
        off, size = struct.unpack_from("<HH", data, table + 12)
        start = off * 16
        stop = start + size * 16
        eof = data.index(0x1A, start, stop)
        raw = data[start:eof]
        text = raw.decode("cp932")
        if not (text.encode("cp932") == raw):
            raise ValueError('prepare_scripts.py:137: validation failed')
        ident = "profile:" + name
        entries.append(entry(ident, text, "profile", member=name))
        records.append(
            dict(
                id=ident,
                member=name,
                start=start,
                end=eof,
                allocated_end=stop,
                table_offset=table,
                offset_field=table + 12,
                size_field=table + 14,
                unit_bytes=16,
                original_hex=raw.hex(),
                terminator_hex="1a",
                padding_hex=data[eof + 1 : stop].hex(),
            )
        )
        rebuilt[start:eof] = text.encode("cp932")
    if not (rebuilt == data):
        raise ValueError('prepare_scripts.py:157: validation failed')
    resource(
        "DEMO.TXL",
        entries,
        records,
        storage="paragraph-archive",
        directory_size=512,
        entry_size=16,
        font="DGFONT.BIN",
        renderer="8x16-one-byte",
        controls={"09": "tab", "0d": "carriage-return", "0a": "line-feed", "1a": "end"},
    )
    # Preserve structural page delimiters outside translation entries.
    for name, sep, eof in [("STAFF.TXT", b".", b"/"), (resource_names(SRC)[-1], b"\x0c", b"\x1a")]:
        data = (SRC / name).read_bytes()
        terminal = data.index(eof)
        parts = data[:terminal].split(sep)
        entries = []
        records = []
        pos = 0
        rebuilt = bytearray()
        for i, raw in enumerate(parts):
            text = raw.decode("cp932")
            if not (text.encode("cp932") == raw):
                raise ValueError('prepare_scripts.py:180: validation failed')
            ident = f"page:{i:05d}"
            if raw:
                entries.append(entry(ident, text, "credits" if name == "STAFF.TXT" else "manual"))
            records.append(
                dict(
                    id=ident if raw else None,
                    start=pos,
                    end=pos + len(raw),
                    original_hex=raw.hex(),
                    following_separator_hex=sep.hex() if i < len(parts) - 1 else "",
                )
            )
            rebuilt.extend(text.encode("cp932"))
            if i < len(parts) - 1:
                rebuilt.extend(sep)
            pos += len(raw) + (i < len(parts) - 1) * len(sep)
        rebuilt.extend(data[terminal:])
        if not (rebuilt == data):
            raise ValueError('prepare_scripts.py:198: validation failed')
        resource(
            name,
            entries,
            records,
            storage="delimited-pages",
            page_separator_hex=sep.hex(),
            terminal_offset=terminal,
            suffix_hex=data[terminal:].hex(),
        )
    # Fixed EXE table records: four main menus have 6-byte coordinate records;
    # option values have 4-byte coordinate records. Keep these and NULs outside spans.
    data = exe_data
    spans = {}
    tables = [
        (0xB5A3, 4, 6),
        (0xB60D, 4, 6),
        (0xB691, 8, 6),
        (0xB787, 8, 6),
        (0xB83D, 3, 4),
        (0xB88C, 2, 4),
        (0xB8C0, 3, 4),
        (0xB8FF, 4, 4),
        (0xB965, 2, 4),
        (0xB99B, 2, 4),
        (0xB9D7, 2, 4),
    ]
    if alpha:
        tables = [(0x1A98D, 3, 6), (0x1A9EE, 4, 6), (0x1AA72, 3, 6),
                  (0x1AAE1, 11, 6), (0x1ABFC, 10, 6), (0x1ACDA, 3, 4),
                  (0x1AD29, 2, 4), (0x1AD5D, 9, 4), (0x1ADD2, 4, 4),
                  (0x1AE38, 2, 4), (0x1AE6E, 2, 4), (0x1AEAA, 2, 4), (0x1AEE0, 2, 4)]
    for table, count, skip in tables:
        if not (data[table] == count and data[table + 2 : table + 4] == bytes.fromhex("8f8c" if alpha else "8e86")):
            raise ValueError('prepare_scripts.py:231: validation failed')
        for i in range(count):
            pointer = struct.unpack_from("<H", data, table + 6 + i * 2)[0]
            start = base + pointer + skip
            end = data.index(0, start)
            spans[start] = (end, "menu", table)
    for start in ((base + 18, base + 27, base + 31) if alpha else (base + 10, base + 19, base + 23)):
        spans[start] = (data.index(0, start), "continue", None)
    # System message starts are established from the preceding analysis. Split CRLF
    # into fixed spans so raw control bytes never become ordinary font characters.
    system_starts = (0xB2E9, 0xB338, 0xB387, 0xB3D6, 0xB437, 0xB49A, 0xB501)
    if alpha:
        system_starts = (0x1A56D, 0x1A5C0, 0x1A613, 0x1A666, 0x1A6B9, 0x1A70E,
                         0x1A763, 0x1A7A8, 0x1A809, 0x1A86C, 0x1A8D3, 0x1A94E)
    for start in system_starts:
        end = data.index(0, start)
        pos = start
        for raw in data[start:end].split(b"\r\n"):
            if raw:
                spans[pos] = (pos + len(raw), "system", None)
            pos += len(raw) + 2
    if alpha:
        spans[0x1A3E0] = (0x1A3EC, "filename", None)
    jpn = {}
    fixed = []
    rebuilt = bytearray(data)
    previous = 0
    for start, (end, kind, table) in sorted(spans.items()):
        if not (previous <= start < end):
            raise ValueError('prepare_scripts.py:259: validation failed')
        previous = end
        raw = data[start:end]
        parts = []
        pos = 0
        while pos < len(raw):
            lead = raw[pos]
            size = 2 if 0x81 <= lead <= 0x9F or 0xE0 <= lead <= 0xEF else 1
            code = raw[pos : pos + size].hex().upper()
            ch = font.get_char(code) if size == 2 else font.get_char_ascii(code)
            if not (ch is not None and ch not in "|#{}" and all(ord(c) >= 32 for c in ch)):
                raise ValueError('prepare_scripts.py:269: validation failed')
            parts.append(ch if size == 2 else "|" + ch)
            pos += size
        text = raw.decode("cp932") if kind == "filename" else "".join(parts)
        back = text.encode("cp932") if kind == "filename" else bytes.fromhex("".join(font.get_codes(text)))
        if not (back == raw):
            raise ValueError('prepare_scripts.py:274: validation failed')
        key = f"{start:05X}={end - 1:05X}"
        jpn[key] = text
        rebuilt[start:end] = back
        fixed.append(
            dict(
                address=key,
                start=start,
                end=end,
                exact_bytes=end - start,
                kind=kind,
                table_offset=table,
                original=raw.decode("cp932"),
                original_hex=raw.hex(),
            )
        )
    if not (rebuilt == data):
        raise ValueError('prepare_scripts.py:290: validation failed')
    docs[exe_name + "_jpn.json"] = jpn
    docs[exe_name + "_kor.json"] = dict(jpn)
    if alpha:
        docs[exe_name + "_kor.json"]["1A3E0=1A3EB"] = "readme_a.doc"
    docs[exe_name + "_info.json"] = {
        "format": "duellist-gaiden-fixed-info-v1",
        "source": exe_name,
        "size": len(exe_source),
        "sha256": hashlib.sha256(exe_source).hexdigest(),
        "address_end": "inclusive-in-jpn-kor-keys",
        "font_table": "font_table/font_table-jpn.json",
        "halfwidth_marker": "|",
        "entries": fixed,
    }
    if alpha:
        docs[exe_name + "_info.json"].update(compression="EXEPACK", address_space="unpacked_exe",
            unpacked_size=len(data), data_base=base)
    audit[exe_name] = {"fixed_entries": len(jpn), "unchanged_bytes_exact": True}
    return docs, audit


def prepare_workspace(workspace, source_font):
    docs, audit = create_documents(workspace / "jpn-pc98", source_font)
    scripts = workspace / "script-pc98"
    # Fixed strings need only address-keyed jpn/kor files, no EXE info sidecar.
    exe_name = executable_layout(workspace / "jpn-pc98")[0]
    docs.pop(exe_name + "_info.json")
    for name, obj in docs.items():
        path = scripts / name
        if not path.exists():
            continue
        old = json.loads(path.read_text(encoding="utf-8-sig"))
        if name.endswith("_lang.json"):
            old = dict(old, entries=[dict(e, translation="") for e in old["entries"]])
        elif name.endswith("_kor.json"):
            if old.keys() != obj.keys():
                raise ValueError(f"Existing address keys differ: {path}")
            continue
        if old != obj:
            raise ValueError(f"Existing source metadata differs: {path}")
    for name, obj in docs.items():
        if not (scripts / name).exists():
            write_json(scripts / name, obj)
    write_json(workspace / "reverse/duelist_gaiden/script_extraction_validation.json", audit)
    return audit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument("--source-font-table", type=Path, default=CODE_ROOT / "font_table/font_table-jpn.json")
    args = parser.parse_args()
    print(prepare_workspace(args.workspace.resolve(), args.source_font_table.resolve()))


if __name__ == "__main__":
    main()
