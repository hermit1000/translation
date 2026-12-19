"""Prepare Votoms fixed-width part, weapon and pilot names."""
import argparse
import json
from pathlib import Path
import unicodedata

from module.font_table import FontTable
from gspecific.votoms.prepare_exe_scripts import CODE_ROOT, fixed_text
from gspecific.votoms.prepare_scripts import DEFAULT_WORKSPACE, write_json


TABLES = {'PARTS.DAT': (48, 32, 256), 'WEAPON.DAT': (48, 32, 256),
          'PIROT.DAT': (696, 20, 18)}
PILOTS = {'主人公': '주인공', 'キリコ': '키리코', 'コニン': '코닌', 'オリヤ': '오리야',
          'ボモー': '보모', 'シェファード': '셰퍼드', 'リーマン': '리먼', 'カースン': '카슨',
          'バイマン': '바이먼', 'グレゴルー': '그레고르', 'ムーザ': '무자',
          'カン・ユー': '칸 유', 'ポタリア': '포타리아', 'キデーラ': '키데라',
          'シャッコ': '샤코', 'フィアナ': '피아나', 'イプシロン': '입실론', 'ニーヴァ': '니바'}
TERMS = {
    'スコープドッグ': '스코프도그', 'ストロングバックス': '스트롱박스',
    'パープルベアー': '퍼플베어', 'ブルーティッシュ': '브루티시',
    'ブラッドサッカー': '블러드서커', 'ストライクドッグ': '스트라이크도그',
    'ラビドリードッグ': '래비들리도그', 'ストライク': '스트라이크',
    'ラビドリー': '래비들리', 'エクルビス': '에크루비스', 'ツヴァーク': '츠바크',
    'マーシィドッグ': '마시도그', 'ファッティー': '패티', 'トータス': '토터스',
    'タートル': '터틀', 'ビートル': '비틀', 'ベルゼルガ': '베르젤가',
    'ヘビードッグ': '헤비도그', 'ライトカスタム': '라이트커스텀',
    'ターボカスタム': '터보커스텀', 'ノーマルドッグ': '노멀도그', 'ドッグ': '도그',
    'パイルバンカー': '파일벙커', 'ソリッドシューター': '솔리드슈터',
    'スモークディスチャージャー': '스모크디스차저', 'ディスチャージャー': '디스차저',
    'セパレート': '분리형', 'ガトリングガン': '개틀링건', 'ガトリング銃': '개틀링총',
    'ガトリング': '개틀링', 'アームパンチ': '암펀치', 'クラッシュクロー': '크래시클로',
    'アイアンクロー': '아이언클로', 'スパイクアーマー': '스파이크아머',
    'レンズガード': '렌즈가드', 'ステレオスコープ': '스테레오스코프',
    'ミサイルランチャー': '미사일런처', 'ミサイルガンポッド': '미사일건포드',
    'ミサイルポッド': '미사일포드', 'ロケットランチャー': '로켓런처',
    'ロケットガン': '로켓건', 'ミサイル': '미사일', 'ポッド': '포드',
    'ショルダー': '숄더', 'ハンディ': '핸디', 'チェーンソー': '체인소',
    'ヘビィマシンガン': '헤비머신건', 'ヘビーマシンガン': '헤비머신건',
    'ミッドマシンガン': '미드머신건', 'アサルトマシンガン': '어설트머신건',
    'ブラッディライフル': '블러디라이플', 'アサルトライフル': '어설트라이플',
    'カタパルトランチャー': '캐터펄트런처', 'ペンタトルーパー': '펜타트루퍼',
    'ハードブレッドガン': '하드브레드건', 'フレイムスロウワー': '플레임스로어',
    'ロックガン': '록건', '機関銃': '기관총', '機関砲': '기관포',
    'トンファー': '톤파', 'クラブクロー': '클럽클로', 'クロー': '클로',
    'ヘッド': '헤드', 'ボディ': '바디', 'レッグ': '레그', 'アーム': '암',
    'ホイール': '휠', 'ヘビー': '헤비', 'ライト': '라이트', 'ノーマル': '노멀',
    'シールド': '실드', 'アーマー': '장갑', 'Ｓクラッグ': 'S클로그',
    '右': '우', '左': '좌', '地上用': '지상용', '試作型': '시제',
    '強化型': '강화형', '限界軽量化': '초경량', '重装甲': '중장갑',
    '外装破損': '외장파손', '外装無し': '외장없음', '火薬式': '화약식',
    '内蔵': '내장', '付き': '', '付け': '', '有り': '', '無し': '없음',
    '格闘戦': '격투전', 'パーツ': '부품', '武器': '무기',
    '肩': '어깨', '腰': '허리', '腕': '팔', '用': '용', '改': '개', '連': '연장',
    '槍': '창', '斧': '도끼', '小型': '소형', '型': '형', 'シューター': '슈터',
    'バックス': '박스', 'ランチャー': '런처', '連装': '연장',
}


