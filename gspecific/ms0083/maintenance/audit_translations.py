"""Audit saved translations without writing game binaries."""
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[3]))
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from collections import Counter
import hashlib
import re

from module.font_table import FontTable
from module.script import Script

from prepare_fixed_json import encoded_text
from translate_batch import ROOT, CODE, load, save, PRINTF, control_tokens
from gspecific.ms0083.write_scripts import write_scripts


def main():
    words = load(ROOT / 'script-pc98/custom_word.json')
    font = FontTable(CODE / 'font_table/font_table-kor-jin.json',
                     custom_char_path=ROOT / 'script-pc98/custom_char.json')
    fixed = []
    for row in load(ROOT / 'reverse/ms0083/fixed_json_extraction.json')['files']:
        name = row['file']
        raw = (ROOT / 'jpn-pc98' / name).read_bytes()
        path = ROOT / 'script-pc98' / (name + '_kor.json')
        document = load(path)
        expected = {}
        mask = bytearray(len(raw))
        for item in row['ranges']:
            key = item['address']
            first, last = (int(value, 16) for value in key.split('='))
            encoded = encoded_text(document[key], font, words)
            assert len(encoded) == last - first + 1 == item['exact_bytes']
            assert raw[item['nul_offset']] == 0
            assert mask[first:last + 1] == b'\0' * len(encoded)
            mask[first:last + 1] = b'\1' * len(encoded)
            expected[key] = encoded
        output, count = Script(str(path)).write_script(bytearray(raw), font, custom_words=words)
        assert count == len(expected) and len(output) == len(raw)
        for key, value in expected.items():
            first, last = (int(part, 16) for part in key.split('='))
            assert output[first:last + 1] == value
        assert all(a == b for index, (a, b) in enumerate(zip(raw, output)) if not mask[index])
        fixed.append(dict(file=name, entries=count, exact_byte_lengths=True,
                          terminators_and_other_bytes_unchanged=True,
                          common_script_writer_verified=True))
    languages = []
    for path in sorted((ROOT / 'script-pc98/TALK').glob('*_lang.json')):
        doc = load(path)
        kept = []
        for entry in doc['entries']:
            translated = entry['translation']
            assert translated
            if translated == '@keep':
                kept.append(dict(id=entry['id'], original=entry['original']))
                continue
            assert control_tokens(translated) == control_tokens(entry['original'])
            assert Counter(PRINTF.findall(translated)) == Counter(PRINTF.findall(entry['original']))
            assert not re.search(r'[\u3040-\u30ff\uff66-\uff9f\u4e00-\u9fff]', translated), (path.name, entry)
        languages.append(dict(file=path.name, total=len(doc['entries']),
                              translated=len(doc['entries']) - len(kept), original_preserved=kept))
    write_scripts(ROOT, check_only=True)
    inventory = load(ROOT / 'reverse/ms0083/inventory.json')
    assert all(hashlib.sha256((ROOT / 'jpn-pc98' / item['file']).read_bytes()).hexdigest() == item['sha256']
               for item in inventory)
    report = dict(fixed_files=fixed, language_files=languages,
                  fixed_entries=sum(item['entries'] for item in fixed),
                  lang_entries=sum(item['total'] for item in languages),
                  translated_lang_entries=sum(item['translated'] for item in languages),
                  preserved_lang_entries=sum(len(item['original_preserved']) for item in languages),
                  empty_translations=0, original_files_unchanged=len(inventory),
                  game_binaries_written=False)
    save(ROOT / 'reverse/ms0083/translation_audit.json', report)
    # Normalize only the task's own helper/data files and edited translation JSON.
    for path in (ROOT / 'reverse/ms0083').glob('*'):
        if path.suffix in ('.py', '.json'):
            text = path.read_text(encoding='utf-8')
            path.write_bytes(text.replace('\n', '\r\n').encode('utf-8'))
    print({key: value for key, value in report.items() if not key.endswith('_files')})


if __name__ == '__main__':
    main()
