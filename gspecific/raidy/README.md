# Raidy PC-98 한글화 도구

FD판의 HDD 설치본과 CD판을 지원한다. 게임 파일은 workspace에 두고,
Conda base 환경에서 실행한다. 기본 workspace는 코드 저장소 옆의 `workspace4`다.

## 자주 사용하는 명령

코드 폴더 `C:\work_han\translation`에서 실행한다. 기본 대상은 HD·CD 양쪽이다.

| 작업 | 명령 |
| --- | --- |
| 대사 추출·기존 번역 보존 | `python -m gspecific.raidy.prepare_scripts` |
| 대사·화자·EXE 메시지 인코딩 | `python -m gspecific.raidy.write_scripts` |
| 이미지 추출 | `python -m gspecific.raidy.decode_images` |
| 현재 한글 PNG 인코딩 | `python -m gspecific.raidy.write_images` |
| FD·CD 공용 사전 생성 | `python -m gspecific.raidy.make_dialogue_dictionary` |
| 사전 적용 전 검사 | `python -m gspecific.raidy.apply_dialogue_dictionary --dry-run` |
| 사전 번역 반영 | `python -m gspecific.raidy.apply_dialogue_dictionary --apply` |

`write_scripts`와 `write_images`는 `--check-only`로 게임 파일을 쓰지 않고 검증할 수 있다.
실제 쓰기 시 검증된 결과를 `kor-pc98[-cd]`에 저장하고
`kor-pc98-dosbox-x[-cd]`에 자동 복사한다. `--edition hd|cd|both`로 판본을 선택한다.
이미지 입력은 `binary_inputs-pc98/*.kor.png`만 사용한다.
`*.kor2.png`, `*.kor3.png`, `*.bg.png`는 비교·작업용이며 자동 반영하지 않는다.

## 코드 구성

| 파일 | 역할 |
| --- | --- |
| `prepare_scripts.py`, `write_scripts.py` | 대사 추출·인코딩 실행 진입점 |
| `scripts.py` | 아카이브, 스크립트 명령 해석, 문자열 추출, 주소 재배치 |
| `lang_encoding.py` | 글꼴 인코딩, 입력 검증, 전체 스크립트 재구성 |
| `text_rules.py` | 문장부호·문자열 조각·아이템 문구 정리, 줄바꿈·들여쓰기 |
| `menu_layout.py` | 시작 메뉴·엔딩 제목 중앙 정렬, 게임 메뉴·선택창 폭 검사 |
| `exe_messages.py` | EXE 내부 고정 길이 메시지 처리 |
| `cd/voice_captions.py` | CD 음성 분기에 자막 경로 추가 |
| `cd/voice_audio.py`, `cd/verify_voice_audio.py` | CD 음성 FIFO 보정·진단 |
| `cd/prepare_scripts.py`, `cd/write_scripts.py` | CD만 처리하는 기존 실행 진입점 |
| `image_codec.py` | MOG 압축 해제·압축 |
| `decode_images.py`, `write_images.py` | 이미지 추출·인코딩 실행 진입점 |
| `verify_scripts.py`, `verify_images.py` | 원본 x86 루틴과 결과 비교 |
| `localize_status.py`, `localize_parts_labels.py` | 상태·장비 UI 글자 제작 보조 도구 |
| `make_dialogue_dictionary.py`, `apply_dialogue_dictionary.py` | 공용 대사 사전 생성·적용 |
| `tests/` | 대사·사전·이미지 회귀 검사 |

기존 `lang_encoding`에서 가져오던 함수는 계속 사용할 수 있다.
코드 정리로 기존 실행 명령이나 출력 형식을 변경하지 않는다.

전체 회귀 검사는 원본 게임 자료가 있는 workspace에서 코드 폴더를
`PYTHONPATH`에 지정하고 실행한다.

```powershell
$env:PYTHONPATH = 'C:\work_han\translation'
Set-Location C:\work_han\workspace4
python -m unittest discover -s C:\work_han\translation\gspecific\raidy\tests -t C:\work_han\translation -v
```

