"""입력한 글자별로 byte4비스코 폰트 파일명을 찾는다.

예: python -m tools_font.find_font 오사카
"""

from __future__ import annotations

import argparse
from pathlib import Path


FONT_DIR = Path("C:/work_han/font_update_db/byte4비스코")
DEFAULT_TEXT = "헤이안"  # 인수 없이 실행할 때 검색할 한글을 직접 수정하세요.
MAX_RESULTS = 3


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("text", nargs="?", help="찾을 글자가 포함된 텍스트")
    args = parser.parse_args()

    text = args.text if args.text is not None else DEFAULT_TEXT
    if not text.strip():
        parser.error("검색할 텍스트를 입력하세요.")
    if not FONT_DIR.is_dir():
        parser.error(f"폰트 폴더가 없습니다: {FONT_DIR}")

    names = sorted(path.stem for path in FONT_DIR.glob("*.bmp"))
    for character in text:
        if character.isspace():
            continue
        matches = [name for name in names if character in name]
        shown = ", ".join(matches[:MAX_RESULTS]) if matches else "없음"
        remaining = len(matches) - MAX_RESULTS
        print(f"{character}: {shown}" + (f" (외 {remaining}개)" if remaining > 0 else ""))


if __name__ == "__main__":
    main()
