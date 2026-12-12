# Variable Geo 1·2 PC-98

편집 PNG 인코딩, 배경 타일 디코딩·역배치, 반각 출력 패치와 대사 포인터 관리 도구다. 공통 GEM/HEM/TOY 코덱은 `gspecific.steamhearts`를 함께 사용한다. 명령은 코드 폴더에서 실행하며 작업폴더를 인자로 지정한다. `jpn-pc98`는 읽기 전용 기준 원본이다.

## 이미지 encode / decode

| 용도 | 모듈 |
| --- | --- |
| VG1 GEM/HEM PNG 인코딩 | `encode_png_inputs` |
| VG1 전체 배경 → 원본 타일 역배치 | `stage_tiles` — 인코더가 호출 |
| VG2 HEM/TOY PNG 인코딩 | `vg2_encode_images` |
| VG2 ROUND 원본 배경 디코딩 | `vg2_decode_stage` |
| VG2 ROUND2/4 native PNG 역배치·인코딩 | `vg2_encode_rounds` |
| VG2 TOY5 읽기·원본 CPU 디코더 대조 | `analyze_vg2_toy` — 인코더가 사용하므로 유지 |

### 공통 이미지 디코딩

```powershell
python -m gspecific.steamhearts.decode_images --source C:\work_han\workspace1\jpn-pc98 --output C:\work_han\workspace1\image-pc98
python -m gspecific.variablegeo.analyze_vg2_toy C:\work_han\workspace1
```

공통 디코더는 PNG를 `image-pc98/png`에, 메타데이터와 중간 데이터는 리소스별 폴더에 저장한다. VG2 TOY5의 원본 종료 조건과 원본 CPU 디코더 일치 검증은 `analyze_vg2_toy`를 사용한다. 이 검증은 게임 파일을 수정하지 않는다.

### VG1 PNG 인코딩

```powershell
python -m gspecific.variablegeo.encode_png_inputs C:\work_han\workspace1
python -m gspecific.variablegeo.encode_png_inputs C:\work_han\workspace1 --publish
```

입력은 `binary_inputs-pc98/<원본명>/<원본명>.kor.png`, 출력은 같은 폴더의 원래 파일명이다. `--publish`는 검증된 바이너리를 `kor-pc98`에도 복사한다. CONFIGC.HEM의 선택 표시에는 기존 `binary_inputs-pc98/CONFIGC.SP2/CONFIGC.SP2`도 사용한다.

ROUND3/4에 `<이름>.stage.kor.png`가 있으면 전체 배경을 우선하여 원본 `jpn-pc98/<이름>.MP2`의 타일 위치로 역배치한다. 전체 배경을 편집하면 조각 PNG가 자동 갱신된다. MP2는 변경하지 않으며 공유 타일의 편집 내용이 서로 다르면 중단한다. 세로 표시 두 줄은 평균 후 원본 팔레트로 맞춘다.

### VG2 PNG·ROUND 인코딩

```powershell
python -m gspecific.variablegeo.vg2_encode_images C:\work_han\workspace1
python -m gspecific.variablegeo.vg2_decode_stage C:\work_han\workspace1 --file ROUND4.HEM
python -m gspecific.variablegeo.vg2_encode_rounds C:\work_han\workspace1
```

VG2 일반 이미지 입력은 `binary_inputs-pc98/**/*.kor.png`이며 파일명은 `<원본명>.kor.png`이다. 출력은 PNG와 같은 폴더의 원래 파일명이다. SDGCFGC.HEM을 인코딩할 때는 기존 `binary_inputs-pc98/SDGCFGC.SP2`를 검증한다. 오프닝 이름 TOY도 일반 이미지 인코더로 처리하므로 이름 전용 인코더는 필요 없다.

ROUND 인코더는 `binary_inputs-pc98/ROUND2.HEM.stage.native.kor.png`, `ROUND4.HEM.stage.native.kor.png`를 사용한다. native 입력이 없으면 해당 ROUND 원본을 복사하므로 편집 파일명을 확인한다. `--round 2` 또는 `--round 4`로 대상을 제한할 수 있다. MP2는 원본에서 읽으며 복사하거나 수정하지 않는다.

VG2 인코더는 게임 폴더에 직접 배포하지 않는다. 결과와 검증 보고서는 `binary_inputs-pc98` 및 `reverse/vg2`에서 확인한다.

## 반각 출력과 오프닝 JSON 패치

```powershell
python -m gspecific.variablegeo.opening_patch C:\work_han\workspace1 --apply
python -m gspecific.variablegeo.halfwidth_patch C:\work_han\workspace1 --apply
python -m gspecific.variablegeo.vg2_halfwidth C:\work_han\workspace1 --apply
```

`opening_patch`는 VG1 OP 키 입력 스킵·재생 완료 후 종료와 VGOPSW 일회 실행, HDVG.BAT의 VGOPSW → VGSW 순서를 설정한다. OP 확장은 JSON `zero_padding`으로 처리한다.

`halfwidth_patch`는 VG1 VG.EXE와 캐릭터 TXT의 공통 출력기를, `vg2_halfwidth`는 VG2 VG_CS.EXE·VG_KAO.EXE·VG_MENU.EXE의 출력기를 수정한다. jpn JSON에는 원본 바이트, kor JSON에는 변경 바이트를 기록하며 EXE는 직접 생성하지 않는다. 기존 번역과 EXE 크기·재배치 개수를 유지한다.

ASCII는 1바이트/8px, 전각은 2바이트/16px이다. 반각은 `|_`, `|A`, `|1`, `|,`, `|.`처럼 적는다. `|n`은 줄바꿈 제어이며 일반 반각 소문자 n으로 쓸 수 없다. 항목의 전체 바이트 길이는 주소 범위에 맞춘다. VG1 OP와 VG2 OP/ED·VG_VS는 반각 패치 대상이 아니다.

`verify_halfwidth`와 `verify_vg2_halfwidth`는 패치 도구가 호출하는 CPU 검증 코드다. 실행에는 `unicorn` 패키지가 필요하다. 실제 게임 화면 검증은 별도로 수행한다.

## VG2 대사 병합·포인터 갱신

`vg2_merge_introductions`는 자기소개와 다음 문장을, `vg2_merge_ending_names`는 엔딩 이름과 다음 문장을 처음 병합할 때 사용한다. 이미 병합한 작업본에 다시 실행하지 않는다. 기록은 `reverse/vg2/introduction_merge.json`과 `ending_name_merge.json`에 저장한다.

편집 후 NULL 위치가 달라졌다면 해당 기록을 사용하여 포인터를 다시 계산한다.

```powershell
python -m gspecific.variablegeo.vg2_refresh_intro_pointers C:\work_han\workspace1
python -m gspecific.variablegeo.vg2_refresh_intro_pointers C:\work_han\workspace1 --file VG_KAO.EXE
```

갱신기는 기록에 등록된 범위만 처리한다. 대사 바이트 길이와 실제 `Script.write_script` 결과를 검증하고 kor JSON의 포인터·주석을 갱신한다. 새로 병합한 범위는 별도 등록·검증이 필요하다.

## 정리 내역

일회성 타이틀·간판·이름 렌더링, 배경 마스크·복원 도구와 중복 이름 인코더 25개는 코드 폴더에서 제거했다. 원래 소스와 정리 목록은 작업폴더 `backup/vg_code_cleanup_20261212_162631_542177/manifest.json` 및 같은 폴더의 `gspecific/variablegeo/`에 보관한다. 편집 PNG·번역 JSON, 공용 Steam Hearts 코덱과 테스트는 유지한다.
