# 가챠맨 PC-98 유지보수 도구

코드 루트 `C:\work_han\translation`에서 실행한다. 기본 작업 폴더는
`C:\work_han\workspace4`이며 `--workspace`로 변경할 수 있다.

## 대사 편집과 기록

- `script-pc98/SC_*.DAT_pages.json`: 대사는 `blocks`, 화자명·선택지는 `entries`의 `translation`을 편집한다.
- `original`은 일본어 원문이며 원래 줄바꿈이 `\n`으로 표시된다. 수정하지 않는다.
- `BTLMES.DAT_lang.json`: 전투 문구를 편집한다. 빈 행·슬롯 번호는 유지한다.
- `CHR.DAT_lang.json`, `WEPON.DAT_lang.json`: 캐릭터·적·무기·공격 이름. 공백 포함 전각 10칸 이내다.
- `*_info.json`, 원본 `jpn-pc98`는 검증에 필요하므로 보존한다.
- 빈 번역과 `@keep`은 원본을 유지한다. 시나리오 번역의 `\n`은 수동 줄바꿈이다.

```powershell
python -m gspecific.gatchaman.write_scripts --check-only
python -m gspecific.gatchaman.write_scripts
```

전체 입력을 검증한 뒤 `kor-pc98`에 기록하고 `kor-pc98-dosbox-x`에도 복사한다.
`--no-sync-runtime`은 실행 폴더 복사를 생략한다. `--check-only`는 게임·세이브를
변경하지 않고 검증 보고서만 기록한다. 기본 문자표는 `font_table/font_table-kor-jin.json`이다.

일반 대사창은 18칸 × 4줄로 어절·문장부호 기준 줄바꿈한다. `「」`, `『』`가 열린
동안만 다음 줄을 한 칸 들여쓴다. 앞 블록에서 시작한 인용문의 연속도 처리한다.
전투 문구는 15칸 기준 글자 단위로 채우며, 인용문 다음 줄은 한 칸 들여쓴다.
일반 전투 문구는 다음 줄 첫 공백을 제거한다. 실행 중 이름·숫자와 결합되는
짧은 문구의 실제 시작 열은 정적 인코딩만으로 예측할 수 없다.

분기 주소·명령·원본 해시·버퍼 제한·저장 결과를 검증한다.
이름 DAT는 이름 필드 외의 능력치·인수 바이트가 같은지도 검사한다.
보고서는 작업 폴더의 `reverse/gaccha/lang_write_validation.json`에 기록한다.

## 사전 생성과 적용

```powershell
python -m gspecific.gatchaman.make_dialogue_dictionary
python -m gspecific.gatchaman.apply_dialogue_dictionary --dry-run
python -m gspecific.gatchaman.apply_dialogue_dictionary
python -m gspecific.gatchaman.write_scripts
```

생성기는 페이지 대사·화자명·선택지·전투 문구·고정 이름을 수집한다.
원문의 줄바꿈을 제외한 일본어 문자열을 정확히 비교한다. 문장부호가 다른 유사문은
별개 키다. `dictionary.json`은 전체 사전, `annoying.json`은 여러 번역 후보가 있는 항목이다.

적용기는 기본적으로 **`annoying.json`만** 읽는다. 비어 있지 않은 서로 다른 후보가
하나인 항목만 적용하고, 두 개 이상이면 건너뛴다. 기존 `dictionary.json`은 읽지 않는다.
`--dictionary <파일>`을 지정하면 해당 파일만 사용한다. 적용 전 전체 변경 배치를
인코더로 검증하며 JSON만 수정한다. DAT 반영에는 `write_scripts`를 실행한다.

생성기를 다시 실행하면 사전 두 파일이 재생성되므로 선택한 후보는 먼저 적용한다.
기존 사전을 덮어쓰지 않고 확인하려면 `--output-dir <별도 폴더>`를 사용한다.

## 이미지 추출과 인코딩

```powershell
python -m gspecific.gatchaman.decode_images --workspace C:/work_han/workspace4
python -m gspecific.gatchaman.encode_images --workspace C:/work_han/workspace4 C:/work_han/workspace4/binary_inputs-pc98/BASE_003.kor.png --check-only
python -m gspecific.gatchaman.encode_images --workspace C:/work_han/workspace4 C:/work_han/workspace4/binary_inputs-pc98/BASE_003.kor.png
```

APR은 원본 헤더·크기와 `RGB_000.RGB`의 16색 팔레트를 사용한다.
압축 후 다시 풀어 픽셀·팔레트가 같은지 검사한다. `--quantize`는 원본 팔레트로
색을 맞추며, `--resize`는 명시적으로 최근접 크기 변환을 허용한다.
결과는 원본 파일명으로 `kor-pc98`에 쓰고 별도 백업을 만들지 않는다.
이미지 도구는 실행 폴더에 자동 복사하지 않는다. 보관용 PNG는 `binary_inputs-pc98`에 둔다.

## 세이브 호환성

`write_scripts`는 실행 폴더의 기존 시나리오와 새 시나리오를 비교해, 확인 가능한
저장 체크포인트의 재개 주소를 보정한다. 진행 상태는 유지하고 주소 2바이트만 변경한다.
오래된 DAT에서 만든 것으로 판단되는 세이브는 추정 변경하지 않고 경고한다.

```powershell
python -m gspecific.gatchaman.save_compat --workspace C:/work_han/workspace4 --repair-slot 0
python -m gspecific.gatchaman.save_compat --workspace C:/work_han/workspace4 --repair-slot 0 --apply
```

첫 명령은 미리보기이며 두 번째만 세이브를 변경한다. 적용 전 게임을 종료한다.
지원하는 세이브 크기·모드·유일한 체크포인트를 검사하고, 다른 상태 바이트는 보존한다.

## 원본 추출 및 내부 모듈

- `prepare_scripts.py`: 원본 시나리오·전투 문구의 초기 추출과 구조 검증. 현재 페이지 번역 편집에는 실행할 필요가 없다.
- `prepare_exe_scripts.py`: EXE 고정 문자열 추출 및 검증.
- `dialogue.py`: JIS 워드 파싱, 원본 명령·주소 재배치.
- `dialogue_pages.py`, `page_storage.py`: 페이지 편집 형식·원문 표시·줄바꿈·분기 검증.
- `lang_encoding.py`, `fixed_names.py`, `battle_layout.py`: 문자표 인코딩과 이름·전투 문구 처리.
- `images.py`: 공통 Votoms APR 코덱과 가챠맨의 외부 팔레트 형식 연결.

테스트:

```powershell
python -m unittest discover -s tests -p "test_gaccha_*.py"
```

검증 범위는 파일 구조·문자·주소·픽셀과 지원되는 세이브 보정이다.
실제 폰트 표시·연출 타이밍·전체 게임 진행은 에뮬레이터에서 별도로 확인한다.
