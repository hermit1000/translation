"""Encode HD/CD lang JSON, validate it, then sync verified runtime archives."""

import argparse
from copy import deepcopy
import json
from pathlib import Path
import shutil

from PIL import Image

from module.font_image import return_img_roi
from gspecific.raidy.lang_encoding import GlyphEncoder, rebuild, validate_documents
from gspecific.raidy.text_rules import (normalize_punctuation, normalize_menu_labels,
                                        normalize_fragment_spacing, normalize_item_descriptions,
                                        normalize_dialogue_indent)
from gspecific.raidy.scripts import DEFAULT_WORKSPACE, sha256, write_json


CODE_ROOT = Path(__file__).resolve().parents[2]


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def check_font_bitmap(path, required):
    if not path.is_file():
        raise FileNotFoundError(f"Missing matching Korean font bitmap: {path}")
    with Image.open(path) as image:
        if image.size != (2048, 2048):
            raise ValueError("Expected a 2048x2048 Anex86 font bitmap")
        blank = []
        for code, character in required.items():
            if character == "_":
                continue
            y0, y1, x0, x1 = return_img_roi(code)
            if x1 > image.width or y1 > image.height:
                raise ValueError(f"Glyph outside font bitmap: {code}")
            low, high = image.crop((x0, y0, x1, y1)).convert("L").getextrema()
            if low == high:
                blank.append(dict(code=code, character=character))
        if blank:
            raise ValueError(f"Font bitmap contains blank required glyphs: {blank[:12]}")
    return dict(path=str(path), sha256=sha256(path.read_bytes()),
                checked_glyphs=len(required), blank_glyphs=0)


def build_edition(workspace, edition, font_path, *, voice_text=True, voice_audio_fix=True,
                  lang_document=None, message_document=None):
    suffix = "-cd" if edition == "cd" else ""
    name = "ZSD" if edition == "cd" else "ZSD00"
    executable_name = "ZVA21.EXE" if edition == "cd" else "ZVA.EXE"
    source = workspace / f"jpn-pc98{suffix}"
    scripts = workspace / f"script-pc98{suffix}"
    original = (source / name).read_bytes()
    executable = (source / executable_name).read_bytes()
    info = load_json(scripts / f"{name}_info.json")
    lang_path = scripts / f"{name}_lang.json"
    lang_bytes = lang_path.read_bytes()
    lang = deepcopy(lang_document) if lang_document is not None else load_json(lang_path)
    validate_documents(original, executable, info, lang, edition)
    custom = scripts / "custom_char.json"
    encoder = GlyphEncoder(font_path, custom if custom.exists() else None)
    normalized, punctuation = normalize_punctuation(lang, encoder)
    normalized, menu_edits = normalize_menu_labels(normalized)
    normalized, fragment_edits = normalize_fragment_spacing(normalized, info, original)
    normalized, item_edits = normalize_item_descriptions(normalized)
    layout_lang, indent_edits = normalize_dialogue_indent(normalized, info, original, executable)
    untranslated = deepcopy(lang)
    for entry in untranslated["entries"]:
        entry["translation"] = ""
    roundtrip, _ = rebuild(original, executable, info, untranslated, encoder, voice_text=False)
    if roundtrip != original:
        raise ValueError("Untranslated archive round-trip failed")
    output, report = rebuild(original, executable, info, layout_lang, encoder, voice_text=voice_text)
    from gspecific.raidy.exe_messages import load_documents, rebuild as rebuild_messages
    message_info, message_lang, message_documents = load_documents(
        workspace, executable, edition, executable_name, lang_document=message_document)
    kept_messages = deepcopy(message_lang)
    for entry in kept_messages["entries"]:
        entry["translation"] = ""
    if rebuild_messages(executable, message_info, kept_messages, encoder)[0] != executable:
        raise ValueError("Untranslated executable-message round-trip failed")
    localized_executable, message_changes = rebuild_messages(executable, message_info, message_lang, encoder)
    executable_output, fifo_patch = localized_executable, None
    if edition == "cd" and voice_audio_fix:
        from gspecific.raidy.cd.voice_audio import patch_voice_fifo
        executable_output, fifo_patch = patch_voice_fifo(localized_executable)
    report.update(source_sha256=sha256(original), source_roundtrip=True,
                  executable_unchanged=executable_output == executable, source_executable_unchanged=True,
                  source_executable_sha256=sha256(executable),
                  output_executable_sha256=sha256(executable_output), voice_fifo_patch=fifo_patch,
                  embedded_messages=message_changes, embedded_message_source_roundtrip=True,
                  font_table=str(font_path),
                  font_table_sha256=sha256(font_path.read_bytes()),
                  punctuation_json_edits=punctuation, encoding_aliases=encoder.aliases,
                  menu_json_edits=menu_edits,
                  fragment_spacing_json_edits=fragment_edits,
                  item_description_json_edits=item_edits,
                  dialogue_indent_encoding_edits=indent_edits,
                  required_glyphs=encoder.required, voice_text_enabled=edition == "cd" and voice_text)
    return dict(edition=edition, suffix=suffix, name=name, source=source / name,
                original=original, output=output, lang_path=lang_path,
                executable_name=executable_name, executable_original=executable,
                executable_localized=localized_executable, message_documents=message_documents,
                executable_output=executable_output,
                lang_bytes=lang_bytes, normalized=normalized, layout_lang=layout_lang, report=report)


