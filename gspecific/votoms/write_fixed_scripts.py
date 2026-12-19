"""Validate and apply Votoms fixed-address EXE and name-table translations."""
import argparse
import hashlib
from pathlib import Path

from module.font_table import FontTable
from module.script import Script
from gspecific.votoms.prepare_exe_scripts import CODE_ROOT
from gspecific.votoms.prepare_fixed_scripts import TABLES, name_fields
from gspecific.votoms.prepare_scripts import DEFAULT_WORKSPACE, write_json
from gspecific.votoms.verify_writes import inspect_characters


def prepare_outputs(workspace):
    root = workspace / 'script-pc98'
    custom = root / 'custom_char.json'
    jpn = FontTable(CODE_ROOT / 'font_table/font_table-jpn.json', custom_char_path=custom)
    kor = FontTable(CODE_ROOT / 'font_table/font_table-kor-jin.json', custom_char_path=custom)
    pending = []
    for path in sorted(root.glob('*_kor.json')):
        name = path.name.removesuffix('_kor.json')
        if name != 'NAME.TBL' and name not in TABLES and not name.endswith(('.EXE', '.P')):
            continue
        source = workspace / 'jpn-pc98' / name
        raw = source.read_bytes()
        original = Script(str(path.with_name(name + '_jpn.json')))
        translated = Script(str(path))
        if set(original.script) != set(translated.script):
            raise ValueError(f'Address sets differ: {name}')
        if original.validate_with_binary(jpn, binary_data=bytearray(raw)):
            raise ValueError(f'Original JSON does not match source: {name}')
        mask = bytearray(len(raw))
        names = []
        fields = name_fields(source) if name == 'NAME.TBL' or name in TABLES or name.endswith('.P') else None
        expected_fields = {f'{a:05X}={a + width - 1:05X}' for a, width in fields} if fields else None
        if expected_fields is not None and set(translated.script) != expected_fields:
            raise ValueError(f'Name field addresses differ: {name}')
        for key, content in translated.script.items():
            start, end = (int(v, 16) for v in key.split('='))
            if not 0 <= start <= end < len(raw) or any(mask[start:end + 1]):
                raise ValueError(f'Invalid/overlapping range: {name}:{key}')
            if content.is_hex:
                encoded = bytes.fromhex(content.hex_codes)
            else:
                if kor.check_length_from_sentence(content.text) != end - start + 1:
                    raise ValueError(f'Length differs: {name}:{key}')
                issues = inspect_characters(content.text, kor)
                if issues:
                    raise ValueError(f'Unwritable characters: {name}:{key}: {issues}')
                codes = kor.get_codes(content.text)
                if None in codes:
                    raise ValueError(f'Unknown code: {name}:{key}')
                encoded = bytes.fromhex(''.join(codes))
            if len(encoded) != end - start + 1:
                raise ValueError(f'Encoded size differs: {name}:{key}')
            names.append((start, end + 1, encoded))
            mask[start:end + 1] = b'\x01' * (end - start + 1)
        output, count = translated.write_script(bytearray(raw), kor)
        if count != len(translated.script) or len(output) != len(raw):
            raise ValueError(f'Partial write or changed size: {name}: {count}/{len(translated.script)}')
        for start, end, expected in names:
            if output[start:end] != expected:
                raise ValueError(f'Written bytes differ: {name}:{start:X}')
        if any(a != b and not mask[i] for i, (a, b) in enumerate(zip(raw, output))):
            raise ValueError(f'Non-text data changed: {name}')
        pending.append((name, bytes(output), dict(
            file=name, entries=count, source_bytes=len(raw), output_bytes=len(output),
            source_sha256=hashlib.sha256(raw).hexdigest(), output_sha256=hashlib.sha256(output).hexdigest(),
            source_match=True, lengths_match=True, non_text_bytes_unchanged=True, all_entries_written=True)))
    if not pending:
        raise ValueError('No fixed-address scripts found')
    return pending


def write_workspace(workspace, *, check_only=False, sync_runtime=True):
    pending = prepare_outputs(workspace)
    copied = 0
    if not check_only:
        for name, data, report in pending:
            destinations = [workspace / 'kor-pc98' / name]
            runtime = workspace / 'kor-pc98-dosbox-x'
            if sync_runtime and runtime.is_dir():
                destinations.append(runtime / name)
            for target in destinations:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
                if target.read_bytes() != data:
                    raise ValueError(f'Saved file differs: {target}')
            copied += len(destinations) - 1
            report['saved_verified'] = True
            if hashlib.sha256((workspace / 'jpn-pc98' / name).read_bytes()).hexdigest() != report['source_sha256']:
                raise ValueError(f'Original file changed: {name}')
    report = dict(files=len(pending), entries=sum(r['entries'] for _, _, r in pending),
                  written=0 if check_only else len(pending), runtime_copied=copied,
                  files_report=[r for _, _, r in pending],
                  excluded=['save files DATA0~DATA5', 'disk ID files', 'preset development notes after offset 0x2B8',
                            'image text', 'name-entry character grid'])
    path = workspace / 'reverse/votoms/fixed_write_validation.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    write_json(path, report)
    print(f'Validated {len(pending)} files, {report["entries"]} entries; wrote {report["written"]}; runtime copied {copied}')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument('--check-only', action='store_true')
    parser.add_argument('--no-sync-runtime', action='store_true')
    args = parser.parse_args()
    write_workspace(args.workspace.resolve(), check_only=args.check_only,
                    sync_runtime=not args.no_sync_runtime)


if __name__ == '__main__':
    main()
