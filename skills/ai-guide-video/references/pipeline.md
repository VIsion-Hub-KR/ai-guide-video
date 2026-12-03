# 가이드 영상 파이프라인 — 명령과 파일 형식

아래 경로의 `SK`는 이 스킬 폴더, `P`는 프로젝트 폴더다. 

## 준비

- OpenCV가 필요한 스크립트(`sync_render.py`, `sync_render2.py`, `cursor_track.py`, `blur_render.py`, `focus/plan_only.py`, `focus/check_output_marks.py`)는 별도 venv에서 실행한다.
  venv 예: `~/.cache/ai-guide-video/venv`
  `python3 -m venv ~/.cache/ai-guide-video/venv && ~/.cache/ai-guide-video/venv/bin/pip install opencv-python-headless numpy pillow`
- 글자 인식 실행 파일: `swiftc -O -o <bin>/ocr "$SK/scripts/edit/ocr.swift"`. `check_output_marks.py`·`secret_scan.py`는 환경 변수 `OCR_BIN`으로 이 파일을 찾는다.
- `scripts/dub/`의 스크립트는 같은 폴더의 `narrate.py`, `sync_render.py`를 가져다 쓰므로 함께 복사해 둔다. 실행 위치는 프로젝트의 `200 Work/나레이션/`이고 음성 캐시는 그 아래 `cache/`다.
- 음성 설정은 환경 변수로 준다: `ELEVENLABS_VOICE_ID`(필수, 본인 음성), `ELEVENLABS_MODEL_ID`(기본 `eleven_v4`). 키는 키체인 `elevenlabs-api-key`(`security add-generic-password -a "$USER" -s elevenlabs-api-key -w`) 또는 `ELEVENLABS_API_KEY`. seed 20261127. Whisper 모델 `~/.cache/whisper/models/ggml-large-v3-turbo.bin`, `whisper-cli` 필요.

## 촬영 (vmctl)

```bash
utmctl list; utmctl start <UUID>
swiftc -O -o vmctl "$SK/scripts/capture/vmctl.swift"
./vmctl preflight          # post=true ax=true 여야 함
./vmctl pos                # 현재 마우스 위치(복원용으로 저장)
screencapture -v -k -l <UTM창ID> "$P/200 Work/<편>_원본.mov" &   # 종료: kill -INT
./vmctl hover X Y 이동초 머무는초 | click X Y 이동초 | dclick X Y 이동초 | drag X1 Y1 X2 Y2 초 | key 키코드 횟수 간격 | wait 초
./vmctl type 간격초 글자...     # US 배열 ASCII만. 게스트 입력 소스 ABC
./vmctl type 0.05 "$(python3 "$SK/scripts/capture/ko2keys.py" 클로드연습)"   # 한글: 게스트 입력 소스 '한'
./vmctl combo cmd+space | combo cmd+shift+a | combo return | combo esc
```
- 좌표는 화면 포인트. 가로 1000 그리드 → 화면: `x*2.056`, `39 + y*2.056` (03편: UTM 창이 (0,39) 2056×1290일 때). 창 크기는 회차마다 다르다(12-02: 2056×1218). 매번 다시 잰다.
- 사용자 입력 감지 허용 오차 40포인트(2026-12-02 게스트 커서 보정이 19~23포인트까지 나와 15에서 올림). `ioreg -c IOHIDSystem`의 HIDIdleTime으로 입력 유휴를 확인한다.
- 화면 캡처: `screencapture -x -o -l <창ID> file.png` (확인용, 파일 시각을 장면표에 쓴다).

## 컷 편집 (scripts/edit)

```bash
ffmpeg -i 원본.mov -vf 'fps=4,scale=640:H:flags=area,format=gray' -f rawvideo -pix_fmt gray proxy.raw
python3 features.py proxy.raw H feats.npz
python3 novelty.py proxy.raw H feats.npz novel.npy        # 파일명은 <이름>_features.npz / <이름>_novel.npy 짝
python3 plan_cuts.py <이름>_features.npz <원본길이초> cuts.json '{"part": [시작, 끝]}'
python3 render.py 원본.mov cuts.json part masks.json|- 편집본.mp4 60
```
- 뺄 구간은 cuts.json의 kept 구간에서 빼고(경계는 features의 변화량으로 찾음), 보충 영상은 별도 part로 이어 붙인다. 편집 시각 대응표는 `cut_map.py`.

## 대본

- 장면표: 장면마다 `{"id","start","end","screen","narration"}` (편집본 시각). 시험 구간용 `scenes_*.jsonl`도 같은 형식.
- 초안 사전: `s(번호, "나레이션", "확인 필요"...)` → `build_review_03.py scenes.json draft.py script.jsonl 대본.md`.
- 말 속도는 초당 약 7.8자(실측 7.87).

## 더빙·싱크