## FD·CD 공용 대사 사전

`ms0083` 도구와 같은 `dictionary.json` / `annoying.json` 형식을 사용한다.
FD의 HDD 설치판(`edition: hd`)과 CD판의 스크립트, 화자 이름, 메뉴,
추출된 실행 파일 메시지를 원문이 정확히 같은 항목끼리 묶는다.
참조 위치에는 판본별 폴더·파일·ID를 기록한다. 공백과 `\n`도 구분한다.

코드 폴더 `C:\work_han\translation`에서 실행한다. 아래 두 방식 모두 지원한다.

```powershell
python -m gspecific.raidy.make_dialogue_dictionary
python gspecific/raidy/make_dialogue_dictionary.py
```

기본 출력은 `C:\work_han\workspace4\dictionary.json`(전체)과
`annoying.json`(번역 후보가 둘 이상인 원문)이다. `--workspace`,
`--output-dir`로 경로를 지정할 수 있다. 재생성하면 사전 파일을 덮어쓰므로
수정한 사전은 적용한 뒤 다시 생성한다.

`annoying.json`의 `translated` 배열을 원하는 번역 하나로 정리한다.
후보가 여러 개 남으면 자동으로 고르지 않는다. `count` 같은 통계 값은
편집하지 않아도 되며 적용 시에는 `translated` 배열만 사용한다.

```json
"동일한 원문": {
  "translated": ["통일할 번역"]
}
```

```powershell
python -m gspecific.raidy.apply_dialogue_dictionary --dry-run
python -m gspecific.raidy.apply_dialogue_dictionary --apply
# 전체 사전을 수정한 경우
python -m gspecific.raidy.apply_dialogue_dictionary --dictionary C:\work_han\workspace4\dictionary.json --dry-run
```

기본 입력은 workspace의 `annoying.json`이다. 비어 있지 않은 후보가 정확히
하나인 원문만 FD·CD의 모든 일치 항목에 적용한다. `@keep`도 사용할 수 있다.
두 판의 스크립트·폰트 인코딩·자막·메뉴·고정 메시지 길이를 메모리에서
검증한 뒤 번역 JSON만 저장한다. 하나라도 실패하면 번역 JSON을 저장하지 않는다.
Git으로 관리하므로 별도 JSON 백업은 만들지 않는다. 적용 결과는
`reverse/raidy/dictionary_apply_validation.json`에 기록한다.

게임 파일과 실행 폴더에 반영하려면 적용 후 기존 인코더를 실행한다.

```powershell
python -m gspecific.raidy.write_scripts
```

시작 메뉴와 음성/텍스트 선택 문구는 각 창의 가운데에 정렬한다.
게임 중 메뉴도 선택 박스 좌표는 유지하고 글자만 박스 중심에 맞춘다.
CD판의 가로 `세이브/로드/게임 종료` 줄은 세 개의 좌표 명령으로 나누어,
번역 글자 수가 달라도 뒤 항목의 위치가 밀리지 않게 한다.
아이템 이름·효과 설명은 원래 지우기 폭 208픽셀(전각 13자)을 유지한다.
지우기 폭을 넓히면 YES/NO 버튼까지 지워지므로 긴 설명은 짧게 번역한다.
`그럭저럭 회복합니다`는 `제법 회복합니다`, `상당히 회복합니다`는
`많이 회복합니다`로 정리하고 JSON을 백업한다. 인코딩 시 영역 초과도 검사한다.
장면의 세로 선택창도 번역된 최장 항목 뒤에 한 글자 여유를 둔다.
줄 끝 자동 줄바꿈과 스크립트의 명시적 줄바꿈이 중복되지 않도록 창 폭,
선택 박스의 오른쪽 끝, 닫을 때 배경 복원 폭을 함께 조정한다.
선택지 앞의 조건 설정(`4A`)이 없거나 여러 개 연속되는 메뉴도 같은 폭 보정을 적용한다.
좌표 고정 문구와 혼동하지 않도록 빠른 출력·세로 문자열·선택 입력 순서를 검사한다.

