# Votoms PC-98 한글화 도구

## 현재 작업 흐름

Conda base에서 `C:\work_han\translation`을 작업 디렉터리로 사용한다.
작업본은 `script-pc98`, 최종 이미지 입력은 `binary_inputs-pc98/*.kor.png`다.
원본은 `jpn-pc98`에서 읽고, 결과는 `kor-pc98`에 쓴다.
실행 폴더 `kor-pc98-dosbox-x`가 있으면 기록기가 생성한 파일만 함께 복사한다.
세이브 파일 DATA와 DATA0~DATA5는 기록 대상이 아니다.

| 구분 | 추출 | 적용 |
| --- | --- | --- |
| DAT 대사, P*.TX·W*.TX 설명 | `prepare_scripts` | `write_scripts` |
| EXE 고정 문자열 | `prepare_exe_scripts` | `write_fixed_scripts` |
| 부품·무기·파일럿 이름, NAME.TBL | `prepare_fixed_scripts` | `write_fixed_scripts` |
| APR 이미지 | `decode_images` | `write_images` |
| 대사 사전 | `make_dialogue_dictionary` | `apply_dialogue_dictionary` |

위 모듈은 모두 `python -m gspecific.votoms.<모듈명>`으로 실행한다.
이미지 기록기는 작업폴더를 위치 인수로, 나머지 표의 모듈은 `--workspace`로 받는다.

```powershell
python -m gspecific.votoms.write_scripts --workspace C:\work_han\workspace2 --check-only
python -m gspecific.votoms.write_fixed_scripts --workspace C:\work_han\workspace2 --check-only
python -m gspecific.votoms.write_scripts --workspace C:\work_han\workspace2
python -m gspecific.votoms.write_fixed_scripts --workspace C:\work_han\workspace2
python -m gspecific.votoms.write_images C:\work_han\workspace2
```

## 줄 배치와 바이트 편집

일반 대사는 짝이 맞는 `「…」` 안에서만 23칸을 기준으로 다음 줄 첫 칸에
전각 공백을 넣는다. 여는 괄호도 한 칸이며 화자 이름과 괄호 밖 문구는 그대로 둔다.
이미 줄 첫 칸에 공백이 있으면 추가하지 않는다. `{0}` 등 동적 변수가 있는
항목 전체와 원문 유지 항목은 자동 들여쓰기에서 제외한다.

P*.TX·W*.TX는 한 줄 16칸이다. 본문을 이어 붙인 결과의 17·33·49번째 등
새 줄 첫 칸에 오는 공백은 인코딩할 때 제거한다. 같은 위치의 마침표·쉼표는
변경하지 않고 파일명, description ID, 줄 번호, 칸 번호를 경고로 출력한다.
이 처리는 JSON 번역문을 수정하지 않는다.

고정 주소 JSON은 시작 주소순으로 정렬한다. `0x:`는 원시 바이트이며 `#` 뒤는 주석이다.
세이브 목록 날짜 생성 코드는 MAIN.EXE의 분산된 네 바이트로 관리한다.

```json
{
  "10339=10339": "0x:90#세이브 목록 날짜 일 상위 바이트",
  "10349=10349": "0x:CD#세이브 목록 날짜 일 하위 바이트",
  "10359=10359": "0x:91#세이브 목록 날짜 차 상위 바이트",
  "10369=10369": "0x:F5#세이브 목록 날짜 차 하위 바이트"
}
```

이 값은 kor-jin 문자표의 `일차`다. 새로 저장할 때 적용되며 기존 DATA는 바꾸지 않는다.
별도의 날짜 패치 실행 단계는 없다.

NAME.TBL은 2바이트짜리 102칸과 마지막 EOF 0x1A로 구성된다.
`NAME.TBL_kor.json`에서 한글 85칸을 편집하고 구분용 비활성 칸과 마지막 기능·기호
5칸은 원시 바이트로 유지한다. JSON의 위치 주석은 1부터 시작하는 행·열이다.
문자를 변경하면 N_0·N_C의 같은 위치 이미지도 함께 수정해야 한다.