```bash
python3 narrate.py tts scenes.jsonl <part> cache
<venv>/bin/python cursor_track.py 편집본.mp4 track.json
<venv>/bin/python sync_render2.py scenes.jsonl 편집본.mp4 cache focus.py track.json <out_dir> <버전>
python3 narrate.py verify <out_dir> <버전>
```
- focus.py 형식은 `examples/focus_example.py`. 좌표는 가로 1000 그리드, 편집 캔버스 = `3.165*값 + (336, 56)` (4096×2648 원본을 3840×2160에 넣은 경우).
- sync_render2 규칙: 강조는 구절 끝 +0.3초에 끄고 최소 0.7초 보인다(`MARK_TAIL`, `MARK_MIN`, 2026-11-28 사용자 지시. 2026-12-03까지 정본은 옛 값 1.0초·1.8초였다), 문장 사이에만 쉼, 배속 상한 2.0(문장 안 3.0), 장면 첫 문장에 다른 기준점이 있으면 장면 시작 기준점은 쓰지 않는다, 마우스 기준점은 장면 끝+5초까지 찾는다, 체류 0.3초 이상을 도착으로 본다.
- 과거 방식 `sync_render.py`(구절마다 말을 잘라 기다리게 함)는 더빙이 끊겨 반려됐다. 참고용으로만 둔다.

## 실패에서 배운 것

- v1: 장면 단위로만 멈춤 → 장면 안 클릭과 말이 어긋남.
- v3: 구절마다 말을 잘라 무음 14곳(최대 12초), 강조 41곳 중 39곳 확대 → "더빙이 계속 끊긴다", "확대 너무 많다".
- v4: 말 연속 + 영상 리타이밍 + 마우스 싱크 + 확대 5곳 → "많이 나아졌어".
- v5: 나열 항목에 네모칸을 하나씩 → 항목을 바로 알아볼 수 있게.

## Windows VM 녹화(4096×2460 crop)와 focus 자동 작성 — 2026-11-29 01편

- 캔버스: 원본 4096×2460을 3596×2160으로 줄여 좌우 122px 패드. 렌더 때 `SR_MAP=3.596,122,3.596,0 SR_CONTENT_X=122,3718` 환경 변수를 준다(기본값은 03의 4096×2648).
- 커서: `cursor_track.py <편집본> <track.json> <SK>/scripts/dub/cursor_win 1,0` (Windows 11 화살표). 01은 프레임 53%가 유효.
- focus를 손으로 좌표 찍지 않는다. 도구는 `$SK/scripts/focus/`에 있다(아래 "강조 지정" 절).
- 강조만 넣고 싱크를 안 걸면 46%가 엉뚱한 화면에 뜬다(01 첫 계획 24/52 어긋남). 강조마다 event 싱크를 거니 5/54로 줄었다.
- 기기 코드(예: 72NM-B3MDI)는 `sensitive_masks.py`가 kind "code"로 찾는다. 모자이크는 편집본에 먼저 입히고(`mosaic_render.py render`), 그 편집본으로 sync_render2를 돌린다.

## 2026-11-29 01·04·05 세 편에서 배운 것

- 강조 자동 종료(`sync_render2.py` mark_gone): 표시 0.5초 뒤, 상자 아래 원본 화면이 40% 넘게(40단계 이상) 바뀌고 무늬 상관이 0.6 미만이면 강조를 끈다. 01은 54곳 중 6곳, 04는 32곳 중 1곳, 05는 31곳 중 3곳이 클릭 뒤 맞게 꺼졌다.
  - 놓치는 경우(05에서 확인): 메뉴가 떠오르는 도중에 기준 화면을 잡은 경우, 옅은 회색 버튼이 흰 배경으로 바뀌는 경우. 개선 후보: 기준 프레임을 강조 시작 0.3초 뒤에 잡고, 밝기 평균 변화도 함께 본다.
- 덩어리 끝 무음: sync_render2는 마지막 기준점 뒤 남은 영상을 1배속 무음으로 붙인다. 05 C 덩어리 끝에서 21초 무음이 생겼다. 덩어리마다 자막 간격(>3초)과 끝 꼬리를 검사하고, 남는 영상은 컷에서 줄이거나 다음 덩어리로 넘긴다.
- R11 재전사: 영어 이름·파일 이름(Aside, Models, 실행.bat, ArkDownloader.exe)이 많은 장면은 Whisper가 한글 발음으로 적어 0.6~0.8로 떨어진다. 실패로 끝내지 말고 들린 문장을 대본과 맞춰 누락이 없는지 확인한다.
- 사용자가 영상 시각으로 장면을 말해도 실제 위치가 다를 수 있다(05 "8:18" → 디버깅은 9:15). 그 시각의 자막·화면을 먼저 확인하고, 해석을 보고에 밝힌다.

## 강조 지정 (scripts/focus) — 2026-12-03 스킬로 옮김

