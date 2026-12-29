"""Extract Raika NSX dialogue and verified E16 images."""

import argparse
import json
import re
from pathlib import Path

from gspecific.genmu.extract_assets import extract_image, members, write_json
from gspecific.raika.extract_exe_text import extract_exe_text
from gspecific.raika.decode_masks import extract_masks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, required=True)
    workspace = parser.parse_args().workspace
    dialogue_count = image_count = 0
    inventory = []
    for archive in ('RK1.NSX', 'RK2.NSX', 'RK3.NSX'):
        source = members(workspace / 'jpn-pc98' / archive)
        for name, (offset, data) in source.items():
            inventory.append({'archive': archive, 'member': name,
                              'offset': offset, 'size': len(data)})
            if name.endswith(('.DEF', '.MES')):
                entries = []
                for match in re.finditer(rb'\x22([^\x22]*)\x22', data):
                    raw = match.group(1)
                    original = raw.decode('cp932')
                    if original.encode('cp932') != raw:
                        raise ValueError(f'Non-reversible text: {archive}:{name}')
                    entries.append({'id': f'{len(entries):04d}',
                                    'offset': match.start(1), 'size': len(raw),
                                    'original': original, 'translation': ''})
                if data.count(b'\x22') != len(entries) * 2:
                    raise ValueError(f'Unmatched quote: {archive}:{name}')
                if entries:
                    document = {'format': 'raika-nsx-lang-v1', 'archive': archive,
                                'member': name, 'offset': offset, 'size': len(data),
                                'encoding': 'cp932', 'entries': entries}
                    output = workspace / 'script-pc98' / f'{archive}__{name}_lang.json'
                    if output.exists():
                        existing = json.loads(output.read_text(encoding='utf-8'))
                        comparison = dict(existing, entries=[dict(e, translation='') for e in existing['entries']])
                        if comparison != document:
                            raise ValueError(f'Existing source differs: {output}')
                    else:
                        write_json(output, document)
                    dialogue_count += len(entries)
                    print(f'Text: {archive}:{name}: {len(entries)}')
            if name.endswith('.E16'):
                extract_image(workspace, archive, source, name[:-4])
                # Keep PNG previews together; binary artifacts stay with their source.
                directory = workspace / 'image-pc98' / archive / name[:-4]
                (directory / f'{name[:-4]}.jpn.png').unlink()
                meta_path = directory / f'{name[:-4]}.meta.json'
                meta = json.loads(meta_path.read_text(encoding='utf-8'))
                meta['png'] = f'png/{archive}__{name[:-4]}.jpn.png'
                write_json(meta_path, meta)
                image_count += 1
            elif name.endswith(('.EPT', '.EGG', '.MSK', '.ICN', '.WDT')):
                directory = workspace / 'image-pc98' / archive / name
                directory.mkdir(parents=True, exist_ok=True)
                (directory / f'{Path(name).stem}.jpn{Path(name).suffix}').write_bytes(data)
        extract_masks(workspace, archive, source)
        print(f'{archive}: images decoded')
    extract_exe_text(workspace)
    write_json(workspace / 'image-pc98' / 'inventory.json', inventory)
    print(f'Verified {dialogue_count} dialogue entries; decoded {image_count} E16 images')


if __name__ == '__main__':
    main()