```powershell
python -m gspecific.raidy.prepare_scripts --workspace C:\work_han\workspace4
python -m gspecific.raidy.cd.prepare_scripts --workspace C:\work_han\workspace4
```

첫 명령은 두 판을, 두 번째 명령은 CD판만 추출한다.
`--edition hd`, `--edition cd`, `--edition both`로 대상을 지정할 수도 있다.

| 판본 | 원본 | 번역 작업본 |
| --- | --- | --- |
| FD/HDD | `jpn-pc98/ZSD00`, `ZVA.EXE` | `script-pc98/ZSD00_info.json`, `ZSD00_lang.json` |
| CD | `jpn-pc98-cd/ZSD`, `ZVA21.EXE` | `script-pc98-cd/ZSD_info.json`, `ZSD_lang.json` |

lang JSON은 `entries` 배열의 `id`, `kind`, `original`, `translation`을 사용한다.
번역자는 `translation`만 편집한다. CD판의 음성 대응 문자열에는 `voice`도 있다.
화면 대사 외에 선택지, 메뉴, 화자 이름, 층 표시를 함께 추출한다.
같은 대사가 여러 명령으로 나뉘면 항목을 나누고 원래 제어 코드는 info에 보존한다.
현재 원본에는 미해석 문자 토큰이 없다. 향후 `{raw:...}`가 나오면 해당 바이트를
보존한 항목이므로 검증 보고서의 사유를 확인한다.

기존 파일은 덮어쓰지 않는다. 기존 원문/메타데이터가 일치하면 번역을 보존하고,
원본이나 구조가 달라졌으면 중단한다. 모든 생성 텍스트는 UTF-8/CRLF다.

## 형식과 가변 길이 판단

두 판의 아카이브는 2바이트 디렉터리 길이와 16바이트 항목으로 구성된다.
각 항목은 12바이트 이름과 32비트 little-endian 시작 주소이며,
마지막 빈 이름 항목이 전체 파일 끝을 가리킨다.

9개 실행 스크립트는 7바이트 외피 뒤에 디코딩된 스크립트를 가진다.
디코딩 데이터의 처음 2바이트는 big-endian 코드 시작 위치이며,
그 뒤 16비트 라벨 주소는 코드 시작 위치를 기준으로 한다.
대사는 00 종료 문자열이며, 한 바이트 문자는 실행 파일의 전용 문자표로 표시한다.
따라서 문자열 길이 변경 시 라벨 주소표와 아카이브 주소를 다시 계산할 수 있다.
일반 문자열의 고정 슬롯 길이 제한은 없지만, 로더가 한 멤버를 최대 65535바이트
읽으므로 7바이트 외피를 포함한 크기 한계가 있다. 화면 배치와 글꼴은 별도 제약이다.

`KOM_F0`, `NAME_F0`는 별도 회전 인코딩의 00 종료 문자열 목록이다.
각 멤버의 외피, 원래 문자 바이트, 명령 경계, 라벨 주소를 info에 기록한다.
원본을 다시 인코딩했을 때 아카이브 전체가 일치하는지 검사한다.
또한 9개 스크립트마다 문자열을 2바이트 늘려 라벨 경계를 검사하고,
원래 길이로 복원했을 때 바이트가 일치하는지 확인한다.
크기가 바뀐 멤버를 묶었을 때 아카이브 시작/끝 주소도 검증한다.

검증 결과는 `reverse/raidy/hd/extraction_validation.json`과
`reverse/raidy/cd/extraction_validation.json`에 저장된다.
이 검사는 구조 검증이며 게임 내 줄바꿈이나 장면 진행을 보증하지 않는다.

## CD판 음성 및 자막

CD판의 음성 ID와 텍스트/음성 선택 분기를 info의 `voice_text_branches`에 기록한다.
음성 뒤 점프를 텍스트 라벨로 바꿀 수 있는 위치도 보존한다.
추출 단계에서는 분기를 수정하지 않는다. 재삽입 시 아래의 CD 자막 처리를 적용한다.

