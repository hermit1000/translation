# 노부나가의 야망 5 패왕전 본편 — PC-98

`nobu5`는 본편(workspace6), `nobu5pk`는 Powerup Kit(workspace5)용 코드다.
두 판본의 코덱이 같은 부분은 `nobu5pk`의 함수를 재사용하지만, 실행 파일의
주소와 레코드 정의는 본편 기준으로 관리한다.

저장소 루트에서 `python -m gspecific.nobu5.<명령>`으로 실행한다.
기본 작업 폴더는 저장소 옆의 `workspace6`이며 `--workspace`로 변경한다.
PK 자료가 필요한 명령은 `--pk-workspace`를 지원하고 기본값은 `workspace5`다.

## 공용 모듈

| 모듈 | 역할 |
| --- | --- |
| `common.py` | 기본 경로, UTF-8/CRLF JSON 입출력, 주소 정렬, 백업, 원시 바이트 패치의 겹침 검사 |
| `text_codec.py` | 외자 코드 인코딩·복원, 이름 표기 정리, 압축 표기 선택, null 채우기 |
| `records.py` | SN 성 레코드 173개의 위치·간격과 이름 추출 |
| `text_regions.py` | MAIN 인명·성명·공주 구조, 제어 코드 검사, 확인된 텍스트 범위 |

`records.py`의 SN 성 표는 `0x50F4`부터 `0x26`바이트 간격으로 173개이며,
이름 필드는 레코드의 `+6`, 최대 8바이트다. 추출·번역 보완·누락 조사가 같은 정의를 쓴다.

## 추출과 번역 보완

| 명령 | 역할 / 출력 |
| --- | --- |
| `extract_scripts` | 대사·구조화된 이름 추출. 초기 후보는 `script_init-pc98`, 선택한 원문은 `script-pc98`에 저장. 기존 파일은 기본적으로 보존 |
| `decode_graphics` | 본편 이미지 디코딩 및 오프닝 편집 자료 생성 |
| `restore_ext_words` | `0x:...# 원문` 중 외자 표기로 정확히 복원되는 항목을 JSON으로 복원 |
| `fill_names` | 이름 DB·기존 번역·PK 사전을 이용해 인명을 채우고 사용 가능한 null 범위를 검사 |
| `fill_regions` | PK MAIN·시나리오 번역과 지역 DB로 SN 성 이름 보완. 기존 번역 보존 |
| `sync_princess_names` | MAIN에서 확인한 역사상 공주 이름 12명을 SN1~SN3에 동기화 |
| `apply_pk_coverage` | 확인된 MAIN UI 4개와 SN 성 이름 보완. 임시 보고서 없이 재실행 가능. `--dry-run` 지원 |

번역 보완 명령은 jpn/kor JSON을 함께 관리하며 게임 바이너리는 만들지 않는다.
`extract_scripts`의 MAIN 선별은 PK 원문을 참고하며, PK 외자·이미지 코덱 재사용과
별도의 누락 조사는 서로 다른 작업이다.

```powershell
python -m gspecific.nobu5.apply_pk_coverage --dry-run
```

## 실행 코드 패치

| 명령 | 역할 |
| --- | --- |
| `patch_input_candidates` | 한글 입력 후보표·커서·마우스 선택 폭 |
| `patch_name_display` | 4바이트 이름의 공백 위치와 일부 가문명 외자 표기 |
| `patch_name_grant` | 일자배령의 성명 앞 공백 처리 |
| `patch_rename_full` | 성과 이름을 차례로 입력하는 개명 흐름 |
| `patch_court_names` | 조정 인물 3명의 이름 복원, 성명 사이 공백과 포인터 재배치 |
| `patch_disk_check` | 디스크 교환 검사 우회. JSON과 이미 존재하는 한국어 MAIN.EXE를 직접 수정 |

디스크 검사 명령을 제외한 위 명령은 JSON만 작성한다. 이름 패치에 필요한
실행 파일 확장은 `zero_padding` 메타데이터로 등록하고 일반 빌드에서 적용한다.
이미 다른 패치가 차지한 주소와 충돌하면 중단한다.

## 이미지와 오프닝

| 명령 | 역할 |
| --- | --- |
| `import_pk_images` | 원본 바이트가 유일하게 일치하는 PK 한국어 이미지 교체 자료와 JSON 등록을 가져오기 |
| `make_open_title` | 폰트로 편집용 제목 초안 생성. 사용자가 편집한 최종 PNG의 재생성 명령이 아님 |
| `encode_open_title` | 최종 PNG를 팔레트 이미지·컬러 블록·미리보기로 인코딩 |
| `patch_open_overlay` | 인덱스 이미지에서 24개 오프닝 마스크 프레임과 프레임 표 생성 |

오프닝 입력은 `binary_inputs-pc98/OPEN.DAT/title_joined.final.kor.png` 또는
`encode_open_title --input <PNG>`로 지정한 불투명 640×216 이미지다.
컬러 블록을 먼저 인코딩한 뒤 해당 인덱스 이미지로 마스크를 만든다.
두 명령은 기본적으로 편집 자료와 보고서를 생성하며, `--apply`를 붙이면
한국어 게임 파일과 교체용 JSON에도 적용한다. 팔레트 번호는 전환 도중 색에도
영향을 주므로 최종 RGB 색이 같아도 임의로 합치지 않는다.

## 필요할 때만 쓰는 PK 누락 조사

`audit_pk_coverage`는 본편/PK 원문과 현재 JSON의 주소 범위를 비교해
`PK_text_coverage_audit.json`을 작성한다. 번역 JSON이나 게임 파일은 수정하지 않는다.
현재 번역 작업이나 빌드 때마다 실행할 필요는 없다. 추가 누락이 의심될 때 사용한다.
후보에는 포인터가 우연히 글자로 읽힌 경우도 있으므로 곧바로 번역에 적용하지 않는다.

```powershell
python -m gspecific.nobu5.audit_pk_coverage --summary
```

## 검증

```powershell
python -m pytest tests/test_nobu5_text_regions.py tests/test_nobu5_name_grant.py tests/test_nobu5_full_rename.py tests/test_nobu5_script_repairs.py -q -p no:faulthandler
python -m ruff check gspecific/nobu5
python -m ruff format --check gspecific/nobu5
```

기계어 패치 테스트는 Unicorn이 설치되어 있으면 실행된다. 테스트는 합성한 데이터와
임시 파일을 사용하며 실제 작업 폴더의 번역이나 게임 파일을 빌드하지 않는다.
