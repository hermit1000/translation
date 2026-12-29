# 음수환몽 II PC-98 유지관리

명령은 `translation` 저장소에서 실행한다. `--workspace`는 게임 작업 폴더다. 추출 명령에는 반드시 지정하고, 빌드·정렬·렌더 명령에서 생략하면 현재 디렉터리를 사용한다.

## 기준 데이터

- 원본: `jpn-pc98/BB.EXE`, `BB1.NSX`–`BB4.NSX`.
- 최종 번역: `script-pc98/*_lang.json`. 이름과 말투 수정은 이 파일에서 한다. 과거 일회성 번역 스크립트를 다시 적용하지 않는다.
- 편집 이미지: `binary_inputs-pc98/*.kor.png`가 `image-pc98`의 편집 이미지보다 우선한다.
- UI 비트맵 폰트: 작업 폴더의 `ThinDungGeunMo.bmp`. 공유 `font_table-kor-jin.json`과 같은 16×16 배열을 사용한다.
- 출력: `kor-pc98`, 존재하는 경우 `kor-pc98-dosbox-x`에도 반영한다. 쓰기 전 에뮬레이터를 종료한다.

## 추출

```powershell
python -m gspecific.genmu2.extract_dialogue --workspace C:\work_han\workspace5
python -m gspecific.genmu2.extract_quiz_profile --workspace C:\work_han\workspace5
python -m gspecific.genmu2.extract_exe_text --workspace C:\work_han\workspace5
python -m gspecific.genmu2.decode_images --workspace C:\work_han\workspace5
```

기존 번역 JSON의 원문 정보가 바뀌면 추출·빌드를 중단한다.

## 대사 정렬

```powershell
python -m gspecific.genmu2.text_layout --workspace C:\work_han\workspace5
python -m gspecific.genmu2.text_layout --workspace C:\work_han\workspace5 --write
```

기본 실행은 변경 예정 수만 출력한다. `--write`로 번역 필드만 정렬한다. 빌드에도 같은 정렬 규칙을 적용한다.

- `CHRINT.DEF`: 반각 48칸, 명시적 CRLF, 화자 이름과 여는 괄호 폭만큼 들여쓰기.
- `VISUAL.DEF`: 반각 68칸, CRLF 없이 줄 끝 공백과 다음 줄 들여쓰기로 자동 줄바꿈.
- 한글·전각은 2칸, ASCII는 1칸. 너무 긴 단어는 오류로 알려 번역에서 직접 조정한다.
- 프로필 이름: 20칸 이하 단일 행. 긴 이름은 프로필에서만 축약하고 대사는 전체 이름을 유지한다.
- 휴이는 존댓말, 베릴·샤쿠렌은 반말. 일본어 청음/탁음 표기는 원문을 확인하여 편집하며 자동 일괄 치환하지 않는다.

## UI 재생성

```powershell
python -m gspecific.genmu2.render_ui --workspace C:\work_han\workspace5 --targets counters
python -m gspecific.genmu2.render_ui --workspace C:\work_han\workspace5 --targets genres
python -m gspecific.genmu2.render_ui --workspace C:\work_han\workspace5 --targets title
```

카운터 기본값은 `ThinDungGeunMo.bmp`, 오른쪽 1px 확장(`--stroke-right 1`), 아래쪽 1px 이동(`--offset-y 1`)이다. 원본의 팔레트 인덱스 15를 사용한다. `--font-bitmap`, `--font-table`로 입력을 바꿀 수 있다.

장르 버튼과 제목의 현재 글자 모양은 패키지의 `assets/BB1.NSX__JANLE.mask.png`(640×400), `assets/BB1.NSX__TITLE.mask.png`(209×50)에 보존되어 있다. 작업 폴더의 `binary_inputs-pc98`에 같은 이름의 마스크가 있으면 그 파일을 우선한다. 마스크는 검정 배경·흰색 획이며, `--genre-mask`, `--title-mask`로 경로를 바꿀 수 있다. 장르 글자를 새 TTF/OTF로 렌더할 때만 `--genre-font <글꼴 경로>`를 지정한다(24px). 기존 최종 이미지에서 복원한 기본 마스크는 현재 글자 모양을 정확히 재현한다.

제목에는 `BB1.NSX__TITLE.jpn.png`, `BB1.NSX__TITLE.bg.png`도 필요하다. 배경·최종 PNG와 사용자 지정 마스크는 `binary_inputs-pc98`에 둔다. 누락된 과거 외부 제목 원본은 더 이상 필요하지 않다.

## 전체 빌드와 선택 반영

```powershell
python -m gspecific.genmu2.encode_all --workspace C:\work_han\workspace5 --check
python -m gspecific.genmu2.encode_all --workspace C:\work_han\workspace5
python -m gspecific.genmu2.update --workspace C:\work_han\workspace5 --members CHRINT.DEF PROFILE.DEF QUIZ1.DAT --check
python -m gspecific.genmu2.update --workspace C:\work_han\workspace5 --members CHRINT.DEF PROFILE.DEF QUIZ1.DAT
python -m gspecific.genmu2.update --workspace C:\work_han\workspace5 --members BTL000.E16 BTL0TS.E16
python -m gspecific.genmu2.update --workspace C:\work_han\workspace5 --exe
```

전체 빌드는 원본에서 대사·퀴즈 포인터·편집 이미지·EXE 번역 슬롯을 재생성한다. 선택 반영은 현재 출력의 나머지 리소스를 유지한다. `--exe`는 현재 출력의 비번역 영역을 보존하고 번역 슬롯만 갱신한다. `--check`는 게임 출력 파일을 변경하지 않으며 검증용 파일은 `.tmp`에 남길 수 있다. 파일 잠금으로 쓰기를 실패하면 에뮬레이터 종료 후 같은 명령을 재실행한다.

문장부호 뒤 띄어쓰기를 정리할 때만 `python -m gspecific.genmu2.normalize_punctuation --workspace ...`를 실행한다. 이 명령은 번역 JSON을 수정하고 최초 백업을 남긴다.

## 검증

```powershell
python -m unittest discover -s gspecific/genmu2/tests -v
```

빌드는 원문 바이트·폰트 매핑·EXE 슬롯 크기·퀴즈 포인터·NSX 재구성을 검증한다. 화면 내 가독성과 실행 중 표시는 에뮬레이터에서 별도로 확인한다.