공통 구현은 `scripts.py`, 두 판의 추출 CLI는 `prepare_scripts.py`,
CD 전용 진입점은 `cd/prepare_scripts.py`다.

## 번역문 인코딩 및 실행 폴더 반영

```powershell
python -m gspecific.raidy.write_scripts --workspace C:\work_han\workspace4 --check-only
python -m gspecific.raidy.write_scripts --workspace C:\work_han\workspace4
python -m gspecific.raidy.cd.write_scripts --workspace C:\work_han\workspace4
```

공통 진입점의 기본 대상은 HD와 CD 두 판이다. `--edition hd|cd|both`로 선택한다.
검증 후 HD는 `kor-pc98/ZSD00`, CD는 `kor-pc98-cd/ZSD`에 저장하고,
각 `kor-pc98-dosbox-x` / `kor-pc98-dosbox-x-cd`에 같은 파일을 복사한다.
`--no-sync-runtime`으로 실행 폴더 복사를 생략할 수 있다.
`--check-only`는 번역 JSON, 글꼴, 게임 출력을 변경하지 않고 검증 보고서만 쓴다.
요청한 모든 판본이 검증을 통과한 뒤 출력한다. 원본 아카이브와 EXE는 수정하지 않는다.

기본 문자표는 `font_table/font_table-kor-jin.json`이며 `--font-table`로 변경한다.
판본별 `script-pc98[-cd]/custom_char.json`이 있으면 공용 FontTable에 함께 적용한다.
게임의 한 바이트 문자표와 충돌하지 않도록 번역의 공백·영문·문장 부호도
두 바이트 폰트 코드로 기록한다. 전각 영문/숫자는 대응하는 기본 글리프를 사용하고,
em dash는 같은 용도의 horizontal bar 글리프를 사용한다. 사용한 대응은 보고서에 남긴다.
빈 번역과 `@keep`은 원본 바이트를 유지한다. 미지원 글자나 허용하지 않은 제어 문자는
임의로 대체하지 않고 ID와 함께 오류를 보고한다. 원래 명령의 줄바꿈·화자·숫자 삽입은 유지한다.

가운뎃점 `・` 뒤에는 공백을 자동 추가하지 않고 번역 JSON의 간격을 유지한다.

화자 이름 `NAME_F0`는 예외로 10바이트와 종료 문자로 된 고정 칸에 복사된다.
이름의 ASCII 공백은 원래 직접 출력 루틴에 맞춰 1바이트/8픽셀로 보존하며,
전각 공백은 2바이트로 기록한다. 10바이트를 넘는 이름은 쓰기 전에 오류로 중단한다.

같은 줄에서 이어지는 문자열 조각이 `?`, `!`, `？`, `！`로 끝나고 다음
조각이 바로 붙는 경우에는 앞 조각의 번역 JSON 끝에 공백 하나를 추가한다.
입력 대기만 사이에 있는 경우도 포함한다. 명시적 줄바꿈·창 지우기·별도
명령이 있거나 이미 공백이 있으면 추가하지 않는다. 변경 전 JSON은 백업하며
`fragment_spacing_json_edits`에 변경 내역을 기록한다.

화자 이름 뒤 `「`로 시작하는 대사는 창의 폭과 이름의 5칸을 기준으로
이어지는 줄을 한 칸 들여쓴다. 명시적 줄바꿈과 자동 줄바꿈을 모두 계산하고,
줄 앞에 이미 반각/전각 공백이 있으면 추가하지 않는다. 아이템 설명과 선택지는
제외한다. 들여쓰기는 인코딩용 문자열에만 적용하고 번역 JSON에는 저장하지 않는다.
적용 내역은 `dialogue_indent_encoding_edits`에서 확인할 수 있다.
꺾쇠 `「`로 시작하지 않는 서술문은 반대로 각 줄 앞의 반각·전각 공백을
제거한다. 첫 줄, 원본 줄바꿈, 번역의 `\n`, 자동 줄바꿈을 모두 포함하며
줄 중간의 단어 사이 공백은 보존한다. 이 처리도 번역 JSON에는 저장하지 않는다.
창 폭은 `82` 명령과 `2B` 호출 대상의 창 설정 함수에서 구한다.
선택창 뒤에 큰 대사창 설정 함수를 호출하는 경우도 반영하므로,
직전에 등장한 선택창의 작은 폭을 대사 폭으로 잘못 적용하지 않는다.