def translate_name(text):
    if text in PILOTS:
        return PILOTS[text]
    output = []
    position = 0
    terms = sorted(TERMS, key=len, reverse=True)
    while position < len(text):
        for term in terms:
            if text.startswith(term, position):
                output.append(TERMS[term])
                position += len(term)
                break
        else:
            char = unicodedata.normalize('NFKC', text[position])
            if len(char) != 1 or not char.isascii():
                raise ValueError(f'Untranslated name token: {text[position:]} ({text})')
            output.append(char)
            position += 1
    return ''.join(output)


def name_fields(source):
    raw = source.read_bytes()
    if source.name == 'NAME.TBL':
        if len(raw) != 205 or raw[-1] != 0x1A:
            raise ValueError(f'Unexpected name grid: {source}')
        return [(i * 2, 2) for i in range(102)]
    if source.name in TABLES:
        stride, width, count = TABLES[source.name]
        if len(raw) != stride * count:
            raise ValueError(f'Unexpected table size: {source}')
        return [(i * stride, width) for i in range(count)]
    if source.suffix == '.P':
        if len(raw) != 856:
            raise ValueError(f'Unexpected pilot preset size: {source}')
        return [(0, 20)]
    raise ValueError(source.name)


def prepare(workspace):
    root = workspace / 'script-pc98'
    font = FontTable(CODE_ROOT / 'font_table/font_table-jpn.json', custom_char_path=root / 'custom_char.json')
    files = [workspace / 'jpn-pc98' / name for name in TABLES]
    files.append(workspace / 'jpn-pc98/NAME.TBL')
    files.extend(sorted((workspace / 'jpn-pc98').glob('*.P')))
    pending, report = [], []
    for source in files:
        raw = source.read_bytes()
        original, translated = {}, {}
        for start, width in name_fields(source):
            field = raw[start:start + width]
            if source.name == 'NAME.TBL':
                key = f'{start:05X}={start + width - 1:05X}'
                original[key] = fixed_text(field, font)
                translated[key] = '0x:' + field.hex().upper()
                continue
            name = field.split(b'\0', 1)[0]
            if any(field[len(name):]):
                raise ValueError(f'Nonzero name padding: {source.name}:{start:X}')
            plain = name.decode('cp932')
            target = translate_name(plain).replace(' ', '_')
            if len(target) * 2 > width:
                raise ValueError(f'Name exceeds {width // 2} slots: {target}')
            key = f'{start:05X}={start + width - 1:05X}'
            original[key] = fixed_text(name, font) + '|␀' * (width - len(name))
            translated[key] = target + '|␀' * (width - len(target) * 2)
        for suffix, document in [('jpn', original), ('kor', translated)]:
            path = root / f'{source.name}_{suffix}.json'
            if path.exists():
                current = json.loads(path.read_text(encoding='utf-8'))
                if set(current) != set(document):
                    raise ValueError(f'Existing address set differs: {path}')
                if suffix == 'jpn' and current != document:
                    raise ValueError(f'Existing original differs: {path}')
                if suffix == 'kor':
                    document = {k: translated[k] if current[k] == original[k] else current[k] for k in current}
                    document = {k: v.replace(' ', '_') for k, v in document.items()}
            pending.append((path, document))
        report.append(dict(file=source.name, entries=len(original), name_bytes=name_fields(source)[0][1]))
    for path, document in pending:
        if not path.exists() or json.loads(path.read_text(encoding='utf-8')) != document:
            write_json(path, document)
    write_json(workspace / 'reverse/votoms/fixed_name_extraction.json', report)
    print(f'Prepared {len(files)} fixed-name files, {sum(r["entries"] for r in report)} names')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, default=DEFAULT_WORKSPACE)
    args = parser.parse_args()
    prepare(args.workspace.resolve())


if __name__ == '__main__':
    main()
