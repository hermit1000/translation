"""Restore annotated raw text using language-specific external-glyph word maps."""

import argparse
import hashlib
import shutil
from datetime import datetime
from pathlib import Path

from gspecific.nobu5.common import DEFAULT_WORKSPACE, ROOT
from gspecific.nobu5.common import load_json as load
from gspecific.nobu5.common import save_json as save
from gspecific.nobu5.text_codec import decode_words, encode_words
from module.content import Content
from module.font_table import FontTable


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    scripts = workspace / "script-pc98"
    maps = {lang: load(scripts / f"custom_word_ext_{lang}.json") for lang in ("jpn", "kor")}
    tables = {
        lang: FontTable(ROOT / "font_table" / filename, scripts / "custom_char.json")
        for lang, filename in (("jpn", "font_table-jpn.json"), ("kor", "font_table-kor-jin.json"))
    }
    documents, changes, skipped = {}, [], []
    for source_path in sorted(scripts.glob("*_jpn.json")):
        if source_path.name.startswith("custom_word"):
            continue
        source_document = load(source_path)
        target_path = source_path.with_name(source_path.name[:-9] + "_kor.json")
        target_document = load(target_path) if target_path.exists() else None
        for address, original in source_document.items():
            if "=" not in address or not isinstance(original, str):
                continue
            content = Content.parse(original)
            if not content.is_hex:
                continue
            raw = bytes.fromhex(content.hex_codes)
            try:
                restored, expanded, count, aliases = decode_words(raw, maps["jpn"], tables["jpn"])
            except ValueError:
                continue
            # This excludes executable patches even when their bytes happen to
            # contain an external-glyph code. Only exact text annotations qualify.
            if not count or expanded != (content.description or "").strip():
                continue
            lo, hi = (int(value, 16) for value in address.split("="))
            if len(raw) != hi - lo + 1 or encode_words(restored, maps["jpn"], tables["jpn"]) != raw:
                raise ValueError(f"Source round-trip mismatch: {source_path.name} {address}")
            documents.setdefault(source_path, source_document.copy())[address] = restored
            changes.append(
                dict(
                    file=source_path.name,
                    address=address,
                    before=original,
                    after=restored,
                    sha256=hashlib.sha256(raw).hexdigest(),
                    aliases=aliases,
                )
            )
            if target_document is None:
                continue
            target_original = target_document.get(address)
            if not isinstance(target_original, str) or not Content.parse(target_original).is_hex:
                continue  # preserve existing translated text
            target_raw = bytes.fromhex(Content.parse(target_original).hex_codes)
            try:
                target_restored, _, target_count, target_aliases = decode_words(target_raw, maps["kor"], tables["kor"])
                if not target_count or encode_words(target_restored, maps["kor"], tables["kor"]) != target_raw:
                    raise ValueError("Target round-trip mismatch")
                if len(target_raw) != hi - lo + 1:
                    raise ValueError("Target length mismatch")
            except (ValueError, TypeError) as error:
                skipped.append(dict(file=target_path.name, address=address, reason=str(error)))
                continue
            documents.setdefault(target_path, target_document.copy())[address] = target_restored
            changes.append(
                dict(
                    file=target_path.name,
                    address=address,
                    before=target_original,
                    after=target_restored,
                    sha256=hashlib.sha256(target_raw).hexdigest(),
                    aliases=target_aliases,
                )
            )
    backup = workspace / "backup" / ("ext_word_restore_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
    for path in documents:
        destination = backup / path.name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, destination)
    for path, document in documents.items():
        save(path, document)
    save(
        workspace / "ext_word_restore_report.json",
        dict(
            backup=str(backup),
            restored=len(changes),
            changed_files=len(documents),
            changes=changes,
            skipped=skipped,
            note="Exact annotation and byte round-trips required; executable patches and existing translations preserved.",
        ),
    )
    print(f"Restored {len(changes)} entries in {len(documents)} files; skipped targets: {len(skipped)}")


if __name__ == "__main__":
    main()
