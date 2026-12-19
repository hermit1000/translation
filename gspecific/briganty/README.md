# Briganty PC-98 대사 작업

Conda base에서 코드 폴더 `C:\work_han\translation`을 기준으로 실행한다.
모든 전용 CLI의 기본 작업폴더는 `workspace2`이며 `--workspace`로 변경한다.

## 코드 구성

| 파일 | 역할 |
| --- | --- |
| `paths.py` | 코드·작업폴더 공통 경로 |
| `dialogue.py` | SXT 문서 형식, 인코딩, 연결 대사·길이 검증 |
| `prepare_scripts.py` / `write_scripts.py` | SXT 추출·기록 |
| `prepare_exe_scripts.py` | EXE 고정 주소 문자열 추출 |
| `make_dialogue_dictionary.py` / `apply_dialogue_dictionary.py` | 동일 원문 번역 통일 |
| `translation_bundles.py` | AI 번역 묶음 내보내기·반영 |
| `module/compress/lzss_briganty.py` | 공통 `lzss:briganty` 압축·해제 구현 |

## 편집 형식

`script-pc98/*.SXT_lang.json`을 편집한다. 한 항목에서 원문과 번역을 함께 본다.
화자는 본문과 함께 `【이름】` 형태로 기록하며 괄호와 이름도 화면 폭에 포함한다.

```json
{
  "id": "text:00000",
  "original": "【ガディ】…………。",
  "translation": "【가디】…………。"
}
```

- `translation: ""`: 미번역. 원본 바이트를 보존한다.
- `translation: "@keep"`: 의도적으로 원문을 유지한다. 사전에도 이 선택을 공유할 수 있다.
- 일반 공백은 전각 공백으로 기록한다. 명시적 줄바꿈은 JSON 문자열의 `\n`으로 입력한다.
- 파일의 `limits.columns`칸을 채운 직후의 공백은 인코딩할 때만 생략한다. 번역 JSON의 띄어쓰기는
  유지하며, 화자와 앞선 대사 항목의 출력 위치 및 원본 줄바꿈 명령도 함께 고려한다.
  문장 내부 공백과 명시적 줄바꿈 뒤의 들여쓰기는 유지한다.
- `n/k/c/q`는 원본에서 보존한다. 번역문에 `|n`, `|q` 같은 바이트 명령을 넣지 않는다.
  번역문 내부의 `\n`은 게임의 줄바꿈 명령으로 변환한다.
- `*_info.json`은 원본 주소·바이트·해시를 가진 검증 자료이며 직접 편집하지 않는다.
- SXT는 `*_info.json`과 `*_lang.json`만 생성한다. 기존 `_kor.json`이 있으면
  최초 생성 시 번역을 가져오지만 `_jpn/_kor` 파일을 새로 만들지 않는다.
- `separator_before: "{_}"`는 원본 `0909` 연결 경계의 표시다. 번역 시 경계를
  출력하지 않고 이어지는 항목까지 합산하여 줄 수와 경계 공백을 계산한다.
  번역문 안에 `{_}`를 직접 넣지 않는다.

자료를 처음 생성하거나 원본과 대응 관계를 다시 확인할 때:

```powershell
python -m gspecific.briganty.prepare_scripts --workspace C:\work_han\workspace2
```

기존 lang 파일과 번역은 덮어쓰지 않는다. 원본 주소/내용이 달라지면 중단한다.
현재 SXT 대사 49개 파일, 2,299개 항목이다. EF.SXT는 리소스 정의이며
EV03AB.SXT, EV11AB.SXT, EV18.SXT는 기계어/데이터여서 제외한다.

## 길이와 표시 공간 검사

각 lang 파일의 `limits` 기본값은 다음과 같다.

```json
{
  "columns": 24,
  "rows": 4,
  "max_entry_bytes": 512,
  "max_file_bytes": 65520
}
```

24글자 × 4줄은 화면에서 확인한 기본 대사창에 대한 보수적인 편집 기준이다.
원본 엔진의 모든 창에 대한 하드웨어 한계라는 뜻은 아니다. 다른 크기의 창은
해당 파일의 limits를 실제 창에 맞게 확인해야 한다.
현재 35칸인 파일은 EV03A, EV0CA, EV0EA, EV11A, EV12A, EV14, EV20A,
EV21A, EV23A, EV25B.SXT다. 나머지는 기본 24칸을 사용한다.