## 이미지 작업과 검증 범위

`decode_images`는 APR별 자료를 `image-pc98/<이름>.APR/`와 `image-pc98/png`에 보관한다.
`write_images`는 모든 `.kor.png`를 원본 팔레트와 크기로 검증한 뒤 원래 APR 이름으로
기록한다. 인코딩 후 재디코딩한 픽셀·팔레트와 저장 파일도 비교한다.

`localize_ui_images`, `localize_opening_dialogue`, `localize_opening_myeongjo`는
특정 이미지의 초기 번역본을 만드는 선택적 제작 도구다. 수동 수정한 KOR 이미지를
재생성할 수 있으므로 일반 적용 과정에서는 실행하지 않는다.
`localize_opening_myeongjo`라는 기존 모듈명은 호환성을 위해 유지하며 실제 글꼴은
`--font` 인수로 지정한다. 나눔고딕도 사용할 수 있다.
현재 이름 문자표와 타이틀의 최종 수정본은 작업폴더의 KOR PNG가 기준이다.

```powershell
python -m unittest discover -s tests -p "test_votoms_*.py"
```

자동 검증은 바이너리 구조, 바이트 보존, 이미지 왕복 변환과 줄 경계 처리에 대한 것이다.
게임 전체 진행이나 실제 이름 선택·저장·불러오기 동작을 보증하지 않는다.

## 대사 사전 생성과 적용

```powershell
python -m gspecific.votoms.make_dialogue_dictionary --workspace C:\work_han\workspace2
python -m gspecific.votoms.apply_dialogue_dictionary --workspace C:\work_han\workspace2 --dry-run
python -m gspecific.votoms.apply_dialogue_dictionary --workspace C:\work_han\workspace2 --apply
```

DAT/TX의 `*_lang.json`을 모아 작업폴더에 `dictionary.json`과 `annoying.json`을 만든다.
EXE와 고정 이름의 `*_kor.json`은 이 대사 사전에 포함하지 않는다.
각 원문 키에 서로 다른 번역 목록, 번역 종류 수 `count`, 출현 수 `reference`,
파일명과 항목 ID `references`를 기록한다. 번역이 다른 원문은 `annoying.json`에도 기록한다.
생성기를 재실행하면 두 사전 파일을 현재 대사 기준으로 다시 생성하므로 사전 편집 후에는 먼저 적용한다.

적용기는 기본적으로 `annoying.json`을 읽는다. 해당 원문의 `translated` 목록을 원하는 번역 하나로
정리한 뒤 실행한다. `--dictionary`로 다른 사전을 지정할 수 있다. 빈 후보를 제외하고
서로 다른 후보가 하나인 원문만 적용하며 기존 번역도 덮어쓴다. `@keep`은 원문 유지다.
모든 변경 파일의 원본 정보, 명령 자리표시자, 화자 표시, 선택지 길이,
DAT 크기와 TX 16×7 표시 한계를 재인코딩으로 검사한 뒤 JSON만 기록한다.
게임 바이너리에 반영하려면 기존 `gspecific.votoms.write_scripts`를 별도로 실행한다.

Conda base에서 코드 폴더 `C:\work_han\translation`을 기준으로 실행한다.

```powershell
python -m gspecific.votoms.prepare_scripts --workspace C:\work_han\workspace2
```

Votoms 전용 파서로 `[000]`으로 시작하는 DAT 72개와 TX 198개를 처리한다.
그 외 바이너리 DAT, EXE 내장 문자열, 이름·상태 데이터는 이번 추출 대상에 포함하지 않는다.
원본은 읽기만 하며 `script-pc98`에 원본 파일별 두 JSON을 만든다.

- `*_lang.json`: 번역 편집 대상. 각 항목의 `translation`만 수정한다.
- `*_info.json`: 원본 SHA-256, 바이트 범위, 원본 바이트, 동적 출력 명령을 보관한다. 직접 수정하지 않는다. `end`는 미포함 주소다.

```json
{
  "id": "dialogue:00002",
  "kind": "dialogue",
  "original": "<［キリコ］>「・・・{0}ｶ。」",
  "translation": "",
  "label": 16
}
```

