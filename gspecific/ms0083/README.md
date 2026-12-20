# MS0083 PC-98 도구

`Mobile Suit Gundam 0083 - Stardust Operation`의 TP 대사와 CG PAC 이미지를 처리한다.
작업폴더 기본값은 `C:/work_han/workspace1`이며 `--workspace`로 바꿀 수 있다.
Conda base 환경에서 코드폴더 `C:/work_han/translation`을 작업 디렉터리로 사용한다.
모든 JSON·문서는 UTF-8/CRLF로 저장한다.

## 대사

```powershell
python -m gspecific.ms0083.prepare_scripts --workspace C:/work_han/workspace1
python -m gspecific.ms0083.write_scripts --workspace C:/work_han/workspace1 --check-only
python -m gspecific.ms0083.write_scripts --workspace C:/work_han/workspace1
```

`write_scripts.py`는 경로로 직접 실행해도 된다. 인수가 없으면 workspace1의 TALK lang을 읽어 `kor-pc98/TALK`에 기록하고 `kor-pc98-dosbox-x/TALK`에도 복사한다.
현재 작업 디렉터리와 관계없이 코드폴더를 찾는다.

```powershell
python C:/work_han/translation/gspecific/ms0083/write_scripts.py
python C:/work_han/translation/gspecific/ms0083/write_scripts.py --check-only
```

- 입력: `jpn-pc98/TALK/*.TP`.
- 초기 자료: `script_init-pc98/TALK/*_info.json`, `*_lang.json`.
- 실제 편집: `script-pc98/TALK/*_lang.json`의 `translation`만 수정한다.
- 출력: `kor-pc98/TALK/*.TP`.
- 실행용 복사본: 작업폴더 기준 `kor-pc98-dosbox-x/TALK/*.TP`.
- 검증 보고서: `reverse/ms0083/lang_validation.json`.

`prepare_scripts`는 기존 번역을 덮어쓰지 않는다. 기존 문서의 원문·ID·순서·제한 정보가 달라졌으면 중단한다.
기준 원본은 항상 `jpn-pc98`이며 `kor-pc98`를 원본으로 사용하지 않는다.
빈 번역과 `@keep`은 원문 바이트를 그대로 유지한다.

원본 43개에서 0x1F 텍스트 3,790개와 제목 41개를 추출한다.
0x2B 제목은 24바이트 필드에 복사되므로 번역은 NUL 제외 23바이트 이하로 제한한다.
대사 명령은 문자열 249바이트 이하, TP 전체는 **8,192바이트 이하**다.
명령 길이·파일 크기·256개 라벨 주소표·본문의 고정 절대 분기 주소를 함께 재배치한다.
0~255 분기값은 라벨 번호이므로 유지한다. 종료용 단독 00도 목적지로 취급한다.
다른 파일의 고정 절대 주소 목적지는 현재 지원하지 않고 오류로 거부한다.
변수로 계산되는 목적지 값은 그대로 보존하며 임의의 새 스크립트 제어 흐름을 지원하는 컴파일러는 아니다.

기본 번역 인코딩은 `font_table/font_table-kor-jin.json`과 작업폴더의 선택적
`script-pc98/custom_char.json`이다. ASCII는 1바이트로 보존하며 한글 등은 폰트표의 2바이트 코드를 사용한다.
이 도구는 게임의 한글 폰트 로딩·출력 루틴을 패치하지 않는다. 실제 한글 표시는 별도 작업이다.
일본어로 재배치만 시험하려면 `--encoding cp932`를 지정한다.
`--font-table`로 다른 2바이트 문자표를 지정할 수 있다.
`@`, `_`, `<...>`, `%`, `#` 등의 게임 표시·변수 표기는 번역할 때 보존한다.
실제 개행·탭·NUL은 거부하며 게임 고유 표시 문자를 사용한다.

## lang 대사 사전

아래 세 도구는 모두 `--workspace` 기본값이 `C:/work_han/workspace1`이며 `python -m`과 경로 직접 실행을 지원한다.

```powershell
python gspecific/ms0083/make_dialogue_dictionary.py
python gspecific/ms0083/apply_dialogue_dictionary.py --dry-run
python gspecific/ms0083/apply_dialogue_dictionary.py
```

`make_dialogue_dictionary.py`는 `script-pc98/TALK/*.TP_lang.json`의 원문을 정확히 비교해
작업폴더에 `dictionary.json`과 `annoying.json`을 생성한다. EXE/BIN의 jpn/kor JSON은 집계하지 않는다.
사전에는 번역 후보, 후보 개수, 원문 등장 횟수, 파일명과 항목 ID를 기록한다.
빈 번역과 `@keep`도 후보 목록에 보존하며 번역 완료 수에서는 제외한다.
별도 위치에 생성하려면 `--output-dir`를 지정한다.
생성 명령은 기존 두 사전 파일을 다시 쓰므로 `annoying.json`의 수동 선택은 재생성 전에 보관한다.

`annoying.json`에서 적용할 항목의 `translated` 배열을 원하는 후보 하나로 남긴 뒤 적용기를 실행한다.
기본 입력은 `annoying.json`이며 `--dictionary`로 다른 후보 사전을 지정할 수 있다.
비어 있지 않은 서로 다른 후보가 하나일 때만 적용하고, 중복 후보는 하나로 취급한다.
`@keep` 하나만 선택하면 해당 원문을 유지하도록 적용한다.
각 변경 파일을 원본·info와 대조하고 폰트 인코딩, 문자열 길이, TP 전체 길이 및 분기 재배치를
모두 검증한 뒤 변경할 JSON 전체를 저장한다. 검증 실패 시 저장하지 않는다.
`--dry-run`은 검증과 변경 예정 목록만 출력한다. 실제 게임 바이너리는 `write_scripts.py`에서 기록한다.

