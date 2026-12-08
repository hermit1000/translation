# Steam-Heart's PC-98 이미지 encode / decode

원본과 게임 실행 폴더는 직접 수정하지 않는다. 디코딩 PNG는 출력 폴더의 `png/`에 모으고, 중간 바이너리와 메타데이터는 리소스별 폴더에 보관한다.

## 구성

- `decode_images.py`: 디코딩 CLI
- `encode_images.py`: 편집 PNG 인코딩 CLI
- `image_codec.py`: TOY2/4/5, HOY, GEM/HEM, HP2, HAT 읽기
- `image_encode.py`: TOY5, HEM, HP2, HAT 쓰기 및 Huffman 압축
- `test_image_codec.py`, `test_image_encode.py`: 코덱 테스트

## 디코딩

```powershell
python -m gspecific.steamhearts.decode_images --source C:\work_han\workspace1\jpn-pc98 --output C:\work_han\workspace1\image-pc98
python -m gspecific.steamhearts.decode_images --source C:\work_han\workspace1\kor-pc98-mod --output C:\work_han\workspace1\image-pc98-mod --language kor
```

`--source`는 폴더 또는 단일 파일이다. HP2 팔레트가 필요하면 `--palette-source`로 GEM/HEM 파일을 지정한다. 동반 팔레트가 없으면 회색조 미리보기를 사용한다.

## 인코딩

편집 PNG는 `binary_inputs-pc98/<원본 파일명>/<원본 파일명>.kor.png`에 둔다. HP2 프레임은 `<원본 파일명>.0000.kor.png`처럼 번호를 붙인다. 원본 크기와 팔레트를 유지해야 한다.

```powershell
python -m gspecific.steamhearts.encode_images C:\work_han\workspace1 --file SH_CF.HEM --publish
python -m gspecific.steamhearts.encode_images C:\work_han\workspace1 --file SH_CFC.HP2 --publish
python -m gspecific.steamhearts.encode_images C:\work_han\workspace1 --file C01_3.TOY --publish
python -m gspecific.steamhearts.encode_images C:\work_han\workspace1 --file EDROLL.HAT --publish
python -m gspecific.steamhearts.encode_images C:\work_han\workspace1 --file EDC05.HOY --publish
```

`--file` 생략 시 SH_CF.HEM과 SH_CFC.HP2를 처리한다. `--publish`는 결과 바이너리를 `binary_inputs-pc98/<원본 파일명>/`에 복사한다. 게임 반영은 기존 `script-pc98`의 `binary_input`과 빌드 도구를 사용한다.

결과 PNG는 `image-pc98/png/*.encoded.kor.png`, 바이너리는 `image-pc98/<원본 파일명>/`에 생성된다. HOY는 내부 TOY5를 편집한 뒤 Huffman 압축한다. 다른 TOY 버전의 인코딩은 지원하지 않는다.

## 테스트

```powershell
python -m pytest gspecific/steamhearts/test_image_codec.py gspecific/steamhearts/test_image_encode.py -q
```

일회성 분석·패치 생성·폰트 렌더링·네이티브 검증 도구는 작업폴더 `backup/steamhearts_code_cleanup_20261208_212007/`에 백업했다. 기존 번역 JSON과 편집 PNG, 인코딩 바이너리는 유지한다.