`translation: ""`는 미번역이다. 화자 표시는 원문에 포함한다.
`{0}`, `{1}` 등은 원본의 이름·숫자 출력 명령 `@MPN`, `@MNO`, `@BTM`이다.
번역에서도 각 자리표시자를 유지한다. 실제 원본 명령은 info의 같은 항목 `commands`에서 확인한다.
분기·화면 명령을 사이에 둔 문장은 여러 항목으로 나뉠 수 있다.

대사 DAT의 라벨·조건문·제어 문자와 선택지의 `$` 구분자는 번역 항목 밖에 보존한다.
TX는 두 칸 이상 연속된 전각 공백을 배치 경계로 보고 본문·명칭을 나눠 추출한다.
배치 공백과 마지막 DOS EOF는 원본에 보존하며, 항목 양끝의 공백은 추출 범위에서 제외한다.

추출 결과는 대사 1,008개, 선택지 226개, 설명문·명칭 510개, 총 1,744개다.
선택지는 16문자 슬롯, DAT 전체는 32,000바이트를 편집 제한으로 기록한다.
대사창의 줄 수·폭과 TX 표시 한계는 아직 확정하지 않았다.

전체 문서를 검사한 뒤 새 파일만 생성한다. 재실행 시 기존 번역은 덮어쓰지 않으며,
원본이나 기존 JSON의 대응 정보가 달라지면 오류로 중단한다.
모든 원본의 CP932 왕복, 항목별 바이트 대응, 미번역 전체 파일 재구성의 바이트 일치,
공백 이외 일본어 텍스트의 추출 범위 포함 여부를 검사한다.
검사 보고서는 `reverse/votoms/script_audit.json`에 저장한다.

lang 추출과 DAT/TX 삽입기를 구현했다. 현재 인코딩은 공통 kor-jin 테이블을 사용한다.
Votoms 전용 폰트 생성·출력 패치와 게임 화면 검증은 별도 후속 작업이다.

```powershell
python -m unittest discover -s tests -p test_votoms_dialogue.py
```

## EXE 내장 문자열의 별도 추출

```powershell
python -m gspecific.votoms.prepare_exe_scripts --workspace C:\work_han\workspace2
```

`MAIN.EXE` 267개, `INSTALL.EXE` 25개, 총 292개 문자열을 공통 고정 주소 형식으로 추출한다.
출력은 `script-pc98/MAIN.EXE_jpn.json`, `MAIN.EXE_kor.json`,
`INSTALL.EXE_jpn.json`, `INSTALL.EXE_kor.json`이다. `_kor.json`만 번역한다.
이 자료는 DAT/TX의 lang 추출기와 독립적이며, EXE는 원문 바이트 영역 안에서 편집해야 한다.
주소는 EXE 파일의 실제 오프셋이며 `시작=끝`의 끝 주소도 포함한다.

게임의 MZ 시작 코드에서 초기 DS를 확인하고, 그 이후 데이터 영역에서 CP932 문자열을 선별한다.
일본어·전각 영문 메시지와 확인한 영문 UI·오류 메시지를 포함한다.
반각 가나→전각 히라가나 변환표, 스크립트 명령표, 파일명, 경로, 설치 시 생성하는 배치 명령은 제외한다.
일반 NUL 종료 문자와 설치 프로그램의 DOS `$` 구분자, TAB은 편집 범위 밖에 보존한다.
CR/LF는 편집 범위에 포함하며, 같은 종료 문자열 안에서 줄바꿈으로만 나뉜 기존 항목은 합친다.
`custom_char.json`에 `0A`와 `0D`의 1바이트 매핑이 필요하다. 현재 `0A=␂`, `0D=␍`이며
JSON에서는 각각 `|␂`, `|␍`로 표현한다. CRLF는 `|␍|␂`다.
원본 범위를 새 범위에 대응시켜 번역과 그 바이트 위치를 보존하며, 주소 길이는 정확히 일치해야 한다.
합친 항목 안의 중간 위치를 참조하는 코드도 고려해, 각 기존 항목의 바이트 길이를 유지해야 한다.
영문 약어 및 내부 진단 문구도 포함되므로 실제로 번역할 항목은 선택할 수 있다.

