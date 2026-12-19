"""Audit the common EXE writer without changing kor-pc98 or emulator files."""
import argparse
import hashlib
import json
from pathlib import Path

from module.font_table import FontTable
from module.script import Script
from gspecific.votoms.prepare_exe_scripts import CODE_ROOT
from gspecific.votoms.prepare_scripts import DEFAULT_WORKSPACE, write_json


def inspect_characters(text, font):
    issues = []
    single = False
    for char in text:
        if char == '|' and not single:
            single = True
            continue
        code = font.get_code_ascii(char) if single else font.get_code(char)
        reason = None
        if code is None:
            reason = 'not in destination font table'
        elif single and char not in ['･', '¥'] and 0xA3 < int(code, 16) < 0xF0:
            reason = 'single-byte kana rejected by common writer'
        elif not single and char != '@' and font.is_japanese(char):
            reason = 'Japanese kana rejected by common writer'
        if reason:
            item = dict(character=('|' if single else '') + char, reason=reason)
            if item not in issues:
                issues.append(item)
        single = False
    return issues


def verify(workspace):
    scripts = workspace / 'script-pc98'
    custom = scripts / 'custom_char.json'
    src_font = FontTable(CODE_ROOT / 'font_table/font_table-jpn.json', custom_char_path=custom)
    dst_font = FontTable(CODE_ROOT / 'font_table/font_table-kor-jin.json', custom_char_path=custom)
    reports = []
    destination = workspace / 'reverse/votoms/write_verification'
    destination.mkdir(parents=True, exist_ok=True)
    for translated in sorted(scripts.glob('*.EXE_kor.json')):
        name = translated.name.removesuffix('_kor.json')
        original = translated.with_name(name + '_jpn.json')
        source = workspace / 'jpn-pc98' / name
        raw = source.read_bytes()
        source_script = Script(str(original))
        target_script = Script(str(translated))
        if set(source_script.script) != set(target_script.script):
            raise ValueError(f'Source/translation addresses differ: {name}')
        if source_script.validate_with_binary(src_font, binary_data=bytearray(raw)):
            raise ValueError(f'Source JSON differs from executable: {name}')
        mask = bytearray(len(raw))
        skipped = []
        individual_count = 0
        for key, content in target_script.script.items():
            start, end = (int(v, 16) for v in key.split('='))
            if not 0 <= start <= end < len(raw) or any(mask[start:end + 1]):
                raise ValueError(f'Invalid or overlapping address: {name}:{key}')
            encoded_length = len(bytes.fromhex(content.hex_codes)) if content.is_hex else dst_font.check_length_from_sentence(content.text)
            if encoded_length != end - start + 1:
                raise ValueError(f'Wrong translated length: {name}:{key}')
            mask[start:end + 1] = b'\x01' * (end - start + 1)
            single_script = Script()
            single_script.script = {key: content}
            one_output, one_count = single_script.write_script(bytearray(raw), dst_font)
            individual_count += one_count
            if one_count:
                codes = [content.hex_codes] if content.is_hex else dst_font.get_codes(content.text)
                if None in codes or one_output[start:end + 1] != bytes.fromhex(''.join(codes)):
                    raise ValueError(f'Actual write bytes differ from font encoding: {name}:{key}')
            else:
                if one_output != raw:
                    raise ValueError(f'Skipped sentence changed data: {name}:{key}')
                skipped.append(dict(address=key, text=content.text,
                                    issues=inspect_characters(content.text, dst_font)))
        output, count = target_script.write_script(bytearray(raw), dst_font)
        if count != individual_count or len(output) != len(raw):
            raise ValueError(f'Writer count/size mismatch: {name}')
        if any(a != b and not mask[i] for i, (a, b) in enumerate(zip(raw, output))):
            raise ValueError(f'Writer modified bytes outside selected ranges: {name}')
        existing = workspace / 'kor-pc98' / name
        record = dict(file=name, entries=len(target_script.script), written=count,
                      skipped=len(skipped), skipped_entries=skipped,
                      source_size=len(raw), output_size=len(output),
                      source_json_matches_binary=True, all_address_lengths_match=True,
                      outside_ranges_unchanged=True,
                      source_sha256=hashlib.sha256(raw).hexdigest(),
                      output_sha256=hashlib.sha256(output).hexdigest(),
                      existing_output_matches=existing.read_bytes() == output if existing.exists() else None)
        path = destination / name
        if path.exists() and path.read_bytes() != output:
            raise ValueError(f'Existing verification output differs: {path}')
        path.write_bytes(output)
        reports.append(record)
        print(f'{name}: {count}/{len(target_script.script)} written, {len(skipped)} skipped; existing output matches: {record["existing_output_matches"]}')
    lang_files = list(scripts.glob('*_lang.json'))
    lang_entries = sum(len(json.loads(p.read_text(encoding='utf-8'))['entries']) for p in lang_files)
    report = dict(files=reports, lang_files=len(lang_files), lang_entries=lang_entries,
                  common_writer_accepts_lang=False,
                  lang_writer_exists=(CODE_ROOT / 'gspecific/votoms/write_scripts.py').exists(),
                  destination_font='font_table-kor-jin.json + script-pc98/custom_char.json',
                  note='Byte-write verification only; Votoms Hangul font mapping/rendering and runtime display have not been verified')
    write_json(workspace / 'reverse/votoms/write_verification.json', report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, default=DEFAULT_WORKSPACE)
    args = parser.parse_args()
    verify(args.workspace.resolve())


if __name__ == '__main__':
    main()