Windows 01편에서 만들고 Codex 01·02편에서 다듬은 도구를 공용으로 옮겼다. 원래 도구와 같은 입력으로 돌려 결과를 대조했다(Codex 02-1편, 02-2편 c1~c4: focus 파일·보고·커서 머묾·글자 검색 출력이 모두 같음).

- 실행 위치: 프로젝트 `200 Work/나레이션/`. 다른 곳이면 `GV_NARR_DIR=<그 폴더>`를 준다.
- 편 설정: 그 폴더의 `focus_parts.json` (형식: `references/examples/focus_parts_example.json`). 영상 경로, 캔버스 변환(kx, ox, ky, oy), 그리드 높이(gyh), OCR 파일·간격을 쓴다.
- 편집본을 1초 간격으로 글자 인식해 `더빙_<편>/ocr1s.jsonl`을 만든다(`ffmpeg -vf fps=1` → `ocr`). 커서 추적은 `더빙_<편>/track_<편>.json`.

```bash
python3 "$SK/scripts/focus/ocrfind.py" <편> t0 t1 검색어...           # 구간에서 글자 위치 찾기
python3 "$SK/scripts/focus/dwells.py" <편> scenes.jsonl                 # 장면별 커서 머문 곳과 그 자리 글자
python3 "$SK/scripts/focus/draft2spec.py" draft.jsonl --scenes scenes.jsonl --spec spec.py   # (선택) 초안 → 지정서
python3 "$SK/scripts/focus/build_focus.py" <편> scenes.jsonl spec.py focus.py
<venv>/bin/python "$SK/scripts/focus/plan_only.py" <편> scenes.jsonl focus.py   # 렌더 없이 길이·쉼·note, plan_check.json
python3 "$SK/scripts/focus/check_marks.py" <편> spec.py focus.py               # 표시 순간 상자 안 글자 확인
OCR_BIN=<bin>/ocr <venv>/bin/python "$SK/scripts/focus/check_output_marks.py" <편> plan_v<버전>.json <출력.mp4> spec.py   # 렌더 결과 확인
```
- 지정서 `S = [(장면, 구절, 검색어 또는 그리드 상자, 옵션)]`. 옵션: `sync`(마우스 도착), `mark`(box|circle), `t`(시각 힌트), `exact`, `near=(x,y)`, `evd`, `nosync`, `ev`(event 시각 직접). 그 밖에 `EVENTS`, `ZOOMS`.
- 시험(2026-12-03, Codex 02-2 c1): plan_only가 스킬 sync_render2로 계산 → 강조 62곳, check_marks 어긋남 0.
- `build_focus.py`는 `SKIP`·`MARK_END`·`MOSAIC`도 옮겨 쓰지만 스킬 sync_render2는 이 값을 읽지 않는다(경고만 낸다). 아래 "알려진 차이"를 본다.

## 덩어리 합치기와 최종 검사

```bash
python3 "$SK/scripts/dub/concat_chunks.py" 합본.mp4 덩어리1.mp4 덩어리2.mp4 ...   # 영상 무재인코딩, 음성 1회 인코딩, 자막 이어 붙임
python3 "$SK/scripts/dub/check_concat.py" 합본.mp4                               # 디코딩·음량·자막 겹침·이음새 화면
OCR_BIN=<bin>/ocr python3 "$SK/scripts/edit/secret_scan.py" 최종.mp4 <작업폴더> 2  # 이메일·전화번호·키 형태
python3 "$SK/scripts/edit/timemap.py" cuts.json <편> [명목시각...]               # 컷 합계 시각 → 실제 편집본 시각
```

## 2026-12-02 Mac Claude Code 가이드(01·02)에서 배운 것

- vmctl에 `type`(글자 입력)·`combo`(단축키)를 더했다. 수정키는 flagsChanged 이벤트로 보내야 UTM이 알아듣는다. 한글은 `ko2keys.py`.
- 입력이 틀리면("@" 대신 "2") 그 구간을 컷에서 뺀다. 2차 촬영으로 보충해 이어 붙였다(1차 1273.5초 + 2차 865.0초).
- 촬영 캡처 시각과 영상 시각의 차이는 화면 비교로 잰다(1차 −16.25초, 2차 −0.25초). 캡처 좌표 → 영상 좌표 변환도 새로 잰다(12-02: ×0.9645 + (65, 50)).
- 렌더 설정 예: `SR_MAP=3.4543,192.6,3.4543,43.5 SR_CONTENT_X=193,3647`.
- 메뉴편 v2에서 강조 176곳을 실제 프레임에 다시 연결했다. 메뉴가 닫힌 뒤 남는 강조, 툴팁을 가리킨 상자, 파일 목록·설정 제목 12곳을 고쳤다. 교훈은 SKILL.md 6절 "강조 위치 검증".