공통 형식에 맞춰 1바이트 문자는 `|` 접두사로 표시한다. 예를 들어 `%d`는 `|%|d`다.
이 접두사와 `%d`, `%s`, `%4d` 등 서식 토큰은 유지해야 한다.
항목별 원본 바이트·최대 바이트 수·서식 토큰과 EXE SHA-256은
`reverse/votoms/exe_script_audit.json`에서 확인한다.

기존 `_kor.json`의 번역은 재추출해도 보존하며 원문 불일치나 부분 중첩은 오류로 처리한다.
`--check-only`를 붙이면 파일을 쓰지 않고 확인한다.
검증한 추출 항목은 공통 폰트 테이블로 다시 인코딩해 원본 바이트와 일치한다.
기계어 영역의 임의 바이트나 알 수 없는 종료 방식까지 전부 문자열로 간주하는 추출은 하지 않는다.
이 검사는 원본 바이트와 편집 범위를 확인한다. 실제 화면 확인은 별도 실행 과정이다.

```powershell
python -m unittest discover -s tests -p test_votoms_exe_scripts.py
```

원본 EXE의 영문·진단 문자열에는 0x20 반각 공백이 사용된다. 공통 JSON에서는 `|_`다.
접두사 없는 `_`는 0x8140 전각 공백이다. 16×16 문자열 출력의 일부 경로는 0x20을
문자로 출력하거나 한 칸 전진하지 않고 건너뛰므로, 전각 공백을 일괄적으로 반각으로 바꾸면 안 된다.

## 반각 가나의 실제 표시

DAT 대사와 선택지에서는 저장 바이트 0xB1~0xDD를 그대로 반각 표시하지 않는다.
`MAIN.EXE` 파일 오프셋 `0xDDD7`~`0xDE10`에서 해당 바이트에 0x4F를 더한
8비트 인덱스로 DS:0xA8의 2바이트 표를 참조하고, 변환한 Shift-JIS를
JIS 글꼴 코드로 바꾸어 일반 전각 문자와 같은 출력 함수로 전달한다.
선택지에도 `0xF592`~`0xF5D8`에서 같은 변환을 적용한다.

예: 저장된 `ｶﾗﾓ` (`B6 D7 D3`)는 전각 히라가나 `からも`
(`82A9 82E7 82E0`)를 선택한다. 따라서 반각 가나 1바이트도 표시할 때는 전각 한 칸이다.
이것은 파일을 2바이트로 재작성하는 과정이 아니라 출력 시의 변환이다.
이 범위 밖의 모든 1바이트 문자나 모든 리소스가 같은 경로를 사용한다고 간주하면 안 된다.

추출 JSON의 `original`은 파일의 CP932 원문을 그대로 유지하므로 반각 가나로 보인다.
이 보존 형식은 유효하지만 실제 표시 폭을 바이트 수나 반각 유니코드 폭으로 계산하면 안 된다.
본문의 표시 공간 검증과 한글 삽입은 이 변환 경로를 고려해 구현해야 한다.
2바이트 한글 코드로 치환할 때는 출력 칸 수가 같아도 파일 바이트 수는 증가한다.
매핑 조사 자료는 `reverse/votoms/kana_display_mapping.json`에 보관한다.

## APR 이미지 디코딩

```powershell
python -m gspecific.votoms.decode_images --workspace C:\work_han\workspace2
```

공통 순수 코덱 `module.pc98_image.formats.votoms_apr`로 APR 515개를 디코딩한다.
플레인별 압축 경계·출력 크기를 검사하고, 공통 planar 변환기의 인덱스→planar 왕복과
저장 PNG의 픽셀 인덱스 일치를 확인한다. 원본 planar는 각 플레인 안에서 열 우선인
`plane-major-column`으로 보존한다. 팔레트는 파일의 RGB 4비트 성분을 17배 확장한다.