## CG 이미지

```powershell
python -m gspecific.ms0083.decode_images --workspace C:/work_han/workspace1
python -m gspecific.ms0083.write_images --workspace C:/work_han/workspace1 --check-only
python -m gspecific.ms0083.write_images --workspace C:/work_han/workspace1
```

원본 CG 4개 PAC에서 116개 이미지를 분리한다.
컨테이너 구조는 `PAC offset/size 목록 → FPACK → DLZ → XLE`다.
이미지 method 0은 4-plane, byte-column 순회, 컬럼별 XOR 누적, 길이 prefix RLE를 사용한다.
mac1 IMG, mac2 OLH, Votoms APR과 스트림 규격은 호환되지 않는다.

예시 경로:

```text
image-pc98/CG/CG100.PAC/
  0000C0.cmp.jpn.bin
  0000C0.xle.jpn.bin
  0000C0.pln.jpn.bin
  0000C0.idx.jpn.bin
  0000C0.jpn.png
  0000C0.meta.json
  0000C0.kor.png          ← 수동 편집
  0000C0.cmp.kor.bin      ← 재생성
binary_inputs-pc98/CG/CG100.PAC/
  0000C0.cmp.kor.bin      ← 최종 삽입 블록
kor-pc98/CG/CG100.PAC     ← 재포장 결과
kor-pc98-dosbox-x/CG/CG100.PAC ← 실행용 복사본
```

파일 stem은 **원본 PAC 내 DLZ 시작 절대 오프셋**이다. 메타데이터와 삽입 기준 주소를 임의로 바꾸지 않는다.
`pln`은 plane-major-column의 실제 4개 비트플레인 바이트다.
`xle`은 외부 DLZ를 해제한 중간 포맷이다.

`*.jpn.png`를 복사해 `*.kor.png`로 편집한다.
인덱스 의미를 보존하기 위해 PNG는 P 모드·0~15 인덱스·원래 크기·원래 팔레트를 유지해야 한다.
팔레트 없는 멤버에는 같은 FPACK의 내장 팔레트를 사용하고, 없으면 회색조로 표시한다.
RGB 성분 순서는 게임 팔레트 I/O와 대조하기 전까지 잠정값이며 meta에 표시한다.
게임에 기록할 때는 원본 팔레트 바이트를 유지한다.

모든 편집 PNG와 원본 해시를 검증한 뒤 XLE/DLZ를 재압축하고 FPACK/PAC의 크기·주소표를 갱신한다.
재포장 후 실제 멤버를 다시 읽어 픽셀 일치를 확인한다.
수정하지 않은 멤버의 바이트는 보존하고, 픽셀이 같으면 원래 XLE/DLZ도 보존한다.
DLZ의 +8~+10 헤더 필드는 의미가 미확정이므로 원본을 보존한다.
분석한 GAME.EXE 해제 루틴은 이 필드를 검사하지 않는다. 다른 DLZ 구현과의 상호 운용성은 보장하지 않는다.
재압축 결과는 원본과 동일한 압축 바이트열일 필요가 없으며 해제 결과가 같음을 검증한다.

`--check-only`는 검증 보고서만 쓰고 게임 바이너리·중간 인코딩 파일을 쓰지 않는다.
게임 출력은 전체 배치를 검증한 뒤 기록한다. 대사·이미지 기록기는 `kor-pc98`에 성공적으로 기록한 파일을
작업폴더 기준 `kor-pc98-dosbox-x`에도 같은 상대 경로로 자동 복사한다. 필요한 하위 폴더는 생성한다.
이번 기록 대상에 포함된 파일만 복사하며 결과의 `runtime_copied`는 복사한 파일 수다.
`--check-only`에서는 `kor-pc98`와 `kor-pc98-dosbox-x` 모두 기록·복사하지 않는다.
보고서는 `reverse/ms0083/image_decode.json`, `image_validation.json`이다.

## 검증 및 지원 범위

```powershell
python -m gspecific.ms0083.verify --workspace C:/work_han/workspace1
```

원본을 읽고 작업폴더 `.tmp`의 임시 복사본에서 추출·편집·기록·이미지 재포장을 시험한다.
검증 후 임시 복사본을 정리하고 `reverse/ms0083/tool_verification.json`에 결과를 남긴다.
실제 작업 중인 번역·PNG·kor 바이너리는 변경하지 않는다.

- TP 원문 재조립의 바이트 일치, 텍스트 +2바이트 확장과 분기·라벨 재배치.
- 원본 DLZ 313개 해제·재압축 왕복.
- XLE 116개 픽셀·팔레트 왕복과 수정 픽셀 시험.
- PAC 원문 재포장의 바이트 일치, 편집 멤버 재포장, 미편집 멤버 보존.
- 번역 유지, source metadata 변조·문자열 초과 거부, check-only의 바이너리 미기록.
- 검증 전후 원본 파일 해시 일치.

BTL의 PTN, BG/EFF 애니메이션, FACE/UNIT/CIP 등 raw 그래픽은 DLZ 해제만 가능하며 PNG 변환·재삽입 대상에 포함하지 않는다.
EXE UI 문자열 및 MACH/PILOT/WEAPON 이름은 이 TP 도구의 편집 대상이 아니다.
기능 검증은 파일 구조와 바이트·픽셀 수준이다. 에뮬레이터 전체 게임 진행 검증은 별도로 수행해야 한다.
