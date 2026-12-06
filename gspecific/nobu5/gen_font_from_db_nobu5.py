"""NameDB의 NB5 인명에 필요한 한국어 폰트와 코드표를 생성한다.

`gspecific/nobu4/gen_font_from_db_nobu4.py`의 인명 처리 방식을 차용한다.
성명과 3글자 이상의 NB5 지역명을 대상으로 하며, 여성 단독 이름은 추후
필요할 때 별도로 추가한다.
"""

import argparse
import json
from pathlib import Path
from typing import Optional, Sequence, Set

import cv2
from PIL import Image

from module.font_image import add_text_pairs, imread_korean, return_img_roi_1byte, set_2byte_merge, set_font
from module.font_table import FontTable
from module.name_db import NameDB


DEFAULT_BASE_DIR = Path("c:/work_han/font_update_db")
DEFAULT_FONT_TABLE = Path("font_table/font_table-jpn.json")
DEFAULT_FONT_FILE = "BISCO.bmp"
DEFAULT_FONT_NAME = "비스코"
DEFAULT_REGION_DB = Path("name_db/region_db.json")
GAME = "nb5"
FIELD_SIZE = 6
REGION = [
    "나가토",
    "다지마",
    "도토미",
    "리쿠츄",
    "무사시",
    "미카와",
    "사가미",
    "사누키",
    "사츠마",
    "사카이",
    "스루가",
    "쓰시마",
    "시나노",
    "시모사",
    "야마토",
    "아와지",
    "아즈치",
    "에치고",
    "에치젠",
    "오오미",
    "오와리",
    "와카사",
    "이나바",
    "이와미",
    "이즈모",
    "이즈미",
    "치쿠고",
    "치쿠젠",
    "카와치",
    "카즈사",
    "코즈케",
    "키요스",
    "타지마",
    "하리마",
    "히타치",
]


def has_game(entry: dict, game: str) -> bool:
    games = entry.get("game", [])
    if isinstance(games, str):
        games = [games]
    return game in games


def collect_name_pairs(name_db: NameDB, game: str = GAME) -> Set[str]:
    letter_2byte: Set[str] = set()

    for _, korean_name, _ in name_db.iter_name_pairs(game):
        family_name = korean_name.family
        given_name = korean_name.given

        if len(family_name) > FIELD_SIZE or len(given_name) > FIELD_SIZE:
            print(f"{korean_name} is too long for NB5 name fields")
            continue

        # NB4/set_code_from_db_nobu5.py와 같은 성명 공백 규칙.
        if len(family_name) % 2:
            family_name += "_"
        if len(given_name) % 2:
            given_name = "_" + given_name

        add_text_pairs(family_name, letter_2byte)
        add_text_pairs(given_name, letter_2byte)

    return letter_2byte


def normalize_region_text(text: str) -> str:
    for suffix in ("산성", "섬", "산"):
        if text.endswith(suffix):
            return text[: -len(suffix)]
    return text


