"""Winning 1 지명, 인명과 조사에 필요한 비스코 폰트 및 custom_word.json을 생성한다.

지명 후보는 이 파일에 직접 정의한다. 인명은 작업폴더의 person_names.json을 읽는다.
3글자 지명은 기존 byte4비스코 BMP가 있을 때만 추가한다.
4글자 지명은 두 글자씩 묶은 2바이트 글리프 두 개로 구성한다.
인명은 성·이름을 각각 앞에서 두 글자씩 묶고 홀수 글자 끝에 공백을 붙인다.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Optional, Sequence

import cv2
from PIL import Image

from module.font_image import add_text_pairs, set_2byte_merge, set_font
from module.font_table import FontTable


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_BASE_DIR = Path("C:/work_han/font_update_db")
DEFAULT_FONT_TABLE = REPO_ROOT / "font_table/font_table-jpn.json"
DEFAULT_PERSON_NAMES = Path("C:/work_han/workspace3/pc98_noun_dictionary/person_names.json")
DEFAULT_CODE_MAP = Path("C:/work_han/workspace3/script-pc98/custom_word.json")
FONT_FILE = "BISCO.bmp"
FONT_NAME = "비스코"

THREE_CHAR_NAMES = (
    "겐카이",
    "고쿠라",
    "나루오",
    "니가타",
    "닛케이",
    "도카치",
    "메구로",
    "몬베츠",
    "미카와",
    "미쿠니",
    "사츠키",
    "세키야",
    "스이타",
    "신카포",
    "아오바",
    "야스다",
    "야요이",
    "야히코",
    "오사카",
    "온타케",
    "유즈키",
    "이나리",
    "치쿠시",
    "케이한",
    "코바이",
    "쿠라마",
    "쿠리코",
    "테이오",
    "토카이",
    "하네다",
    "후시미",
    "히요시",
)

PARTICLES = ("은", "는", "이", "가", "을", "를", "와", "과", "에", "의")
COMBINED_PARTICLES = ("와-과", "은-는", "을-를", "이-가", "이-라")


def require_bmp(path: Path) -> None:
    if not path.is_file():
        raise FileNotFoundError(f"필요한 폰트 이미지가 없습니다: {path}")


def collect_person_pairs(path: Path) -> set[str]:
    with path.open("r", encoding="utf-8") as file:
        people = json.load(file)
    pairs: set[str] = set()
    for entries in people.values():
        for person in entries.values():
            for field in ("family", "given"):
                candidate = person["fields"][field]["kor_candidate"]
                # HUMAN2 외국인 이름의 ASCII 이니셜은 병합 글리프가 필요 없다.
                if not re.search(r"[가-힣]", candidate):
                    continue
                candidate = re.sub(r"\{([^{}]+)\}", lambda match: match[1].replace("_", ""), candidate)
                add_text_pairs(candidate, pairs)
    return pairs


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-dir", type=Path, default=DEFAULT_BASE_DIR)
    parser.add_argument("--font-table", type=Path, default=DEFAULT_FONT_TABLE)
    parser.add_argument("--person-names", type=Path, default=DEFAULT_PERSON_NAMES)
    parser.add_argument("--existing-code-map", type=Path, default=DEFAULT_CODE_MAP)
    parser.add_argument("--output-dir", type=Path, default=None)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    output_dir = args.output_dir or args.base_dir
    three_char = THREE_CHAR_NAMES

    for name in PARTICLES:
        require_bmp(args.base_dir / "byte2비스코" / f"{name}.bmp")
    for name in COMBINED_PARTICLES:
        require_bmp(args.base_dir / "byte4비스코" / f"{name}.bmp")

    available_three_char = []
    for name in three_char:
        path = args.base_dir / "byte4비스코" / f"{name}.bmp"
        if path.is_file():
            available_three_char.append(name)
        else:
            print(f"3글자 지명 이미지가 없어 건너뜀: {path}")

    letter_2byte: set[str] = set()
    letter_2byte.add("가세")
    letter_2byte.add("가와")
    letter_2byte.add("가을")
    letter_2byte.add("나라")
    letter_2byte.add("나이")
    letter_2byte.add("나카")
    letter_2byte.add("나코")
    letter_2byte.add("노미")
    letter_2byte.add("노쿠")
    letter_2byte.add("니치")
    letter_2byte.add("다카")
    letter_2byte.add("마이")
    letter_2byte.add("마츠")
    letter_2byte.add("마치")
    letter_2byte.add("모모")
    letter_2byte.add("미네")
    letter_2byte.add("미야")
    letter_2byte.add("미츠")
    letter_2byte.add("미치")
    letter_2byte.add("라기")
    letter_2byte.add("라즈")
    letter_2byte.add("바타")
    letter_2byte.add("바시")
    letter_2byte.add("보시")
    letter_2byte.add("아마")
    letter_2byte.add("아키")
    letter_2byte.add("야_")
    letter_2byte.add("야마")
    letter_2byte.add("오이")
    letter_2byte.add("와카")
    letter_2byte.add("우라")
    letter_2byte.add("이시")
    letter_2byte.add("하마")
    letter_2byte.add("후쿠")
    letter_2byte.add("사키")
    letter_2byte.add("산노")
    letter_2byte.add("세이")
    letter_2byte.add("시노")
    letter_2byte.add("시마")
    letter_2byte.add("시라")
    letter_2byte.add("시오")
    letter_2byte.add("시즈")
    letter_2byte.add("시카")
    letter_2byte.add("츠유")
    letter_2byte.add("카_")
    letter_2byte.add("카네")
    letter_2byte.add("카와")
    letter_2byte.add("카츠")
    letter_2byte.add("코마")
    letter_2byte.add("쿠로")
    letter_2byte.add("쿠사")
    letter_2byte.add("큐슈")
    letter_2byte.add("카츠")
    letter_2byte.add("케이")
    letter_2byte.add("키사")
    letter_2byte.add("키요")
    letter_2byte.add("키즈")
    letter_2byte.add("키타")
    letter_2byte.add("타나")
    letter_2byte.add("타카")
    letter_2byte.add("타케")
    letter_2byte.add("타키")
    letter_2byte.add("토요")
    letter_2byte.add("하마")
    letter_2byte.add("하야")
    letter_2byte.add("히코")

    existing_pairs = sorted(letter_2byte)
    person_pairs = collect_person_pairs(args.person_names) - letter_2byte
    available_person_pairs = []
    for pair in sorted(person_pairs):
        missing = [
            syllable
            for syllable in pair
            if syllable != "_" and not (args.base_dir / "byte1" / f"{syllable}.bmp").is_file()
        ]
        if missing:
            print(f"인명 글꼴 조각이 없어 건너뜀: {pair} ({', '.join(missing)})")
        else:
            available_person_pairs.append(pair)

    if args.existing_code_map.is_file():
        with args.existing_code_map.open("r", encoding="utf-8") as file:
            existing_code_map = json.load(file)
        preserved = [pair for pair in existing_code_map if pair in available_person_pairs]
        available_person_pairs = preserved + sorted(set(available_person_pairs) - set(preserved))

    for pair in existing_pairs:
        for syllable in pair:
            if syllable != "_":
                require_bmp(args.base_dir / "byte1" / f"{syllable}.bmp")

    canvas_path = args.base_dir / FONT_FILE
    require_bmp(canvas_path)
    canvas = cv2.imread(str(canvas_path), cv2.IMREAD_GRAYSCALE)
    if canvas is None:
        raise ValueError(f"폰트 캔버스를 열 수 없습니다: {canvas_path}")
    font_table = FontTable(args.font_table)

    input_cand = [[name, FONT_NAME] for name in PARTICLES]
    result, next_code = set_font(args.base_dir, font_table, canvas, "9540", 1, input_cand)

    input_cand = [[name, FONT_NAME] for name in COMBINED_PARTICLES]
    input_cand.extend([name, FONT_NAME] for name in available_three_char)
    codes, _ = set_font(args.base_dir, font_table, canvas, next_code, 2, input_cand)
    result.update(codes)

    codes, next_code = set_2byte_merge(
        args.base_dir,
        [[pair, "default"] for pair in existing_pairs + available_person_pairs],
        font_table,
        canvas,
    )
    result.update(codes)
    require_bmp(args.base_dir / "byte6비스코" / "아일랜드.bmp")
    codes, _ = set_font(args.base_dir, font_table, canvas, next_code, 3, [["아일랜드", FONT_NAME]])
    result.update(codes)
    output_dir.mkdir(parents=True, exist_ok=True)
    Image.fromarray(canvas).convert("1").save(output_dir / "winning1-BISCO.bmp")
    with (output_dir / "custom_word.json").open("w", encoding="utf-8", newline="\r\n") as file:
        json.dump(result, file, ensure_ascii=False, indent=4)
    print(f"생성: {output_dir / 'winning1-BISCO.bmp'}")
    print(f"생성: {output_dir / 'custom_word.json'} ({len(result)}개 코드)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
