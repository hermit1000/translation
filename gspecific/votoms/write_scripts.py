"""Validate and write Votoms DAT/TX lang translations; verify saved bytes."""
import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path

from module.font_table import FontTable
from gspecific.votoms.lang_encoding import rebuild
from gspecific.votoms.prepare_exe_scripts import CODE_ROOT
from gspecific.votoms.prepare_scripts import DEFAULT_WORKSPACE, write_json


def prepare_outputs(workspace, font_path):
    script_root = workspace / 'script-pc98'
    font = FontTable(font_path, custom_char_path=script_root / 'custom_char.json')
    paths = sorted(script_root.glob('*_lang.json'))
    if not paths:
        raise ValueError('No Votoms lang files found')
    outputs = []
    for number, path in enumerate(paths, 1):
        document = json.loads(path.read_text(encoding='utf-8'))
        name = path.name.removesuffix('_lang.json')
        if document.get('source_info') != name + '_info.json' or Path(name).name != name:
            raise ValueError(f'Invalid source_info: {path.name}')
        info = json.loads(path.with_name(document['source_info']).read_text(encoding='utf-8'))
        if info.get('source') != name:
            raise ValueError(f'Info source differs: {path.name}')
        raw = (workspace / 'jpn-pc98' / name).read_bytes()
        try:
            # Original preservation is independently tested for every file.
            untranslated = deepcopy(document)
            for entry in untranslated['entries']:
                entry['translation'] = ''
            if rebuild(raw, info, untranslated, font)[0] != raw:
                raise ValueError('Untranslated source round-trip failed')
            output, report = rebuild(raw, info, document, font)
        except ValueError as error:
            raise ValueError(f'{path.name}: {error}') from error
        report['source_roundtrip'] = True
        outputs.append((name, output, report))
        if number % 50 == 0 or number == len(paths):
            print(f'Validated {number}/{len(paths)} lang files', flush=True)
    return outputs


def write_workspace(workspace, font_path, *, check_only=False, sync_runtime=True):
    outputs = prepare_outputs(workspace, font_path)
    runtime = workspace / 'kor-pc98-dosbox-x'
    protected = {}
    for root in [workspace / 'kor-pc98', runtime]:
        if root.is_dir():
            for path in root.glob('*.EXE'):
                protected[path] = hashlib.sha256(path.read_bytes()).hexdigest()
    saved = runtime_saved = 0
    if not check_only:
        # All resources have passed before any game file is replaced.
        for name, data, report in outputs:
            path = workspace / 'kor-pc98' / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            if path.read_bytes() != data:
                raise ValueError(f'Saved binary verification failed: {path}')
            if hashlib.sha256((workspace / 'jpn-pc98' / name).read_bytes()).hexdigest() != report['source_sha256']:
                raise ValueError(f'Original binary changed: {name}')
            report['saved_verified'] = True
            saved += 1
            if sync_runtime and runtime.is_dir():
                target = runtime / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
                if target.read_bytes() != data:
                    raise ValueError(f'Runtime copy verification failed: {target}')
                runtime_saved += 1
    for path, digest in protected.items():
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f'Unrelated executable changed: {path}')
    report = dict(font_table=str(font_path), font_sha256=hashlib.sha256(font_path.read_bytes()).hexdigest(),
                  check_only=check_only, files=len(outputs), written=saved, runtime_copied=runtime_saved,
                  entries=sum(item[2]['entries'] for item in outputs),
                  translated=sum(item[2]['translated'] for item in outputs),
                  results=[item[2] for item in outputs],
                  limitation='Binary encoding verified; Votoms Hangul font rendering is not patched or runtime-tested')
    path = workspace / 'reverse/votoms/lang_write_validation.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    write_json(path, report)
    print(f'Validated {len(outputs)} files; wrote {saved}; runtime copies {runtime_saved}; translated {report["translated"]}/{report["entries"]}')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument('--font-table', type=Path, default=CODE_ROOT / 'font_table/font_table-kor-jin.json')
    parser.add_argument('--check-only', action='store_true')
    parser.add_argument('--no-sync-runtime', action='store_true')
    args = parser.parse_args()
    write_workspace(args.workspace.resolve(), args.font_table.resolve(),
                    check_only=args.check_only, sync_runtime=not args.no_sync_runtime)


if __name__ == '__main__':
    main()
