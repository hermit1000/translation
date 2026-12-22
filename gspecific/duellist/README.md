# The Queen of Duellist PC-98 유지보수

한글화 완료본의 번역·이미지 수정과 재기록 도구다. Conda base 환경에서 실행한다.
기본 작업 폴더는 `C:\work_han\workspace10`이며 `--workspace`로 변경한다.

## 번역 수정

`script-pc98/DUEL.EXE_lang.json`의 `translation`만 수정한다.
빈 문자열과 `@keep`은 원본 바이트를 유지한다. info JSON과 원문·ID·제한은 수정하지 않는다.

```powershell
python -m gspecific.duellist.write_scripts --check-only
python -m gspecific.duellist.write_scripts
```

`jpn-pc98/DUEL.EXE`를 기준으로 검증한 뒤 `kor-pc98`와 기존 `kor-pc98-dosbox-x`에
기록한다. `--no-sync-runtime`으로 실행 폴더 복사를 생략한다.
`--check-only`는 바이너리와 custom_char를 쓰지 않고 보고서만 갱신한다.

본편 대사·크레딧은 각각의 영역 안에서 재배치하고 공유 포인터를 갱신한다.
고정 UI는 인코딩 후 `limits.exact_bytes`를 유지한다. JSON의 `\n`은 F0 줄바꿈이며
제어 명령 자리표시자는 보존한다. 파워업판은 자동 분기하여 CRLF 줄바꿈과
크레딧 페이지·포인터를 유지하고 EXEPACK으로 재압축한다. 파워업판의 화면 폭·줄 수는 별도 검사하지 않는다.

기본 문자표는 `font_table/font_table-kor-jin.json`이며 `--font-table`로 변경한다.
추가 문자는 `script-pc98/custom_char.json`에 배정한다. 새 문자는 완성본의 글꼴
패치에서도 지원해야 한다. 기록기는 글꼴을 생성하지 않는다.
보고서는 `reverse/duellist/lang_write_validation.json`, `font_requirements.json`이다.

## 이미지 수정

완성된 `binary_inputs-pc98/**/*.kor.png`를 원본 크기·16색 팔레트를 유지해 편집한다.
RGB 입력도 원본 팔레트 색만 허용한다.

```powershell
python -m gspecific.duellist.write_images --check-only
python -m gspecific.duellist.write_images
```

픽셀·팔레트 왕복과 입력 버퍼 크기를 검사한 뒤 두 한글 출력 폴더에 기록한다.
`--no-sync-runtime`으로 실행 폴더 복사를 생략한다. PNG 옆 `*.kor.PX`와
`image-pc98/<원본 파일명>/` 비교 자료도 갱신한다.
보고서는 `reverse/duellist/image_write_validation.json`이다.
초기 소개문 합성 도구는 제거했으므로 문구 수정은 완성 PNG에 적용한다.

## 작업본 복구·검증

```powershell
python -m gspecific.duellist.prepare_scripts
python -m gspecific.duellist.decode_images
python -m gspecific.duellist.build_hdd
python -m unittest discover -s tests -p test_duellist_lang_encoding.py
python -m unittest discover -s tests -p test_agumix_px.py
```

추출기는 기존 번역을 보존하며 원본·메타데이터가 다르면 중단한다. 구형 본편 JSON은
번역을 이전한 뒤 중복 파일을 제거한다. 이미지 추출기는 원본 PX의 참고 자료를 생성한다.
`build_hdd`는 원본과 한글 출력으로 실행 폴더를 구성하고 기존 DUEL.DAT 설정을 보존한다.
수정 후에는 화면 배치와 실제 게임 진행도 확인한다.
