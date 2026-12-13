"""Copy verified MAIN princess translations into the three XOR scenario scripts.

Writes JSON only. Game binaries are left for the normal translation build.
"""

import argparse
import json
import shutil
from datetime import datetime
from pathlib import Path

from gspecific.nobu5.common import DEFAULT_WORKSPACE, ROOT
from gspecific.nobu5.common import save_json as save
from gspecific.nobu5.text_codec import encode_words
from module.font_table import FontTable
from write_script_auto import load_custom_words


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    args = parser.parse_args()
    w = args.workspace
    s = w / "script-pc98"
    root = ROOT
    tables = {
        lang: FontTable(root / "font_table" / filename, s / "custom_char.json")
        for lang, filename in [("jpn", "font_table-jpn.json"), ("kor", "font_table-kor-jin.json")]
    }
    words = {lang: load_custom_words(s, lang) for lang in tables}
    main_docs = {lang: json.loads((s / f"MAIN.EXE_{lang}.json").read_text("utf-8")) for lang in tables}
    source_main = (w / "jpn-pc98/MAIN.EXE").read_bytes()
    pending = {}
    changes = []
    for n in range(1, 4):
        data = bytes(v ^ 0xB4 for v in (w / f"jpn-pc98/SN{n}.NB5").read_bytes())
        docs = {lang: json.loads((s / f"SN{n}.NB5_{lang}.json").read_text("utf-8")) for lang in tables}
        for lang in tables:
            assert docs[lang].get("encoding") == "xor:0xB4"
        for i in range(12):
            main_start = 0x58418 + i * 14
            target = 0x6AA6 + i * 14
            assert data[target : target + 8] == source_main[main_start : main_start + 8]
            assert data[target + 8] == 0
            keys = [key for key in main_docs["jpn"] if "=" in key and int(key.split("=")[0], 16) == main_start]
            assert len(keys) == 1
            main_key = keys[0]
            length = int(main_key.split("=")[1], 16) - main_start + 1
            assert 0 < length <= 8
            key = f"{target:05X}={target + length - 1:05X}"
            for lang in tables:
                value = main_docs[lang][main_key]
                raw = encode_words(value, words[lang], tables[lang])
                assert len(raw) == length
                if lang == "jpn":
                    assert raw == data[target : target + length]
                # Replace a previous version only inside this bounded name field.
                for previous in list(docs[lang]):
                    if "=" not in previous:
                        continue
                    lo, hi = [int(x, 16) for x in previous.split("=")]
                    if target <= hi and lo < target + length:
                        assert lo == target and hi < target + 8, (key, previous)
                        del docs[lang][previous]
                docs[lang][key] = value
            changes.append(dict(file=f"SN{n}.NB5", address=key, jpn=docs["jpn"][key], kor=docs["kor"][key]))
        assert {key for key in docs["jpn"] if "=" in key} == {key for key in docs["kor"] if "=" in key}
        for lang, doc in docs.items():
            pending[s / f"SN{n}.NB5_{lang}.json"] = doc
    backup = w / "backup" / ("scenario_princess_names_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
    backup.mkdir(parents=True)
    for path, doc in pending.items():
        shutil.copy2(path, backup / path.name)
        save(
            path,
            dict(sorted(doc.items(), key=lambda item: (-1 if "=" not in item[0] else int(item[0].split("=")[0], 16)))),
        )
    save(w / "scenario_princess_names_report.json", dict(changes=changes, backup=str(backup), binaries_built=False))
    print(f"Updated {len(changes)} scenario princess names in 6 JSON files; no binaries built.")


if __name__ == "__main__":
    main()