일반 대사(opcode `70`)의 번역에는 JSON 줄바꿈 `\n`을 사용할 수 있다.

```json
"translation": "「첫 줄입니다.\n다음 줄입니다.」"
```

인코딩할 때 `00 06 FF`로 현재 문자열 종료·줄바꿈·다음 문자열 시작을 기록한다.
화자 대사의 다음 줄은 기존 들여쓰기 검사에 포함하며 이미 공백이 있으면 유지한다.
입력한 `\n`은 JSON에 보존하고 자동 들여쓰기만 출력 데이터에 적용한다.
`\\n`은 줄바꿈이 아니라 역슬래시와 n이라는 두 글자이므로 사용하지 않는다.
화자 이름, 좌표 고정 설명(opcode `71`), 메뉴에는 줄바꿈을 허용하지 않는다.

쉼표·마침표 다음 공백은 실제 인코딩이 두 바이트일 때 번역 JSON에서 제거한다.
인코더 자체가 공백을 제거하지 않는다. 변경 전 JSON은 `.tmp/raidy-encode/<판본>/`에
내용 해시를 붙여 백업하며, 항목별 수정 전후를 검증 보고서에 기록한다.

글꼴 비트맵은 현재 workspace의 `ThinDungGeunMo.bmp`를 우선 사용한다.
없으면 workspace의 상위 폴더에서 같은 파일을 찾아 복사한다.
`--font-bitmap`으로 원본 비트맵을 지정할 수 있다. 기존의 다른 workspace 글꼴은
덮어쓰지 않는다. 2048x2048 크기와 필요한 글리프의 범위/빈 칸 여부를 확인한다.
설정 파일의 `pc-98 anex86 font = ThinDungGeunMo.bmp`와 함께 사용한다.

### CD 음성 모드에서 자막 표시

기본 `--voice-text`는 다음 경로를 만든다.

- 음성 모드: 해당 번역문을 빠르게 표시 → 자막을 유지한 채 원래 음성 스트리밍 → 입력 대기 → 다음 장면.
- 텍스트 모드: 원래 텍스트 분기로 들어가 번역문만 표시한다. 음성 재생을 추가하지 않는다.

음성 스트리밍 명령 자체가 스크립트를 멈추므로, 자막을 먼저 그린다.
원래 텍스트 명령을 복제한 음성 전용 경로를 추가하고 복제본에서만 입력 대기를 제거한다.
원래 텍스트 경로의 입력 대기와 제어 코드는 그대로 둔다.
두 페이지로 나뉜 C029는 두 번째 지우기를 줄바꿈으로 바꿔 앞 자막이 사라지지 않게 한다.
음성 ID와 CD 데이터는 변경하지 않는다.
자막 그리기를 마친 뒤 음성 준비(66)와 스트리밍(67)을 원본처럼 연속 실행한다.
두 음성 명령 사이에는 자막 표시나 다른 처리를 넣지 않는다.
별도로 기본 `--voice-audio-fix`는 CD 실행 파일의 PCM86 초기화 순서를 보정한다.
원래 코드는 첫 16384개 음성 샘플을 FIFO에 채운 뒤 FIFO를 초기화하여,
DOSBox-X에서 짧은 대사의 앞부분이 사라지는 문제가 재현됐다.
4개 호출의 순서를 바꾸어 초기화 후 버퍼를 채우며 파일 크기와 다른 코드는 유지한다.
출력 `kor-pc98-cd/ZVA21.EXE`와 실행 폴더에만 적용한다. 원본 EXE는 보존한다.
`--no-voice-audio-fix`는 원래 음성 코드를 사용한다.

