# 블루아카 대사 리더 — Typecast Smart Emotion 별도판

기존 `BlueArchiveReader` 무료 버전과 분리한 복사본입니다.
이 폴더에는 개인 설정·API 키·게임 이미지·기존 EXE를 복사하지 않았습니다.

## 다운로드

[최신 릴리스](https://github.com/deewhy4231/BlueArchiveReader-Typecast/releases/latest)에서
**BlueArchiveReader-Typecast-v1.0.0-Windows-x64.zip**을 받으세요.
`Source code (zip)`은 실행 파일이 아닙니다.
기존 오프라인 무료 버전: https://github.com/deewhy4231/BlueArchiveReader

## 실행

1. 기존 무료 리더를 종료합니다. 두 버전의 중복 감시 방지를 위해 같은 실행 잠금을 사용합니다.
2. 배포 ZIP을 풀고 **BlueArchiveReaderTypecast.exe**를 실행합니다. Python 설치는 필요 없습니다.
   소스 버전은 이 폴더의 **run.bat**을 사용하세요.
3. [타입캐스트 API 콘솔](https://studio.typecast.ai/developers/api)에서 발급한 자신의 키를 입력합니다.
4. **음성 테스트**로 먼저 확인합니다. 테스트도 API 사용량이 차감될 수 있습니다.
5. 원하면 자동읽기를 체크하고 **감시 시작**을 누릅니다. 게임 자체 AUTO는 꺼 두세요.

## 기본 설정

- 모델: **SSFM 3.1 (`ssfm-v31`)**
- API 메타데이터상 여성·해당 모델 지원 음성만 선택합니다. 젊은 성인 음성을 우선하며,
  계정의 실제 목록에서 결정된 이름을 화면에 표시합니다. 특정 성우 ID를 임의로 만들지 않습니다.
- 한국어(`kor`)를 지정해 합성합니다. 메타데이터만으로 억양·한국어 발음 품질까지
  보장할 수 없으므로 직접 미리 들어보세요.
- **스마트 이모션 기본 켜짐**: 대사와 이전에 인식한 대사를 문맥으로 전달합니다.
  끄면 `normal` 감정 프리셋입니다. 아직 보지 못한 다음 대사는 보내지 않습니다.
- 속도 1.15배, 음높이 보정 0반음. Windows 음성의 최대 높이·로컬 감정 규칙·
  `네?` 파형 후처리를 중복 적용하지 않습니다. 타입캐스트의 자연스러운 감정 표현을 사용합니다.
- `...`, `……`, `ㅡ`는 공식 Compose API의 0.5초 쉼 세그먼트로 변환합니다.
  말줄임표만 있는 대사는 API 호출 없이 로컬에서 0.5초 기다립니다.
- 게임 자동 탐색·본문 OCR·넘김 시 취소·0.5초 대기·자동읽기·F8/F9는 유지합니다.
- 자동읽기는 전체 재생이 끝나고 게임이 활성 창일 때만 Space를 한 번 보냅니다.

## 비용·개인정보

- 키는 각자 입력하며 메모리에만 보관합니다. 파일·로그·EXE에 저장하지 않습니다.
- OCR 화면은 로컬 처리하지만 **대사와 이전 대사 텍스트는 타입캐스트로 전송**합니다.
- 스튜디오 구독과 API 플랜·크레딧은 별개입니다.
- 무료 API 플랜은 비상업적 이용 및 출처 표기 조건을 확인하세요.
  AI 음성: Typecast — https://typecast.ai
- 합성 취소 후에도 이미 접수한 요청은 과금될 수 있습니다. 자동 재시도하지 않습니다.
- 분당 20회, 실행당 15,000자 안전 제한은 계정 잔액 확인이나 무과금 보장이 아닙니다.
  문맥·서비스의 실제 크레딧 계산과 금액은 계정에서 확인하세요.
- 최근 음성은 메모리에만 캐시합니다. 음성·대사를 파일로 저장하지 않습니다.
- API 오류 시 감시를 중지합니다. API 키를 채팅으로 보내지 마세요.

## 개발·검증

현재 Python 3.10 환경을 유지하기 위해 공식 REST API를 직접 호출합니다.
3.10 호환 SDK 0.4.1은 SSFM 3.1 모델을 인식하지 못해 사용하지 않습니다.
Python 3.10 자체는 지원 종료된 환경이며 추후 Python 업그레이드를 권장합니다.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe app.py
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm BlueArchiveReaderTypecast.spec
```

실제 계정의 여성 음성 선택·스마트 이모션 합성은 사용자의 키로 처음 실행할 때 확인됩니다.
Windows 10/11 64비트용 미서명 프로그램입니다. 모든 PC에서의 동작은 보장하지 않습니다.
자세한 안내는 [배포 사용안내](배포_사용안내.md)를 참고하세요.
