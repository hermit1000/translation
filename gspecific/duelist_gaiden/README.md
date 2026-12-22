# The Queen of Duellist Gaiden / Alpha PC-98 유지보수

한글화 완료본의 번역·이미지 수정과 재기록 도구다. Conda base 환경에서 실행한다.
기본 작업 폴더는 `C:\work_han\workspace11`이며 `--workspace`로 변경한다.
DGA.EXE가 있으면 α, DG.EXE만 있으면 외전으로 처리한다. 버전이 다른 JSON은 섞지 않는다.

## 번역 수정

가변 리소스는 `script-pc98/*_lang.json`의 `entries[].translation`, 고정 문구는
`DGA.EXE_kor.json` 또는 `DG.EXE_kor.json`을 수정한다. 빈 값, `@keep`, 원문과 같은 값은
원본 바이트를 유지한다. info JSON과 lang의 원문·주소·구조는 수정하지 않는다.

```powershell
python -m gspecific.duelist_gaiden.write_scripts --check-only
python -m gspecific.duelist_gaiden.write_scripts
```

`jpn-pc98`를 기준으로 검증하고 `kor-pc98`와 기존 `kor-pc98-dosbox-x`에 기록한다.
실행 폴더 복사는 `--no-sync-runtime`으로 생략한다. `--check-only`는 보고서만 쓴다.
보고서는 `reverse/duelist_gaiden/script_write_validation.json`이다.

| 입력 | 편집 시 제한 |
| --- | --- |
| MSG.BIN | α 대사 200개. 음성과 슬롯 순서를 보존하며 기존 해제 용량 안에서 재구성한다. ACMP 저장 크기는 커질 수 있다. |
| DEMO.TXL | α 소개문 8개. 멤버는 16바이트 정렬로 재배치한다. |
| STAFF.TXT | α 크레딧 10페이지. 본문에 `.` 페이지 구분과 `/` 종료 문자를 넣지 않는다. |
| READMEα.DOC | α 설명서 10페이지. 0C 페이지 구분과 1A 종료를 보존한다. |
| DGA.EXE | 해제 EXE의 끝주소 포함 범위를 사용하며 고정 바이트 수를 유지한다. |

EXE 고정 문구의 반각 문자는 `|` 접두어를 쓴다. 설명서 파일명 항목 `1A3E0=1A3EB`은
일반 문자열이며 기본 출력은 `readme_a.doc` / `README_A.DOC`다. 원본이 CP949 이름
`README꺙.DOC`로 저장되어 있어도 원본·JSON 이름은 유지한다. EXE 참조와 출력 이름은 함께 바꾼다.

메뉴 정렬은 `DGA.EXE_layout_kor.json`에서 수정한다. 키는 기존 고정 문구 주소,
값은 내용 폭(추가 메뉴 256, 캐릭터 목록 176픽셀)이다. 기존 공백과 인코딩 폭을 반영해 X 좌표를 조정한다.
기본 문자표는 `font_table/font_table-kor-jin.json`, 원문 검증용은 `font_table/font_table-jpn.json`이다.
`--font-table`, `--source-font-table`로 변경한다. `script-pc98/custom_char.json`은 읽기만 하며
없는 글자를 자동 배정하지 않는다. 글자 추가 시 완성본 출력기·글꼴 지원도 확인한다.

## 이미지 수정

완성된 `binary_inputs-pc98/*.kor.png`와 `TITLE.PXL/` 안의 멤버 PNG를 편집한다.
원본 크기·팔레트 색을 유지하고 투명 픽셀 대신 팔레트 배경색을 쓴다.

```powershell
python -m gspecific.duelist_gaiden.write_images
```

PX와 타이틀을 재인코딩하고 원본 DGA 디코더로 검증한 뒤 두 한글 출력 폴더와 비교 자료에 기록한다.
두 출력 폴더가 준비되어 있어야 한다. 검증용 디코더는 `jpn-pc98/DGA.EXE`에서 메모리로
해제하므로 별도의 분석 산출물이 필요 없다. 이미지 기록은 α용이다.
타이틀 RGB와 편집하지 않은 멤버 바이트를 유지한다.
보고서는 `reverse/duelist_gaiden/image_write_validation.json`이다.
초기 타이틀 합성·로고 시안·선택 화면 배경 합성·일회성 분석 도구는 제거했다.
완성 PNG를 수정하고 `write_images`로 반영한다. 네이티브 검증 함수는 `native_decoder.py`에 유지한다.

## 작업본 복구·검증

```powershell
python -m gspecific.duelist_gaiden.prepare_scripts
python -m gspecific.duelist_gaiden.decode_images --no-sprites
python -m unittest discover -s tests -p test_duelist_gaiden_validation.py
python -O -m unittest discover -s tests -p test_duelist_gaiden_validation.py
python -m unittest gspecific.duelist_gaiden.test_scripts -v
```

추출기는 기존 번역을 보존하며 원문·주소·구조가 바뀌면 중단한다. 이미지 자료는
`image-pc98/gaiden-alpha-static/`에 생성한다. 스프라이트도 필요하면 `--no-sprites`를 생략한다.
α+ 추출기 `decode_plus_images`는 일반 추출기가 사용하는 디코더도 포함한다.
합성 테스트는 원본 없이 실행한다. 통합 테스트는 외부 `workspace11`의 α 원본과
`workspace1`의 외전 원본이 필요하며 임시 복사본만 수정한다. 수정 후에는 화면과 실제 진행도 확인한다.
