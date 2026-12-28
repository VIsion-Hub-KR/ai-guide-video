# AI 가이드 영상 제작 (ai-guide-video)

AI가 소프트웨어 사용법 가이드 영상을 처음부터 끝까지 만드는 스킬입니다. Claude Code와 Codex에서 씁니다.

- 가상 컴퓨터(UTM) 화면을 AI가 직접 클릭하며 녹화합니다.
- 움직이는 화면만 남기게 컷 편집합니다.
- 공식 문서로 대조한 대본을 씁니다. 대본은 사람이 검수합니다.
- ElevenLabs 복제 음성으로 더빙합니다.
- 말을 끊지 않고, 영상 속도를 말에 맞춥니다. 마우스가 대상에 도착하는 순간 그 구절이 시작됩니다.
- 위치를 말하면 네모칸·동그라미로 짚습니다. 작은 메뉴만 확대합니다.
- 이메일·전화번호·토큰을 글자 인식으로 찾아 모자이크합니다.
- 자막·음량·재전사 검증까지 마칩니다.

## 준비물

이 스킬은 **macOS 전용**입니다.

| 항목 | 용도 | 설치 예 |
|---|---|---|
| macOS (Apple Silicon 권장) | 화면 녹화·글자 인식·영상 인코딩 | |
| UTM과 게스트 OS | 촬영용 가상 컴퓨터 | `brew install --cask utm` |
| Xcode Command Line Tools | 조작 도구·글자 인식 도구 빌드 | `xcode-select --install` |
| ffmpeg | 영상 처리 | `brew install ffmpeg` |
| whisper.cpp + `ggml-large-v3-turbo.bin` | 더빙 재전사 검증 | `brew install whisper-cpp`, 모델은 `~/.cache/whisper/models/`에 둡니다 |
| Python 3.10 이상 + OpenCV | 렌더·커서 추적 | 아래 "설정" 참고 |
| ElevenLabs 계정 | 더빙 음성(이용 요금이 들 수 있습니다) | API 키와 음성 ID |
| Paperlogy Regular 글꼴 | 자막 | |

터미널(또는 Claude Code를 실행하는 앱)에 **손쉬운 사용**과 **화면 기록** 권한을 줍니다. 시스템 설정 → 개인정보 보호 및 보안에서 켭니다.

## 설치

Claude Code나 Codex에 아래 글을 붙여 넣으세요.

```text
https://github.com/VIsion-Hub-KR/ai-guide-video 에 있는 스킬을 설치해 줘.
skills/ai-guide-video 폴더를 통째로 넣어 줘. 같은 이름의 스킬이 있으면 덮어쓰기 전에 먼저 물어봐 줘.
설치가 끝나면 내 컴퓨터에 더 필요한 프로그램이 무엇인지 알려 줘.
```

직접 설치하려면 아래 방법을 씁니다.

### Claude Code

Claude Code 세션에서 다음 두 줄을 입력합니다.

```text
/plugin marketplace add VIsion-Hub-KR/ai-guide-video
/plugin install ai-guide-video@ai-guide-video
```

터미널에서 설치하려면 다음을 실행합니다.

```bash
claude plugin marketplace add VIsion-Hub-KR/ai-guide-video
claude plugin install ai-guide-video@ai-guide-video --scope user
```

업데이트는 다음과 같이 합니다.

```bash
claude plugin marketplace update ai-guide-video
claude plugin update ai-guide-video@ai-guide-video
```

### Codex

저장소를 받은 뒤, 스킬 폴더를 Codex 스킬 폴더에 연결합니다.

```bash
git clone https://github.com/VIsion-Hub-KR/ai-guide-video.git ~/ai-guide-video
ln -s ~/ai-guide-video/skills/ai-guide-video ~/.codex/skills/ai-guide-video
```

업데이트는 `git -C ~/ai-guide-video pull`입니다.

## 설정

1. ElevenLabs 키를 키체인에 넣습니다. 키 값은 화면에 남기지 않습니다.
   ```bash
   security add-generic-password -a "$USER" -s elevenlabs-api-key -w
   ```
   키체인 대신 환경 변수 `ELEVENLABS_API_KEY`를 써도 됩니다.
2. 더빙할 음성 ID를 환경 변수로 줍니다. 본인 복제 음성(Professional Voice Clone)을 권장합니다.
   ```bash
   export ELEVENLABS_VOICE_ID=<내 음성 ID>
   export ELEVENLABS_MODEL_ID=eleven_v4   # 선택
   ```
3. OpenCV 가상환경을 만듭니다.
   ```bash
   python3 -m venv ~/.cache/ai-guide-video/venv
   ~/.cache/ai-guide-video/venv/bin/pip install opencv-python-headless numpy pillow
   ```

## 사용

Claude Code에 이렇게 요청합니다.

- "가이드 영상 만들어"
- "이 앱 메뉴 설명 영상 만들어줘"
- "튜토리얼 영상 촬영부터 더빙까지"
- "가상 컴퓨터에서 촬영해서 사용법 영상 만들어"

AI가 목적·편 구성·음성을 먼저 묻습니다. 대본 검수와 앞 5분 시험본 시청을 거친 뒤 전체를 만듭니다.

## 읽으면서 배우기

규칙이 왜 있는지 궁금하면 AI에게 물어보세요.

```text
ai-guide-video 스킬을 읽고, 규칙마다 왜 필요한지 설명해 줘.
스킬에 이유가 적혀 있으면 그대로 알려 주고, 네 추측이면 추측이라고 말해 줘.
```

## 주의

- **촬영 중에는 컴퓨터를 쓰지 마십시오.** AI가 실제 마우스·키보드를 사용합니다. 사용자가 마우스를 움직이면 AI는 멈춥니다.
- 비밀번호·인증번호·결제 정보는 사용자가 직접 입력합니다. 그동안 녹화를 멈춥니다.
- 렌더 결과에 개인 정보가 남지 않았는지 최종본을 직접 확인하십시오.

## 구성

```text
skills/ai-guide-video/
├── SKILL.md              # 작업 절차와 품질 기준
├── references/
│   ├── pipeline.md       # 명령·파일 형식·배운 점
│   ├── captions.md       # 자막 기준
│   ├── marks.md          # 강조 표시 기준
│   ├── series.md         # 여러 편을 만들 때의 기준
│   ├── brands/           # 색·글꼴 설정 예시
│   └── examples/         # 대본·강조 지정·편 설정 예시
└── scripts/
    ├── capture/          # 가상 컴퓨터 조작(vmctl), 한글 키 변환
    ├── edit/             # 컷 편집, 글자 인식, 모자이크·블러, 노출 검사
    ├── focus/            # 싱크·강조·확대 자동 지정
    └── dub/              # 음성 생성, 커서 추적, 싱크 렌더, 자막, 덩어리 합치기
```

## 라이선스

MIT 라이선스입니다. 자유롭게 쓰고 고치고 나눌 수 있습니다. 자세한 내용은 [LICENSE](LICENSE)를 보십시오.