원본/수정본의 짧은 음성과 긴 음성을 에뮬레이터 창 없이 WAV로 비교할 수 있다.

```powershell
python -m gspecific.raidy.cd.verify_voice_audio
```

이 검사는 `.tmp/raidy-voice-audio`의 진단용 복사본을 사용하며 현재 게임은 건드리지 않는다.
결과는 `reverse/raidy/cd/voice_audio_validation.json`에 기록한다.
`--no-voice-text`를 사용하면 CD판도 기존 음성/텍스트 선택 동작을 유지한다.

아카이브 전체 바이트 왕복, 문자열/종료 코드, 명령 경계, 라벨, 65535바이트 멤버 한계,
새 자막 경로의 표시/음성/대기 순서와 저장/복사 해시를 검사한다.
`verify_scripts.py`는 Unicorn으로 원본 x86 라벨 해석 루틴을 실행한다.
회귀 검사는 실제 원본이 있는 workspace에서 다음처럼 실행한다.

```powershell
python -m unittest gspecific.raidy.tests.test_lang_encoding -v
```

결과는 `reverse/raidy/<hd|cd>/lang_write_validation.json`에 저장한다.
게임에서 실제 음성 재생, 한글 줄바꿈과 화면 넘김은 별도 실행 확인이 필요하다.

실행 파일에 내장된 저장 완료·쓰기 금지·디스크 안내 8개 문구도 함께 처리한다.
`script-pc98/ZVA.EXE_info.json`, `ZVA.EXE_lang.json` 및 CD판의
`script-pc98-cd/ZVA21.EXE_info.json`, `ZVA21.EXE_lang.json`을 사용하며,
처음 인코딩할 때 파일이 없으면 기본 한국어 번역으로 생성한다.
`translation`만 수정하고 원문·ID·고정 바이트 제한은 유지한다.
빈 번역과 `@keep`은 원래 메시지를 유지한다.
짧은 번역은 글꼴 공백으로 오른쪽을 채워 종료 코드와 뒤의 명령 위치를 보존한다.
동적으로 바뀌는 드라이브/디스크 문자 위치도 검증한다.
HD판의 `ZVA.EXE`와 CD판의 `ZVA21.EXE`를 출력 및 실행 폴더에 저장한다.
CD PCM86 음성 보정은 메시지를 인코딩한 뒤 함께 적용한다.

## 이미지 디코딩

```powershell
python -m gspecific.raidy.decode_images --workspace C:\work_han\workspace4
python -m gspecific.raidy.decode_images --edition cd --verify-loader all
```

현재 PC-98 실행판이 사용하는 HD판 `MOG00`~`MOG04`와 CD판 `MOG`를 처리한다.
두 판은 같은 MOG 압축 형식이다. 이미지별 64바이트 헤더에 크기, VRAM 위치,
BRG444 16색 팔레트가 있다. 압축은 8픽셀 폭의 세로 열마다 BRGI 4바이트 그룹을
복원한다. 리터럴, 앞선 그룹/열 참조, 평면 일부 교체 명령을 지원한다.
실행에 사용되지 않는 `temp/XMG` 등 다른 형식은 이 명령의 대상이 아니다.

공용 `module.pc98_image.planar`, `indexed`, `pillow_adapter`를 사용한다.
게임 전용 코덱은 `image_codec.py`, 추출/저장은 `decode_images.py`에 있다.
`--edition hd|cd|both`를 사용할 수 있다. 기본값은 두 판이다.

결과 경로는 `image-pc98/<아카이브>/`와 `image-pc98-cd/<아카이브>/`다.

```text
image-pc98-cd/MOG/
  000612.cmp.jpn.bin
  000612.pln.jpn.bin
  000612.idx.jpn.bin
  000612.meta.json
  png/BASE.jpn.png
```