```text
image-pc98/B00.APR/
  B00.jpn.APR
  B00.pln.jpn.bin
  B00.idx.jpn.bin
  B00.jpn.png
  B00.meta.json
image-pc98/png/
  B00.jpn.png
image-pc98/decode_report.json
```

`png`는 확인용 PNG 복사본 모음이며, 원본별 폴더에도 같은 PNG를 둔다.
기존 산출물이 생성 결과와 다르면 덮어쓰지 않고 오류로 중단한다.
`.kor.png` 등 편집본은 생성·수정하지 않는다. ICN은 별도 UI 메타데이터이며 APR 이미지로 처리하지 않는다.

```powershell
python -m unittest discover -s tests -p test_votoms_apr.py
```

## 현재 공통 기록 경로의 검증

```powershell
python -m gspecific.votoms.verify_writes --workspace C:\work_han\workspace2
```

공통 `Script.write_script`를 실제 원본의 메모리 복사본에 실행하고 문장별 인코딩 바이트,
원문 대응, 고정 주소 길이, 편집 범위 밖의 바이트 보존과 기존 `kor-pc98` 결과 일치를 검사한다.
출력은 `reverse/votoms/write_verification/`이며 원본·번역 JSON·배포 및 실행 폴더는 수정하지 않는다.
기존 검증 출력이 달라지면 덮어쓰지 않고 중단한다.
보고서는 `reverse/votoms/write_verification.json`이다.

현재 한국어 폰트 테이블은 공통 `font_table-kor-jin.json`이다. 문장 길이가 맞더라도
테이블에 없는 전각 영문·숫자·기호가 있으면 공통 기록기가 해당 문장 전체를 건너뛴다.
이번 검증에서 MAIN.EXE는 231/267개 기록, 36개 건너뜀을 확인했다.
INSTALL.EXE는 아직 일본어이므로 25개 모두 건너뛰고 원본이 유지된다.
lang 파일 270개/1,744개 항목은 공통 기록기의 입력 대상이 아니며 아래 전용 삽입기를 사용한다.
이 검증은 Votoms의 한글 폰트 표시 가능 여부를 보증하지 않는다.

## lang 인코딩 및 파일 적용

```powershell
python -m gspecific.votoms.write_scripts --workspace C:\work_han\workspace2 --check-only
python -m gspecific.votoms.write_scripts --workspace C:\work_han\workspace2
```

기본 목적지 문자표는 `font_table/font_table-kor-jin.json`과 작업폴더의 `custom_char.json`이다.
다른 표는 `--font-table`로 지정한다. 공백은 2바이트 전각 공백으로 변환하고,
전각 영문·숫자·기호는 필요할 때 NFKC 대응 문자를 찾아 같은 전각 코드로 기록한다.
lang 문자열의 일반 영문·숫자·문장부호도 2바이트 글리프로 인코딩하므로
스크립트의 ASCII 명령으로 잘못 실행되지 않는다. 단, 화자 앞뒤의 `<`와 `>`는
실제 출력 모드 명령이므로 원래처럼 1바이트를 유지한다.
`{0}` 등의 자리표시자는 info에 보관된 원본 명령 바이트로 복원한다.
현재 일반 번역문 안의 임의 줄바꿈·탭·새 제어 매크로는 허용하지 않는다.

DAT는 원본의 비대사 영역을 그대로 복사하고 번역 부분만 가변 길이로 교체한다.
라벨·분기·제어문을 보존하며 최대 32,000바이트, 선택지 16문자 제한을 검사한다.
빈 번역과 `@keep`은 원본 바이트를 유지한다.

TX의 실제 표시 구조는 MAIN.EXE `0x16271`~`0x1639B`에서 확인했다.
0x200바이트를 읽고,앞부분의 32바이트씩 7개 행을 16글자씩 표시한다.
따라서 설명 본문은 16×7=112글자,224바이트 이내로 이어 붙여 기록하고 남는 부분을
전각 공백으로 채운다. 문단마다 별도 행을 강제하지 않고 16글자 단위로 자동 배치한다.
224~511바이트의 원본 패딩은 그대로 보존한다. 파일 뒤쪽의 괄호 명칭은
게임이 읽는 512바이트 밖에 있으므로 별도로 가변 길이로 기록하며 마지막 EOF 0x1A를 유지한다.