새 번역은 화자·괄호·공백까지 포함하여 자동 줄바꿈 시 필요한 줄 수를 검사한다.
명시적 줄바꿈도 계산한다. 같은 창에 여러 원문 항목이 이어지는 경우 합산해서 검사한다.
현재 합산 경계는 원본의 `c` 또는 `q`다. 실행 파일에서 따로 변경하는 창 상태까지
재현하는 화면 시뮬레이터는 아니므로 게임 내 확인도 필요하다.

원래부터 4줄을 넘는 미번역 구간은 보존하고 검사 보고서에 표시한다. 수정한 구간이
설정된 표시 공간을 넘으면 오류로 중단한다. 512바이트는 항목별 안전 상한이며,
기본 창의 96글자 제한이 먼저 적용된다. 파일 전체의 해제 크기는 최대 65,520바이트다.
표시할 수 없는 문자, 잘못된 화자 괄호, 원본 불일치와 제어 명령 훼손도 검사한다.

```powershell
python -m gspecific.briganty.write_scripts --workspace C:\work_han\workspace2 --check-only
```

결과는 `reverse/briganty/lang_validation.json`에 저장한다. 모든 파일을 검사한 후에만
기록하므로 뒤쪽 파일에서 오류가 나면 앞쪽 게임 파일도 기록하지 않는다.
파일별 진행률과 빈 번역 수를 출력하며 `@keep`은 원문 유지로 별도 집계한다.

검사를 통과한 번역을 가변 길이 SXT로 기록할 때:

```powershell
python -m gspecific.briganty.write_scripts --workspace C:\work_han\workspace2
```

결과는 `kor-pc98/`에 저장한다. 번역한 본문을
재구성하여 `lzss:briganty`로 압축한다. 미번역 파일은 원본 압축 바이트까지 그대로 쓴다.
`kor-pc98-dosbox-x` 폴더가 이미 있으면, 생성 완료 후 `kor-pc98`의 모든 파일과
하위 폴더를 해당 실행 폴더에 덮어쓴다. 실행 폴더에만 있는 파일은 유지하며,
`--check-only`에서는 파일 생성과 복사를 하지 않는다.
이 흐름에서는 공통 `write_script_auto.py` 대신 위의 게임 전용 기록기를 사용한다.

## 동일 원문 번역의 수동 통일

Ballade의 make/apply 도구와 같은 방식으로 사용한다. 사전 적용은 자동 실행하지 않는다.
원문 전체가 정확히 같은 경우만 묶으며, 화자·공백·문장부호도 비교 대상이다.

먼저 lang에 입력한 번역들을 모은다.

```powershell
python -m gspecific.briganty.make_dialogue_dictionary --workspace C:\work_han\workspace2
```

- `dictionary.json`: 원문별 번역 후보, 출현 횟수와 파일/항목 참조.
- `annoying.json`: 후보가 여러 개인 원문. 빈 번역과 채워진 번역이 함께 있는 경우도 포함한다.

두 파일은 생성할 때 다시 작성된다. 수동으로 고른 후보를 계속 보관하려면
`chosen_dictionary.json` 같은 별도 파일에 저장하고 적용 시 `--dictionary`로 지정한다.

`annoying.json`의 `translated` 목록에 사용할 번역 하나만 남긴다.

```json
{
  "同じ原文": {
    "translated": ["사용할 번역 하나"]
  }
}
```

빈 문자열은 후보에서 제외한다. 서로 다른 비어 있지 않은 후보가 둘 이상 남으면
자동 선택하지 않는다. 사용자가 번역을 하나로 정하면 **기존 번역도 그 번역으로 덮어쓴다**.

미리 확인할 때:

```powershell
python -m gspecific.briganty.apply_dialogue_dictionary --workspace C:\work_han\workspace2 --dry-run
```

실제로 lang 파일에 적용할 때:

```powershell
python -m gspecific.briganty.apply_dialogue_dictionary --workspace C:\work_han\workspace2 --apply
```

기본 입력은 `annoying.json`이다. 전체 사전에서 유일한 번역을 적용하려면
`--dictionary C:\work_han\workspace2\dictionary.json`을 추가한다. Ballade 도구처럼
`--dry-run` 없이 실행하면 적용 모드다. 적용 전에 모든 대상의 문자·표시 공간·파일
크기와 원본 대응을 검사하며 하나라도 오류가 있으면 lang 파일을 기록하지 않는다.

## 검증 범위

### EXE 내장 문자열의 고정 주소 JSON

```powershell
python -m gspecific.briganty.prepare_exe_scripts
```