압축 블록과 메타데이터는 원본 아카이브의 시작 오프셋을 사용한다.
PNG는 각 아카이브의 별도 `png` 폴더에 원래 리소스 이름으로 모은다.
원본 PNG는 16색 인덱스 이미지이며, 크기와 팔레트를 보존한다.
pln은 코덱이 복원하는 열 우선 BRGI 그룹 순서를 보존한다.
배열 주소는 `((x_byte * height + y) * 4) + plane`이다.
공용 변환을 위해 사용하는 임시 행 배열로 pln을 바꾸어 저장하지 않는다.

팔레트가 모두 검은색인 리소스는 실행 중 다른 화면의 팔레트를 사용할 수 있다.
이 경우 원래 검은 팔레트의 `*.jpn.png`를 유지하면서, 픽셀 구조 확인용
`*.preview.png`를 별도 16색 진단 팔레트로 만든다. preview는 원본 색상으로
간주하지 않는다. 메타데이터에 두 팔레트의 용도를 구분한다.

모든 이미지에서 압축 스트림 끝, 픽셀 크기/범위, planar 변환 왕복,
PNG 픽셀/팔레트 왕복 및 원본 아카이브 해시를 확인한다.
`verify_images.py`는 Unicorn으로 사용자 원본 EXE의 x86 압축 해제 명령을
직접 실행하여 Python 코덱의 출력과 비교한다. 실제 에뮬레이터 창은 열지 않는다.
기본 `--verify-loader sample`은 프레임·지도·UI 등 대표 리소스를 검사하고,
`all`은 전체 고유 이미지를 검사한다. `none`은 Unicorn 비교만 생략한다.
Unicorn은 원본 루틴 검증에만 필요하며 압축 해제 자체에는 필요하지 않다.

목록은 각 이미지 폴더의 `index.json`, 검증 보고서는
`reverse/raidy/<hd|cd>/image_validation.json`에 저장한다.
이 단계에서는 한글 PNG나 게임 바이너리를 만들지 않으며 실행 폴더도 변경하지 않는다.

## 한글 PNG 인코딩

```powershell
python -m gspecific.raidy.write_images --check-only
python -m gspecific.raidy.write_images
```

코드 폴더에서 실행해도 기본 작업 폴더는 `workspace4`다.
두 판 모두 `binary_inputs-pc98/*.kor.png`를 입력으로 사용한다.
예를 들어 `BASE.kor.png`는 각 판의 `BASE.MOG` 리소스를 교체한다.
HD판 `MOG00`~`MOG04`와 CD판 `MOG`에서 이름이 일치하는 모든 항목을 찾아,
각 판의 원본 아카이브를 기준으로 다시 묶고 시작/끝 오프셋을 갱신한다.
PNG 크기, 투명도와 원래 16색을 검사하며 팔레트 밖의 색을 임의 양자화하지 않는다.
RGB/RGBA PNG도 지원한다. 동일한 RGB인 원래 중복 팔레트 슬롯은 가능한 한 유지한다.

검증 후 변경된 아카이브만 `kor-pc98`, `kor-pc98-cd`에 저장하고
`kor-pc98-dosbox-x`, `kor-pc98-dosbox-x-cd`로 자동 복사한다.
대사 아카이브, 음성 실행 파일과 수정하지 않은 이미지 멤버는 유지한다.
`--edition hd|cd|both`와 `--no-sync-runtime`을 사용할 수 있다.
`--check-only`는 게임 파일/변환 자료를 쓰지 않고 보고서만 갱신한다.
두 판 모두 검증을 통과한 뒤 게임 아카이브를 저장한다.

압축/planar/index 한글 변환 자료는 `image-pc98[-cd]/<아카이브>/`에 저장한다.
최종 삽입 블록은 `binary_inputs-pc98[-cd]/<아카이브>/<원본오프셋>.cmp.kor.bin`이다.
변환 메타데이터의 encoded size와 재배치 주소도 갱신한다.
원본 EXE의 x86 디코더로 인코딩 결과를 다시 읽어 PNG 픽셀과 일치하는지 검사한다.
검증 보고서는 `reverse/raidy/<hd|cd>/image_write_validation.json`이다.

```powershell
python -m unittest gspecific.raidy.tests.test_image_encoding -v
```
