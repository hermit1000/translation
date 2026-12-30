"""Apply unique exact-source dictionary translations to Crusher Joe DAG JSON."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

if __package__:
    from .make_dialogue_dictionary import (DEFAULT_WORKSPACE, language_paths,
        load_language, iter_items, write_json)
    from .dialogue import rebuild
    from .font_encoding import make_encoder
    from .paths import CODE_ROOT, DEFAULT_FONT_TABLE
else:
    from make_dialogue_dictionary import (DEFAULT_WORKSPACE, language_paths,
        load_language, iter_items, write_json)
    from dialogue import rebuild
    from font_encoding import make_encoder
    from paths import CODE_ROOT, DEFAULT_FONT_TABLE


def load_candidates(path: Path) -> dict[str, str]:
    document = json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(document, dict):
        raise ValueError('Dictionary must be an object keyed by exact original text')
    candidates = {}
    for original, entry in document.items():
        if not isinstance(entry, dict) or not isinstance(entry.get('translated'), list):
            continue
        values = list(dict.fromkeys(v for v in entry['translated'] if isinstance(v, str) and v.strip()))
        # @keep is an encoding directive, never a reusable translation.
        if len(values) == 1 and values[0] != '@keep':
            candidates[original] = values[0]
    return candidates


def plan_updates(paths: list[Path], candidates: dict[str, str]) -> tuple[list, int]:
    updates = []
    total = 0
    for path in paths:
        document = load_language(path)
        changed = []
        for section, item in iter_items(document):
            candidate = candidates.get(item['original'])
            if candidate is None or candidate == item['translation']:
                continue
            item['translation'] = candidate
            changed.append(f"{section}:{item['id']}")
        if changed:
            updates.append((path, document, changed))
            total += len(changed)
    return updates, total


def validate_updates(workspace, updates, encoder):
    for path, document, _ in updates:
        name = path.name.removesuffix('_lang.json')
        source = workspace/'jpn-pc98'/name
        info = json.loads(path.with_name(name+'_info.json').read_text(encoding='utf-8-sig'))
        try:
            rebuild(name, source.read_bytes(), source.with_suffix('.GKL').read_bytes(),
                    info, document, encoder)
        except (ValueError, UnicodeError) as error:
            raise ValueError(f'{path.name}: {error}') from error


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument('--dictionary', type=Path, help='default: workspace/annoying.json')
    parser.add_argument('--font-table', type=Path, default=DEFAULT_FONT_TABLE)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--dry-run', action='store_true', help='preview without writing')
    mode.add_argument('--apply', action='store_true', help='write JSON changes (also the default)')
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    dictionary = args.dictionary.resolve() if args.dictionary else workspace/'annoying.json'
    try:
        candidates = load_candidates(dictionary)
        updates, total = plan_updates(language_paths(workspace), candidates)
        # Rebuild every affected file in memory before changing any JSON.
        if updates:
            validate_updates(workspace, updates, make_encoder(workspace, args.font_table))
    except (ValueError, OSError) as error:
        parser.error(str(error))
    if updates and not args.dry_run:
        for path, document, _ in updates:
            write_json(path, document)
    action = 'would update' if args.dry_run else 'updated'
    print(f'{action} {total} entries in {len(updates)} files; usable dictionary keys: {len(candidates)}')
    for path, _, identifiers in updates:
        print(f"{path.name}: {', '.join(identifiers)}")
    print('No game files encoded or copied.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
