"""Reuse reviewed exact translations and list only untranslated TP entries."""
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[3]))
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
import sys
from translate_batch import ROOT, load, lang


def known_translations():
    memory = {}
    for path in sorted((ROOT / 'script-pc98/TALK').glob('*_lang.json')):
        for entry in load(path)['entries']:
            if entry['translation'] and entry['translation'] != '@keep':
                memory.setdefault(entry['original'], entry['translation'])
    actors = load(ROOT / 'reverse/ms0083/name_glossary.json')['PILOT.BIN']
    actors.update({'ニナ・パープルトン': '니나 퍼플턴', 'モーラ・バシット': '모라 바시트',
                   'ジョン・コーウェン': '존 코웬', 'グリーン・ワイアット': '그린 와이어트',
                   'ジャミトフ・ハイマン': '자미토프 하이만', 'ジーン・コリニー': '진 콜리니',
                   'ナカト・ナカガワ': '나카토 나카가와', 'ルセット・オデビー': '루셋 오데비',
                   'ユーリー・ハスラー': '유리 하슬러', 'オサリバン': '오설리번',
                   'イワン・パサロフ': '이반 파사로프', 'ジャクリーヌ・シモン': '재클린 시몬'})
    for source, translated in actors.items():
        for prefix in ('', '$C'):
            memory.setdefault(prefix + '<' + source + '@>', prefix + '<' + translated + '@>')
    return memory


def entries(number):
    return load(ROOT / f'script-pc98/TALK/TALK{number:03d}.TP_lang.json')['entries']


def main():
    operation, number = sys.argv[1], int(sys.argv[2])
    memory = known_translations()
    rows = entries(number)
    if operation == 'show':
        unknown = [entry for entry in rows if entry['original'] not in memory]
        print(f'TALK{number:03d}: {len(rows)} total; {len(unknown)} unresolved')
        for entry in unknown:
            print(entry['id'], entry['original'])
    elif operation == 'apply':
        overrides = load(sys.argv[3])
        result = []
        used = set()
        for entry in rows:
            if entry['id'] in overrides:
                value = overrides[entry['id']]
                used.add(entry['id'])
            elif entry['original'] in memory:
                value = memory[entry['original']]
            else:
                raise ValueError('Missing ' + entry['id'] + ': ' + entry['original'])
            result.append(value)
        if set(overrides) != used:
            raise ValueError('Unused translation IDs: ' + repr(set(overrides) - used))
        lang(number, result)
    else:
        raise ValueError('Unknown operation')


if __name__ == '__main__':
    main()