def collect_region_texts(region_db_path: Path, game: str = GAME) -> Set[str]:
    with open(region_db_path, "r", encoding="utf-8") as file:
        region_db = json.load(file)

    regions: Set[str] = set()
    for entry in region_db.values():
        if isinstance(entry, str):
            continue
        if not has_game(entry, game):
            continue

        text = entry["kor"]
        if len(text) < 3:
            continue

        regions.add(normalize_region_text(text))

    return regions


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base-dir",
        type=Path,
        default=DEFAULT_BASE_DIR,
        help=f"폰트 BMP와 byte1 글꼴 조각이 있는 경로 (기본값: {DEFAULT_BASE_DIR})",
    )
    parser.add_argument(
        "--font-table",
        type=Path,
        default=DEFAULT_FONT_TABLE,
        help=f"일본어 폰트 테이블 JSON 경로 (기본값: {DEFAULT_FONT_TABLE})",
    )
    parser.add_argument(
        "--font-file",
        default=DEFAULT_FONT_FILE,
        help=f"원본 폰트 캔버스 BMP 파일명 (기본값: {DEFAULT_FONT_FILE})",
    )
    parser.add_argument(
        "--output-prefix",
        default="nobu5",
        help="출력 BMP 파일 접두사 (기본값: nobu5)",
    )
    parser.add_argument(
        "--code-output",
        default="custom_word.json",
        help="생성할 코드표 JSON 파일명 (기본값: custom_word.json)",
    )
    parser.add_argument(
        "--region-db",
        type=Path,
        default=DEFAULT_REGION_DB,
        help=f"지역명 DB JSON 경로 (기본값: {DEFAULT_REGION_DB})",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    font_table = FontTable(args.font_table)
    src_font_canvas_path = args.base_dir / args.font_file
    src_font_canvas = cv2.imread(str(src_font_canvas_path), cv2.IMREAD_GRAYSCALE)
    if src_font_canvas is None:
        parser.error(f"Cannot read font canvas: {src_font_canvas_path}")

    font_name = DEFAULT_FONT_NAME
    letter_2byte = collect_name_pairs(NameDB())
    region_texts = collect_region_texts(args.region_db)
    region_4byte = [region for region in REGION if region in region_texts]
    region_2byte = region_texts - set(region_4byte)
    for region in region_2byte:
        add_text_pairs(region, letter_2byte)

    letter_2byte.add("맑음")
    letter_2byte.add("흐림")

    letter_2byte.add("_누")
    letter_2byte.add("_신")
    letter_2byte.add("_스")
    letter_2byte.add("_차")
    letter_2byte.add("간류")
    letter_2byte.add("간스")
    letter_2byte.add("고류")
    letter_2byte.add("교고")
    letter_2byte.add("나스")
    letter_2byte.add("뉴도")
    letter_2byte.add("뉴지")
    letter_2byte.add("데가")
    letter_2byte.add("도칸")
    letter_2byte.add("루유")
    letter_2byte.add("리큐")
    letter_2byte.add("무로")
    letter_2byte.add("부네")
    letter_2byte.add("부로")
    letter_2byte.add("부젠")
    letter_2byte.add("사누")
    letter_2byte.add("사부")
    letter_2byte.add("사콘")
    letter_2byte.add("샷슈")
    letter_2byte.add("센노")
    letter_2byte.add("센미")
    letter_2byte.add("센보")
    letter_2byte.add("센히")
    letter_2byte.add("소린")
    letter_2byte.add("소슈")
    letter_2byte.add("소큐")
    letter_2byte.add("소탄")
    letter_2byte.add("쇼소")
    letter_2byte.add("쇼시")
    letter_2byte.add("쇼테")
    letter_2byte.add("슈고")
    letter_2byte.add("스리")
    letter_2byte.add("스야")
    letter_2byte.add("스오")
    letter_2byte.add("시부")
    letter_2byte.add("신덴")
    letter_2byte.add("아부")
    letter_2byte.add("안즈")
    letter_2byte.add("야비")
    letter_2byte.add("에몬")
    letter_2byte.add("에데")
    letter_2byte.add("엔랴")
    letter_2byte.add("우덴")
    letter_2byte.add("우콘")
    letter_2byte.add("유라")
    letter_2byte.add("유미")
    letter_2byte.add("유자")
    letter_2byte.add("유지")
    letter_2byte.add("이스")
    letter_2byte.add("이젠")
    letter_2byte.add("이쥬")
    letter_2byte.add("제이")
    letter_2byte.add("쥬케")
    letter_2byte.add("즈쇼")
    letter_2byte.add("진베")
    letter_2byte.add("차야")
    letter_2byte.add("차차")
    letter_2byte.add("카부")
    letter_2byte.add("칸다")
    letter_2byte.add("칸에")
    letter_2byte.add("코부")
    letter_2byte.add("콘치")
    letter_2byte.add("쿠분")
    letter_2byte.add("쿠스")
    letter_2byte.add("텐큐")
    letter_2byte.add("텐조")
    letter_2byte.add("프로")
    letter_2byte.add("하스")
    letter_2byte.add("하자")
    letter_2byte.add("하즈")
    letter_2byte.add("하츠")
    letter_2byte.add("하카")
    letter_2byte.add("혼마")

    letter_2byte.add("산조")

    # Half-width missionary name pairs.
    letter_2byte.add("자비")
    letter_2byte.add("에르")
    letter_2byte.add("알메")
    letter_2byte.add("르간")
    letter_2byte.add("티노")
    letter_2byte.add("발리")
    letter_2byte.add("냐노")
    letter_2byte.add("렌조")

    # Keep the space separate from two-byte pairs ending in "_".
    input_cand_1byte = []
    input_cand_1byte += ["|가", "|게", "|겐", "|고", "|구", "|기"]
    input_cand_1byte += ["|나", "|네", "|노", "|니"]
    input_cand_1byte += ["|다", "|도"]
    input_cand_1byte += ["|라", "|레", "|로", "|루", "|리"]
    input_cand_1byte += ["|마", "|만", "|메", "|모", "|미"]
    input_cand_1byte += ["|바", "|반", "|베", "|보"]
    input_cand_1byte += ["|사", "|세", "|소", "|시"]
    input_cand_1byte += ["|아", "|야", "|에", "|오", "|요", "|우", "|와", "|이", "|인"]
    input_cand_1byte += ["|자", "|조", "|죠", "|즈", "|지", "|츠", "|치"]
    input_cand_1byte += ["|카", "|케", "|코", "|쿠", "|키", "|타", "|테", "|토"]
    input_cand_1byte += ["|헤", "|호", "|후", "|히"]
    input_cand_1byte.sort()
    configured_1byte = set(input_cand_1byte)
    if len(configured_1byte) != len(input_cand_1byte):
        parser.error("Duplicate one-byte letters")
    if len(input_cand_1byte) > 58:
        parser.error(f"Too many one-byte letters: {len(input_cand_1byte)} (maximum 58)")

    start_code_int = 0xA6
    ret_code_dict = {letter: f"{start_code_int + i:02X}" for i, letter in enumerate(input_cand_1byte)}
    for letter in input_cand_1byte:
        font_path = args.base_dir / "byte1" / f"{letter[1:]}.bmp"
        if not font_path.exists():
            parser.error(f"Cannot read one-byte font: {font_path}")
        roi = return_img_roi_1byte(ret_code_dict[letter])
        src_font_canvas[roi[0] : roi[1], roi[2] : roi[3]] = imread_korean(font_path)

    # Remove pairs that can be represented entirely with 1-byte fonts.
    letter_1byte = {letter.removeprefix("|") for letter in input_cand_1byte}

    def can_use_1byte(pair: str) -> bool:
        if len(pair) != 2:
            return False

        first, second = pair
        if first == "_":
            return second in letter_1byte
        if second == "_":
            return first in letter_1byte
        return first in letter_1byte and second in letter_1byte

    letter_2byte = {pair for pair in letter_2byte if not can_use_1byte(pair)}

    print(len(letter_2byte))
    letter_2byte = sorted(letter_2byte)

    start_code = "9540"  # 鼻
    input_cand = []
    input_cand.append(["은", font_name])
    input_cand.append(["는", font_name])
    input_cand.append(["이", font_name])
    input_cand.append(["가", font_name])
    input_cand.append(["을", font_name])
    input_cand.append(["를", font_name])
    input_cand.append(["와", font_name])
    input_cand.append(["과", font_name])
    input_cand.append(["에", font_name])
    input_cand.append(["의", font_name])
    input_cand.append(["국", font_name])
    code_dict, next_code = set_font(args.base_dir, font_table, src_font_canvas, start_code, 1, input_cand)
    ret_code_dict |= code_dict

    # set 4byte letters
    input_cand = []
    input_cand.append(["다이묘", font_name])
    input_cand.append(["와-과", font_name])
    input_cand.append(["은-는", font_name])
    input_cand.append(["을-를", font_name])
    input_cand.append(["이-가", font_name])
    input_cand.append(["이-라", font_name])
    input_cand.append(["에서", font_name])

    input_cand.extend([region, font_name] for region in region_4byte)

    code_dict, next_code = set_font(args.base_dir, font_table, src_font_canvas, next_code, 2, input_cand)
    ret_code_dict |= code_dict

    input_cand = [[letter, "default"] for letter in letter_2byte]
    code_dict, next_code = set_2byte_merge(
        args.base_dir,
        input_cand,
        font_table,
        src_font_canvas,
    )

    ret_code_dict |= dict(sorted(code_dict.items()))
    print(f"Final code: {next_code}")

    dst_font_canvas_path = args.base_dir / f"{args.output_prefix}-{args.font_file}"
    pil_img = Image.fromarray(src_font_canvas)
    one_bit_img = pil_img.convert("1")
    one_bit_img.save(dst_font_canvas_path)

    with open(args.base_dir / args.code_output, "w", encoding="utf-8", newline="\r\n") as file:
        json.dump(ret_code_dict, file, ensure_ascii=False, indent=4)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
