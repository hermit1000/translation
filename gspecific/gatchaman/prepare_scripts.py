"""Extract and verify Gatchaman SC dialogue as info/lang JSON pairs."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from gspecific.gatchaman.dialogue import ADDRESS_OPS, encode_jis, parse_script, rebuild_script


DEFAULT_WORKSPACE = Path('C:/work_han/workspace4')


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + '\n').replace('\n', '\r\n').encode('utf-8')


def save_preserving(path, data):
    if path.exists():
        if path.read_bytes() != data:
            raise ValueError(f'Existing file differs; preserved: {path}')
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def battle_documents(source, raw=None):
    raw = source.read_bytes() if raw is None else raw
    if not raw.endswith(b'\x1a'):
        raise ValueError('Expected BTLMES DOS EOF')
    lines = raw[:-1].split(b'\r\n')
    if lines[-1] != b'':
        raise ValueError('Expected CRLF before BTLMES EOF')
    entries, locations = [], []
    offset = 0
    for number, line in enumerate(lines[:-1]):
        text = line.decode('cp932')
        if text.encode('cp932') != line:
            raise ValueError('BTLMES CP932 round trip failed')
        if text:
            item_id = f'battle:{number:03d}'
            entries.append(dict(id=item_id, kind='battle_message', original=text, translation='', line=number))
            locations.append(dict(id=item_id, start=offset, end=offset + len(line), original_hex=line.hex()))
        offset += len(line) + 2
    if b'\r\n'.join(lines) + b'\x1a' != raw:
        raise ValueError('BTLMES unchanged reconstruction failed')
    info = dict(format='gaccha-battle-info-v1', source=source.name,
                source_sha256=hashlib.sha256(raw).hexdigest(), source_size=len(raw),
                encoding='cp932; runtime converts to JIS words', end_exclusive=True,
                line_count=len(lines) - 1, entries=locations,
                note='Preserve all CRLF lines, including empty slots, and final 0x1A. '
                     'MAIN.EXE 0x4817-0x489F builds line-indexed strings in the shared 32000-byte word buffer. '
                     'Expansion with Japanese text is structurally possible; Korean rendering is unimplemented.')
    lang = dict(format='gaccha-battle-lang-v1', source=source.name, entries=entries)
    return info, lang


def scenario_documents(name, raw):
    records = parse_script(raw)
    entries, locations = [], []
    speaker = None
    for record in records:
        if record.opcode == 0x21:
            speaker = record.args[0]
        if record.text is None:
            continue
        if encode_jis(record.text) != raw[record.text_start:record.text_end]:
            raise ValueError(f'JIS round trip failed: {name}/{record.id}')
        entry = dict(id=record.id, kind=record.kind, original=record.text, translation='')
        if record.opcode in (0x20, 0x68):
            entry['slot'] = record.args[0]
            entry['max_characters'] = 15
        else:
            entry['speaker_slot'] = speaker
        entries.append(entry)
        locations.append(dict(id=record.id, start=record.text_start, end=record.text_end,
                              original_hex=raw[record.text_start:record.text_end].hex()))
    info = dict(format='gaccha-sc-info-v1', source=name,
                source_sha256=hashlib.sha256(raw).hexdigest(), source_size=len(raw),
                encoding='JIS X 0208, little-endian 16-bit words', end_exclusive=True,
                file_max_bytes=32000, entries=locations,
                commands=[dict(start=r.start, end=r.end, opcode=r.opcode, args=list(r.args))
                          for r in records if r.opcode is not None])
    return info, dict(format='gaccha-sc-lang-v1', source=name, entries=entries)


def prepare(workspace):
    source_root = workspace / 'jpn-pc98'
    sources = sorted(source_root.glob('SC_*.DAT'))
    if not sources:
        raise ValueError('No SC scripts found')
    artifacts, reports = [], []
    kinds = Counter()
    for source in sources:
        raw = source.read_bytes()
        records = parse_script(raw)
        texts = [record for record in records if record.text is not None]
        info, lang = scenario_documents(source.name, raw)
        entries = lang['entries']
        kinds.update(e['kind'] for e in entries)
        if rebuild_script(raw, {}) != raw or rebuild_script(raw, {r.id: r.text for r in texts}) != raw:
            raise ValueError('Unchanged script does not match source bytes')
        # Change every text to exercise relocation across the entire file.
        edits = {r.id: r.text + '。' for r in texts}
        expanded = rebuild_script(raw, edits)
        new_records = parse_script(expanded)
        if len(new_records) != len(records):
            raise ValueError('Expansion changed record count')
        mapped = {old.start: new.start for old, new in zip(records, new_records)}
        for old, new in zip(records, new_records):
            if old.opcode != new.opcode:
                raise ValueError('Expansion changed opcode')
            if old.opcode in ADDRESS_OPS:
                if new.args != old.args[:-1] + (mapped[old.args[-1] * 2] // 2,):
                    raise ValueError('Relocated branch mismatch')
            elif old.args != new.args:
                raise ValueError('Expansion changed non-address arguments')
            if old.text is not None and new.text != edits[old.id]:
                raise ValueError('Expanded text mismatch')
        for folder in ('script_init-pc98', 'script-pc98'):
            artifacts.append((workspace / folder / (source.name + '_info.json'), json_bytes(info)))
            lang_path = workspace / folder / (source.name + '_lang.json')
            if lang_path.exists():
                existing = json.loads(lang_path.read_text(encoding='utf-8-sig'))
                comparable = dict(existing)
                comparable['entries'] = [dict(e, translation='') for e in existing['entries']]
                if comparable != lang:
                    raise ValueError(f'Existing source metadata differs: {lang_path}')
            else:
                artifacts.append((lang_path, json_bytes(lang)))
        reports.append(dict(source=source.name, source_sha256=info['source_sha256'],
                            entries=len(entries), commands=len(info['commands']),
                            static_addresses=sum(r.opcode in ADDRESS_OPS for r in records),
                            original_bytes=len(raw), expanded_bytes=len(expanded),
                            unchanged_byte_match=True, expansion_relocation_verified=True))
    battle_info, battle_lang = battle_documents(source_root / 'BTLMES.DAT')
    for folder in ('script_init-pc98', 'script-pc98'):
        artifacts.append((workspace / folder / 'BTLMES.DAT_info.json', json_bytes(battle_info)))
        path = workspace / folder / 'BTLMES.DAT_lang.json'
        if path.exists():
            existing = json.loads(path.read_text(encoding='utf-8-sig'))
            comparable = dict(existing)
            comparable['entries'] = [dict(e, translation='') for e in existing['entries']]
            if comparable != battle_lang:
                raise ValueError(f'Existing source metadata differs: {path}')
        else:
            artifacts.append((path, json_bytes(battle_lang)))
    kinds['battle_message'] = len(battle_lang['entries'])
    # Validate existing artifacts before writing any file.
    for path, data in artifacts:
        if path.exists() and path.read_bytes() != data:
            raise ValueError(f'Existing artifact differs; preserved: {path}')
    for path, data in artifacts:
        save_preserving(path, data)
    report = dict(format='gaccha-script-audit-v1', files=len(reports) + 1, scenario_files=len(reports), kinds=dict(kinds),
                  total_entries=sum(kinds.values()), files_detail=reports,
                  battle=dict(entries=len(battle_lang['entries']), line_slots=battle_info['line_count'],
                              unchanged_byte_match=True, source_sha256=battle_info['source_sha256']),
                  note='Japanese structural round trips; Korean font encoding/display and emulator testing are separate.')
    report_path = workspace / 'reverse/gaccha/script_audit.json'
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_bytes(json_bytes(report))
    print(json.dumps({key: value for key, value in report.items() if key != 'files_detail'}, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, default=DEFAULT_WORKSPACE)
    args = parser.parse_args()
    prepare(args.workspace.resolve())


if __name__ == '__main__':
    main()