기록 전 모든 문서의 원본 SHA-256·ID·원문·범위·자리표시자·허용 문자·크기를 검사한다.
미번역 상태로 재구성하면 원본과 완전히 같은지도 모든 파일에서 확인한다.
전체 검사가 통과한 뒤에만 `kor-pc98`에 DAT 72개와 TX 198개를 쓴다.
실행 폴더가 있으면 이번에 생성한 DAT/TX만 `kor-pc98-dosbox-x`에 복사한다.
복사를 원하지 않으면 `--no-sync-runtime`을 사용한다.
EXE나 폰트 파일은 이 삽입기에서 변경하지 않는다.

적용 후 디스크에서 다시 읽어 각 번역 영역과 전체 파일 바이트를 검증한다.
검증 보고서는 `reverse/votoms/lang_write_validation.json`이다.
현재 적용 결과는 270개 파일/1,744개 항목이며 실행 폴더의 270개 복사본까지 일치한다.
이것은 파일 인코딩·기록 검증이다. kor-jin에 대응하는 글꼴을 사용하는 실행 환경이
필요하며, 실제 표시와 전체 게임 진행은 별도 검증 대상이다.

```powershell
python -m unittest discover -s tests -p test_votoms_lang_encoding.py
```

## 누락된 고정 이름과 EXE 문구

```powershell
python -m gspecific.votoms.prepare_fixed_scripts --workspace C:\work_han\workspace2
python -m gspecific.votoms.write_fixed_scripts --workspace C:\work_han\workspace2 --check-only
python -m gspecific.votoms.write_fixed_scripts --workspace C:\work_han\workspace2
```

PARTS.DAT·WEAPON.DAT는 48바이트 레코드의 첫 32바이트가 이름이다.
PIROT.DAT는 696바이트 레코드의 첫 20바이트,파일럿 프리셋 `.P`는 파일 선두 20바이트다.
전용 추출기로 29개 파일에서 556개 이름을 공통 `_jpn.json`/`_kor.json` 쌍으로 준비한다.
`D:` 등 계열 접두사는 유지한다. 이름은 각 영역의 길이 안에서 번역하고 나머지를
명시적 NUL `|␀`로 채운다. 따라서 능력치·장비와 다음 레코드는 밀리지 않는다.
이미 편집한 번역은 재추출 시 보존하며 원문이 그대로 남은 이름만 초깃값으로 번역한다.

전용 고정 주소 기록기는 EXE 2개와 위 이름 파일 29개, NAME.TBL을 검사한다.
현재 작업본은 총 32개 파일과 954개 항목이며 EXE 날짜 생성 바이트 4개를 포함한다.
길이뿐 아니라 문자표 지원과 실제 전체 기록 수를 확인하여 일부 문장이 조용히 건너뛰어지면 중단한다.
모든 파일 검사를 마친 뒤 `kor-pc98`와 실행 폴더에 적용하고 디스크에서 다시 읽어 검증한다.
`--no-sync-runtime`으로 실행 폴더 복사를 생략할 수 있다.
현재 MAIN.EXE는 일반 문자열 267개와 날짜 생성 바이트 4개를 기록하며,
INSTALL.EXE의 미번역 문구도 번역하여 25개 모두 기록한다.

수치 영역과 원본 파일은 그대로 유지한다. DATA0~5의 저장 데이터,DISKA~D의 디스크 ID,
`.P`의 0x2B8 이후 개발 메모는 수정하지 않는다. 이름 입력 코드는 NAME.TBL JSON에서
관리하고, 이미지 속 글자는 별도 KOR PNG로 관리한다.
기존 세이브에 저장된 NPC 이름은 이 작업으로 바뀌지 않는다.
보고서는 `reverse/votoms/fixed_write_validation.json`과 `text_coverage.json`이다.

```powershell
python -m unittest discover -s tests -p test_votoms_fixed_scripts.py
```