def write_workspace(workspace, editions, font_path, *, check_only=False,
                    sync_runtime=True, voice_text=True, font_bitmap=None, voice_audio_fix=True):
    builds = [build_edition(workspace, edition, font_path, voice_text=voice_text, voice_audio_fix=voice_audio_fix)
              for edition in editions]
    required = {}
    for build in builds:
        required.update(build["report"]["required_glyphs"])
        runtime = workspace / f"kor-pc98-dosbox-x{build['suffix']}"
        if sync_runtime and not check_only and not runtime.is_dir():
            raise FileNotFoundError(f"Missing runtime directory: {runtime}")
    font_destination = workspace / "ThinDungGeunMo.bmp"
    font_source = font_bitmap or (font_destination if font_destination.exists()
                                  else workspace.parent / "ThinDungGeunMo.bmp")
    font_report = check_font_bitmap(font_source, required)
    # All requested editions have passed validation before writing any archive.
    if not check_only and font_source.resolve() != font_destination.resolve():
        if font_destination.exists() and font_destination.read_bytes() != font_source.read_bytes():
            raise ValueError("Refusing to replace a different workspace font bitmap")
        shutil.copy2(font_source, font_destination)
        if font_destination.read_bytes() != font_source.read_bytes():
            raise ValueError("Copied font bitmap verification failed")
    for build in builds:
        suffix = build["suffix"]
        report = build["report"]
        report.update(check_only=check_only, written=False, runtime_copied=False,
                      font_bitmap=font_report, workspace_font=str(font_destination))
        if not check_only:
            target = workspace / f"kor-pc98{suffix}" / build["name"]
            target.parent.mkdir(parents=True, exist_ok=True)
            if (report["punctuation_json_edits"] or report["menu_json_edits"] or
                    report["fragment_spacing_json_edits"] or
                    report["item_description_json_edits"]):
                backup = workspace / ".tmp" / "raidy-encode" / build["edition"] / f"{build['name']}_lang.{sha256(build['lang_bytes'])[:12]}.json"
                backup.parent.mkdir(parents=True, exist_ok=True)
                if not backup.exists():
                    backup.write_bytes(build["lang_bytes"])
                write_json(build["lang_path"], build["normalized"])
                report["translation_backup"] = str(backup)
            target.write_bytes(build["output"])
            if target.read_bytes() != build["output"]:
                raise ValueError("Saved archive verification failed")
            report["written"] = True
            for path, document in build["message_documents"]:
                if not path.exists():
                    write_json(path, document)
            executable_target = target.parent / build["executable_name"]
            executable_target.write_bytes(build["executable_output"])
            if executable_target.read_bytes() != build["executable_output"]:
                raise ValueError("Saved executable verification failed")
            if sync_runtime:
                runtime = workspace / f"kor-pc98-dosbox-x{suffix}" / build["name"]
                runtime.write_bytes(build["output"])
                if runtime.read_bytes() != build["output"]:
                    raise ValueError("Runtime copy verification failed")
                report["runtime_copied"] = True
                executable_runtime = runtime.parent / build["executable_name"]
                executable_runtime.write_bytes(build["executable_output"])
                if executable_runtime.read_bytes() != build["executable_output"]:
                    raise ValueError("Runtime executable verification failed")
        if build["source"].read_bytes() != build["original"]:
            raise ValueError("Source archive changed")
        if (build["source"].parent / build["executable_name"]).read_bytes() != build["executable_original"]:
            raise ValueError("Source executable changed")
        write_json(workspace / "reverse" / "raidy" / build["edition"] / "lang_write_validation.json", report)
        print(f"{build['edition']}: {report['translated']}/{report['entries']} translated; "
              f"{report['voice_caption_branches']} voice captions; wrote={report['written']}; "
              f"runtime={report['runtime_copied']}")
    return builds


def main(default_edition="both"):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument("--edition", choices=("hd", "cd", "both"), default=default_edition)
    parser.add_argument("--font-table", type=Path, default=CODE_ROOT / "font_table/font_table-kor-jin.json")
    parser.add_argument("--font-bitmap", type=Path)
    parser.add_argument("--check-only", action="store_true")
    parser.add_argument("--sync-runtime", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--voice-text", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--voice-audio-fix", action=argparse.BooleanOptionalAction, default=True)
    args = parser.parse_args()
    editions = ("hd", "cd") if args.edition == "both" else (args.edition,)
    write_workspace(args.workspace.resolve(), editions, args.font_table.resolve(),
                    check_only=args.check_only, sync_runtime=args.sync_runtime,
                    voice_text=args.voice_text,
                    voice_audio_fix=args.voice_audio_fix,
                    font_bitmap=args.font_bitmap.resolve() if args.font_bitmap else None)


if __name__ == "__main__":
    main()
