"""Validate and encode Gatchaman lang JSON into kor-pc98 DAT files."""
import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from module.font_table import FontTable
from gspecific.gatchaman.lang_encoding import rebuild
from gspecific.gatchaman.prepare_scripts import DEFAULT_WORKSPACE, json_bytes


CODE_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_FONT = CODE_ROOT / 'font_table/font_table-kor-jin.json'


def load_font(workspace, font_path=DEFAULT_FONT, encoding='font-table'):
    if encoding == 'cp932':
        return None
    return FontTable(font_path, custom_char_path=workspace / 'script-pc98/custom_char.json')


def read_resource(workspace, path):
    name = path.name.removesuffix('_lang.json').removesuffix('_pages.json')
    info = json.loads(path.with_name(name + '_info.json').read_text(encoding='utf-8-sig'))
    lang = json.loads(path.read_text(encoding='utf-8-sig'))
    raw = (workspace / 'jpn-pc98' / name).read_bytes()
    if lang.get('format') == 'gaccha-dialogue-pages-v2':
        from gspecific.gatchaman.page_storage import unpack
        lang, _ = unpack(raw, lang)
    return name, raw, info, lang


def prepare_outputs(workspace, font):
    from gspecific.gatchaman.page_storage import scenario_paths
    paths = scenario_paths(workspace)
    if not paths:
        raise ValueError('No *_lang.json documents found')
    outputs = []
    for path in paths:
        name, raw, info, lang = read_resource(workspace, path)
        try:
            untranslated = deepcopy(lang)
            for entry in untranslated['entries']:
                entry['translation'] = ''
            if rebuild(name, raw, info, untranslated, font)[0] != raw:
                raise ValueError('Untranslated reconstruction failed')
            pages_path = path.with_name(name + '_pages.json')
            pages = json.loads(pages_path.read_text(encoding='utf-8-sig')) if pages_path.exists() else None
            output, report = rebuild(name, raw, info, lang, font, dialogue_pages=pages)
        except (ValueError, UnicodeError) as error:
            raise ValueError(f'{path.name}: {error}') from error
        report['source_roundtrip'] = True
        outputs.append((name, output, report))
    return outputs


def write_workspace(workspace, font_path=DEFAULT_FONT, *, encoding='font-table', check_only=False,
                    sync_runtime=True):
    font = load_font(workspace, font_path, encoding)
    outputs = prepare_outputs(workspace, font)
    # Validate every document and source before replacing any game file.
    for name, _, report in outputs:
        if hashlib.sha256((workspace / 'jpn-pc98' / name).read_bytes()).hexdigest() != report['source_sha256']:
            raise ValueError(f'Source binary changed: {name}')
    from gspecific.gatchaman.save_compat import plan_save_updates, apply_save_updates
    save_updates, save_warnings = plan_save_updates(workspace, outputs) if sync_runtime else ([], [])
    saved = copied = 0
    runtime = workspace / 'kor-pc98-dosbox-x'
    if not check_only:
        for name, data, report in outputs:
            target = workspace / 'kor-pc98' / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            if target.read_bytes() != data:
                raise ValueError(f'Saved binary differs: {target}')
            report['saved_verified'] = True
            saved += 1
            if sync_runtime:
                runtime.mkdir(parents=True, exist_ok=True)
                target = runtime / name
                target.write_bytes(data)
                if target.read_bytes() != data:
                    raise ValueError(f'Runtime copy differs: {target}')
                copied += 1
    if not check_only and sync_runtime:
        apply_save_updates(save_updates)
    for warning in save_warnings:
        print(f'Warning: {warning}')
    report = dict(save_pc_updates=[record for _, _, _, record in save_updates], save_warnings=save_warnings, format='gaccha-lang-write-v1', encoding=encoding,
                  font_table=str(font_path) if font is not None else None,
                  font_sha256=hashlib.sha256(font_path.read_bytes()).hexdigest() if font is not None else None,
                  check_only=check_only, files=len(outputs), written=saved, runtime_copied=copied,
                  entries=sum(r['entries'] for _, _, r in outputs),
                  translated=sum(r['translated'] for _, _, r in outputs),
                  results=[r for _, _, r in outputs],
                  limitation='Font codes and DAT structure verified; Hangul font loading/display is not patched or emulator-tested.')
    path = workspace / 'reverse/gaccha/lang_write_validation.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(json_bytes(report))
    for item in report['results']:
        for warning in item['warnings']:
            print(f'Warning: {item["file"]}: {warning}')
    print(f'Validated {len(outputs)} files; wrote {saved}; runtime copies {copied}; '
          f'translated {report["translated"]}/{report["entries"]}')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument('--font-table', type=Path, default=DEFAULT_FONT)
    parser.add_argument('--encoding', choices=('font-table', 'cp932'), default='font-table')
    parser.add_argument('--check-only', action='store_true')
    parser.add_argument('--no-sync-runtime', action='store_true')
    args = parser.parse_args()
    write_workspace(args.workspace.resolve(), args.font_table.resolve(), encoding=args.encoding,
                    check_only=args.check_only, sync_runtime=not args.no_sync_runtime)


if __name__ == '__main__':
    main()
