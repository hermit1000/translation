# MS0083 유지보수

일반적인 대사·이미지 추출과 기록은 상위 패키지의 README.md를 따른다.
TP 재조립은 dialogue.py, 이미지 처리는 archives.py → dlz.py → xle.py가 담당한다.

## 보조 도구

코드 저장소 C:/work_han/translation에서 실행한다.
작업 데이터와 보고서는 C:/work_han/workspace1을 사용한다.

| 도구 | 용도 |
| --- | --- |
| prepare_fixed_json.py | EXE 표시 문자열 및 MACH/PILOT/WEAPON 이름의 고정 주소 JSON 추출 |
| translate_batch.py | 번역 저장 전 인코딩·길이·제어 토큰 검사 공통 함수 |
| translate_lang.py | 기존 번역 재사용과 파일별 번역 적용 |
| audit_translations.py | 고정 주소·TP 번역, 원본 해시 및 기록 가능 여부 검사 |
| punctuation_review.py | 문장부호 후보 생성·검토·적용 |

```powershell
python -m gspecific.ms0083.maintenance.audit_translations
python -m gspecific.ms0083.maintenance.translate_lang show 1
```

추출·적용 명령은 작업 파일을 수정한다. 실행 인수는 각 도구의 main을 확인한다.
JSON 사전·패치·보고서·백업은 작업 폴더 reverse/ms0083에 둔다.
기능 검증은 상위 패키지의 verify 명령을 사용한다.

## 수정할 때 지켜야 할 포맷 규칙

- TP 전체는 8,192바이트 이하, 대사 문자열은 249바이트 이하이다.
- 0x2B 제목은 NUL을 제외하고 23바이트 이하이다.
- 명령 +1은 명령 길이이며, +2 하위 5비트는 인수 개수이다.
  변수 참조·인수 폭 마스크는 각각 ceil(인수 수 / 8)바이트이고 MSB부터 읽는다.
- 분기값 0~255는 라벨 번호이다. 고정 절대 주소는 명령 경계에 맞춰 재배치한다.
  다른 TP의 절대 주소 목적지는 지원하지 않으며 변수 인수는 보존한다.
- 이미지 계층은 PAC → FPACK → DLZ → XLE이다. DLZ 헤더는 13바이트이며
  +6의 uint16은 압축 payload 크기, +11의 uint16은 출력 크기다.
  16비트 LSB 우선 제어 비트를 사용하며, 16개를 소비하면 해당 데이터 처리 전에 다음 word를 읽는다.
  의미가 확정되지 않은 헤더 필드는 원본대로 보존한다.
- XLE +8/+10은 uint16 가로/세로, +12 flags의 bit 0은 48바이트 팔레트 유무,
  +14는 method이다. method 0은 4-plane byte-column 순회와 컬럼별 XOR 누적 및 RLE를 사용한다.
- 편집 PNG는 P 모드·인덱스 0~15·원래 크기·팔레트를 유지한다.
  팔레트 RGB 성분 순서는 잠정 해석이므로 기록 시 원본 팔레트 바이트를 보존한다.

## 검증

```powershell
python -B -m unittest discover -s tests -p 'test_ms0083*.py'
python -m gspecific.ms0083.verify --workspace C:/work_han/workspace1
```

파일 구조 검증과 실제 게임 진행 검증은 별도로 수행한다.
