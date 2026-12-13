"""Generate the selected Genghis Khan II Korean font glyphs and code table."""

import argparse
import json
from pathlib import Path
from typing import Optional, Sequence

import cv2
from PIL import Image

from module.font_image import imread_korean, return_img_roi, return_img_roi_1byte, set_2byte_merge, set_font
from module.font_table import FontTable


DEFAULT_BASE_DIR = Path("c:/work_han/font_update_db")
DEFAULT_FONT_TABLE = Path("font_table/font_table-jpn.json")
DEFAULT_FONT_FILE = "BISCO.bmp"
DEFAULT_FONT_NAME = "비스코"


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
        default="gkhan2",
        help="출력 BMP 파일 접두사 (기본값: gkhan2)",
    )
    parser.add_argument(
        "--code-output",
        default="custom_word.json",
        help="생성할 코드표 JSON 파일명 (기본값: custom_word.json)",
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
    ret_code_dict = {}

    # One-byte name endings, using the same layout as nobu5pk.
    input_cand_1byte = ["|라", "|비", "|히"]
    # Keep the original three one-byte codes, then append the new letters.
    input_cand_1byte += sorted(["|나", "|네", "|누", "|란", "|리", "|센", "|즈"])
    if len(set(input_cand_1byte)) != len(input_cand_1byte):
        parser.error("Duplicate one-byte letters")
    if len(input_cand_1byte) > 58:
        parser.error("Too many one-byte letters (maximum 58)")
    start_code_int = 0xA6
    for i, letter in enumerate(input_cand_1byte):
        code = f"{start_code_int + i:02X}"
        font_path = args.base_dir / "byte1" / f"{letter[1:]}.bmp"
        if not font_path.exists():
            parser.error(f"Cannot read one-byte font: {font_path}")
        roi = return_img_roi_1byte(code)
        src_font_canvas[roi[0]:roi[1], roi[2]:roi[3]] = imread_korean(font_path)
        ret_code_dict[letter] = code
    letter_2byte = {
        "가을",
        "겨울",
        "노리",
        "마_",
        "모토",
        "미나",
        "시게",
        "츠네",
        "여름",
        "요리",
        "요시",
        "케야",
        "타다",
        "토모",
        "하타",
        "호조",
    }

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
    input_cand.append(["와-과", font_name])
    input_cand.append(["은-는", font_name])
    input_cand.append(["을-를", font_name])
    input_cand.append(["이-가", font_name])
    input_cand.append(["이-라", font_name])
    input_cand.append(["에서", font_name])

    code_dict, next_code = set_font(args.base_dir, font_table, src_font_canvas, next_code, 2, input_cand)
    ret_code_dict |= code_dict

    input_cand = [[letter, "default"] for letter in sorted(letter_2byte)]
    code_dict, next_code = set_2byte_merge(
        args.base_dir,
        input_cand,
        font_table,
        src_font_canvas,
    )

    ret_code_dict |= dict(sorted(code_dict.items()))

    # Append surname glyphs without renumbering the existing merged glyphs.
    surname_2byte = {
        "사사",
        "오에",
        "와다",
        "와라",
        "키_",
        "후지",
        "히키",
    }
    code_dict, next_code = set_2byte_merge(
        args.base_dir,
        [[letter, "default"] for letter in sorted(surname_2byte)],
        font_table,
        src_font_canvas,
        start_code=next_code,
    )
    ret_code_dict |= dict(sorted(code_dict.items()))
    # Append Japanese given-name glyphs; keep previous allocations stable.
    given_name_2byte = {
        "마사",
        "사네",
        "야스",
        "이에",
        "츠나",
        "치카",
        "키요",
        "타메",
        "타카",
        "토키",
        "히라",
    }
    code_dict, next_code = set_2byte_merge(
        args.base_dir,
        [[letter, "default"] for letter in sorted(given_name_2byte)],
        font_table,
        src_font_canvas,
        start_code=next_code,
    )
    ret_code_dict |= dict(sorted(code_dict.items()))

    # Append female-name pairs without changing existing two-byte codes.
    female_name_2byte = {
        "리스",
        "미야",
        "사쿠",
        "아사",
        "아이",
        "요도",
        "유이",
        "코토",
        "키쿠",
    }
    code_dict, next_code = set_2byte_merge(
        args.base_dir,
        [[letter, "default"] for letter in sorted(female_name_2byte)],
        font_table,
        src_font_canvas,
        start_code=next_code,
    )
    ret_code_dict |= dict(sorted(code_dict.items()))

    # Replace random-name kana glyphs only; do not add aliases to ret_code_dict.
    random_name_kana = {
        "ア": "아",
        "イ": "이",
        "ウ": "우",
        "エ": "에",
        "オ": "오",
        "カ": "카",
        "キ": "키",
        "ク": "쿠",
        "ケ": "케",
        "コ": "코",
        "サ": "사",
        "シ": "시",
        "ス": "스",
        "セ": "세",
        "ソ": "소",
        "タ": "타",
        "チ": "치",
        "ツ": "츠",
        "テ": "테",
        "ト": "토",
        "ナ": "나",
        "ニ": "니",
        "ヌ": "누",
        "ネ": "네",
        "ノ": "노",
        "ハ": "하",
        "ヒ": "히",
        "フ": "후",
        "ヘ": "헤",
        "ホ": "호",
        "マ": "마",
        "ミ": "미",
        "ム": "무",
        "メ": "메",
        "モ": "모",
        "ヤ": "야",
        "ユ": "유",
        "ヨ": "요",
        "ラ": "라",
        "リ": "리",
        "ル": "루",
        "レ": "레",
        "ロ": "로",
        "ワ": "와",
    }
    korean_table_path = args.font_table.with_name("font_table-kor-jin.json")
    korean_table = FontTable(korean_table_path)
    kana_source_canvas = src_font_canvas.copy()
    for kana, korean in random_name_kana.items():
        code = font_table.get_codes(kana)[0]
        korean_code = korean_table.get_codes(korean)[0]
        if code is None or korean_code is None:
            parser.error(f"Cannot find random-name font code: {kana} -> {korean}")
        src_roi = return_img_roi(korean_code)
        dst_roi = return_img_roi(code)
        src_font_canvas[dst_roi[0]:dst_roi[1], dst_roi[2]:dst_roi[3]] = kana_source_canvas[
            src_roi[0]:src_roi[1], src_roi[2]:src_roi[3]
        ]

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