기본 workspace2의 EXE 초기 DS 데이터 영역에서 일본어 또는 전각 영문 제목을 포함한 NUL 종료 문자열을
선별해 `script-pc98/<파일명>.EXE_jpn.json` 및 `_kor.json` 쌍을 생성한다.
두 파일은 처음에는 같은 원문을 가지며 `_kor.json`을 번역한다. 주소는 압축 해제
주소가 아닌 원본 EXE 파일의 실제 오프셋이고 끝 주소도 포함한다.
1바이트 문자와 SXT형 명령 문자는 기존 공통 형식의 `|` 접두사로 보존하며,
NUL/CR/LF/TAB은 편집 구간에서 제외한다. 확인된 FE/FF 종료 대사도 추출한다.
기존 번역·수동 조정 주소·코드 패치는 유지하고 겹치지 않는 새 구간만 추가한다.
`--check-only`로 기록 없이 확인할 수 있다. 재실행 후 추가 항목은 검토해야 한다.
기계어 영역, 반각 영문만 있는 문자열, 메타문자 충돌 또는 비정상 바이트가 있는
문자열은 자동 선별 대상이 아니므로 이 결과가 모든 내장 문자열을 보장하지는 않는다.
번역은 원래 공간 안에서 처리해야 하며, 주소 이동이나 길이 확장은 별도 분석이 필요하다.
이 JSON들은 SXT 전용 `write_scripts.py`의 기록 대상에 포함되지 않는다.

압축 왕복, 원문 보존, 가변 길이 기록, 표시 공간과 바이트 한계, 사전 충돌 및
수동 덮어쓰기의 단위·통합 테스트가 있다. 실제 게임의 한글 폰트 표시와 장면 전환은
Neko에서 별도로 확인해야 한다. DOSBox-X에서는 원본에서도 전투 전환 문제가 관찰되었다.
VG_CS.EXE 내부에 직접 들어 있는 문자열은
이번 SXT 작업 형식에 포함하지 않는다.

## AI 번역용 통합 JSON

```powershell
python -m gspecific.briganty.translation_bundles export --workspace C:\work_han\workspace2 --target-entries 100
```

`workspace2/translation_bundles/bundle_001.json` 등의 묶음을 만든다. 파일별로 흩어진
lang 항목을 한 JSON에서 순서대로 볼 수 있다. 항목 수는 약 100개이며 원본의 `q`로
끝나는 대화 구간은 중간에 자르지 않는다. 긴 구간은 목표 항목 수를 넘어도 유지한다.
화자 분석은 별도 `workspace2/speaker_analysis.md`로 전달하며 묶음 JSON에 넣지 않는다.

AI에는 `bundle_*.json`의 **각 entries 안의 translation만** 채우도록 요청한다.
original, id, 대화 구간, 파일명, 제한값과 묶음 식별자는 그대로 유지한다.
`@keep`은 원문 유지, 빈 문자열은 미번역이다. `{` 같은 새 매크로나 `nkcq` 명령은
삽입하지 않는다. 화자 괄호와 이름도 번역문에 포함하고 파일별 `limits` 기준을 따른다.

`index.json`은 묶음별 항목 수와 원본 파일 목록이다. `_manifest.json`은 반영 검증에
필요한 원문 구조와 기존 번역의 기준 정보이므로 AI 편집 대상에서 제외하고 보관한다.
생성 명령은 내용이 있는 출력 폴더를 덮어쓰지 않는다. 다시 추출하려면 새로운
`--output-dir`을 지정한다.

채운 파일 하나를 먼저 검사하려면:

```powershell
python -m gspecific.briganty.translation_bundles import --workspace C:\work_han\workspace2 --input C:\work_han\workspace2\translation_bundles\bundle_001.json --dry-run
```

검사를 통과한 파일을 lang에 옮길 때는 `--dry-run`을 제거한다. 폴더 전체를 반영할 때:

```powershell
python -m gspecific.briganty.translation_bundles import --workspace C:\work_han\workspace2
```

비어 있지 않은 번역만 대응하는 lang의 파일명+항목 ID로 가져온다. 같은 문자열이라도
다른 항목에 자동 전파하지 않는다. 동일 원문 사전 적용은 별도로 수동 실행한다.
원문/ID 변조, 항목 누락, 중복 묶음, 잘못된 문자, 표시 공간과 파일 크기를 검사하며,
추출 뒤 lang에서 따로 수정한 번역과 충돌하면 덮어쓰지 않는다. 반영 작업 전체를 검사한
뒤에만 lang을 기록한다. 부분 번역과 일부 묶음만 가져오는 것도 지원한다.

결과/오류 보고서는 `reverse/briganty/bundle_import_report.json`이다. 가져오기는
lang만 수정하며 게임 바이너리는 쓰지 않는다. 이후 `write_scripts --check-only`로
다시 확인하고 `write_scripts`로 SXT를 생성한다.
