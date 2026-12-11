# ARTEX 자율 침투테스트 랩

인가된(authorized) 대상에 대한 자율 AI 침투테스트 환경입니다. 총 3개 디렉토리로 구성됩니다.

> 📄 md2html 변환(번역) 결과 예시: [`result_example.md`](result_example.md)

| 디렉토리 | 출처 | 역할 | 포트 | 기동 방법 |
|---|---|---|---|---|
| `ARTEX/` | `BaaRai/ARTEX` | 자율 펜테스트 프레임워크 (메인) | `8787` | `./install.sh` |
| `hexstrike-ai/` | `lightorb25/deploy_artex_poc` | 보안 도구 MCP 서버 (150+ tools) | `8888` | `docker compose up -d` |
| `md2html/` | `lightorb25/deploy_artex_poc` | ARTEX 리포트 → 한국어 리포트 변환기 (PDF/HTML/MD) | `3002` | `docker compose up -d --build` |

> `hexstrike-ai/`와 `md2html/`는 **`lightorb25/deploy_artex_poc` 한 번의 clone**으로 함께 받습니다. `ARTEX/`만 별도로 clone 합니다.

### 사전 준비

- Docker / Docker Compose
- **OpenAI 호환 로컬 LLM 엔드포인트**(예: vLLM `http://<LLM 호스트>:8000/v1`) — ARTEX와 md2html이 같이 사용합니다. ARTEX는 도구 호출(tool calling)이 되는 모델이어야 합니다.

### 디렉토리 준비

```bash
# 1) PoC 저장소 clone → hexstrike-ai/, md2html/ 포함
git clone https://github.com/lightorb25/deploy_artex_poc.git
cd deploy_artex_poc

# 2) ARTEX clone (같은 위치에 추가 → 총 3개 디렉토리 구성)
git clone https://github.com/BaaRai/ARTEX.git
```

---

## 접속 URL

`<호스트>`는 서비스가 뜬 서버의 IP(또는 호스트명)입니다.

| 서비스 | URL |
|---|---|
| ARTEX 웹 UI | `http://<호스트>:8787` |
| HexStrike MCP | `http://<호스트>:8888` |
| md2html | `http://<호스트>:3002` |

---

## 1. ARTEX

자율 펜테스트 오케스트레이터. `BaaRai/ARTEX`를 clone 한 뒤 **`install.sh`로 설치**합니다.

```bash
cd ARTEX
./install.sh
```

### .env 수정 (로컬 LLM 연동 + 외부 접속)

self-hosted 로컬 LLM(vLLM 등)을 쓰고 외부에서 접속하려면 `.env`를 수정합니다.

```dotenv
# (1) 로컬 LLM(사설 IP) 엔드포인트 허용
#     ARTEX는 보안상 LLM 클라이언트의 사설 IP 접근을 기본 차단하므로,
#     로컬 LLM 엔드포인트를 허용 목록에 명시적으로 추가해야 함 (쉼표로 여러 개 가능)
ARTEX_LLM_PRIVATE_ENDPOINTS=http://<LLM 호스트>:8000

# (2) 외부(다른 호스트)에서 ARTEX에 접속 허용
#     기본은 localhost만 리슨 → 모든 인터페이스에 바인딩
bind_address=0.0.0.0
```

- `ARTEX_LLM_PRIVATE_ENDPOINTS`를 비워두면 사설 IP의 로컬 LLM에 연결이 차단됩니다. 실제 로컬 LLM의 IP·포트로 바꾸세요. (같은 호스트의 Docker면 `http://host.docker.internal:8000`도 가능)
- 위 허용과 함께, LLM 연결 설정(OpenAI 호환 base URL · API key · model 이름)도 `.env`의 해당 항목에 로컬 LLM 값으로 맞춰줍니다.
- `bind_address=0.0.0.0`은 서비스가 외부에 노출된다는 뜻이니, **인가된 랩 네트워크 안에서만** 사용하고 방화벽으로 접근을 제한하세요.

### 접속 & 최초 setup token

- ARTEX 웹 UI: **`http://<호스트>:8787`**
- 최초 접속 시 입력할 **setup token은 컨테이너 로그**에서 확인합니다:

```bash
docker logs -f artex-artex-1
```

로그에 출력되는 setup token을 복사해 최초 접속 화면에 입력하면 됩니다. (최초 1회 `./install.sh`, 이후 재기동은 보통 `docker compose up -d`)

---

## 2. hexstrike-ai

ARTEX에 **실제 보안 도구 실행 능력**을 붙여주는 MCP 서버입니다. (위 `deploy_artex_poc` clone으로 이미 받아져 있음)

```bash
cd hexstrike-ai
docker compose up -d
```

- 엔드포인트: **`http://<호스트>:8888`**

### HexStrike MCP란?

HexStrike-AI는 LLM과 보안 도구 사이를 잇는 **MCP(Model Context Protocol) 서버**입니다. `nmap`, `nuclei`, `httpx`, `ffuf`, `gobuster`, `sqlmap` 등 **150개 이상의 공격·정찰 도구**를 표준화된 MCP 인터페이스로 노출합니다. ARTEX가 MCP 클라이언트로 접속하면, LLM이 "다음에 어떤 도구를 어떻게 쓸지" 판단한 결과가 이 서버(8888)를 통해 실제 도구 실행으로 이어집니다. 컨테이너(Kali 기반)에 도구들이 함께 포함되어 있어, 별도 설치 없이 바로 사용할 수 있습니다.

> 참고: 노출 도구가 많으면 LLM 컨텍스트를 많이 차지하므로, 필요에 따라 사용할 도구를 제한하는 것이 안정적입니다.

---

## 3. md2html (ARTEX 리포트 한국어 변환기)

ARTEX가 만든 점검 리포트(Markdown, 영어/한글 혼재)를 **로컬 LLM으로 영어 문장만 한국어로 번역**해, 보기 좋은 리포트로 만들어 주는 웹 도구입니다. 원문 내용(재현 단계·근거·PoC·조치 등)은 빼거나 요약하지 않습니다. (위 `deploy_artex_poc` clone으로 이미 받아져 있음)

**1) 기동 전에 `md2html/docker-compose.yml`에서 반드시 바꿀 값**

| 환경변수 | 설명 |
|---|---|
| `ADMIN_ID` / `ADMIN_PW` | 웹 로그인 계정 — 기본값(`admin` / `change-me-please`) 그대로 두지 마세요 |
| `SESSION_SECRET` | 세션 서명 키 — 임의의 긴 랜덤 문자열 |
| `OPENAI_BASE_URL` / `OPENAI_API_KEY` / `OPENAI_MODEL` | LLM 기본값(선택) — 웹의 **설정** 화면에서도 입력 가능 |

**2) 기동**

```bash
cd md2html
docker compose up -d --build      # 코드를 받은 뒤에는 항상 --build
```

- 접속: **`http://<호스트>:3002`** → 로그인
- **설정**: LLM Base URL·API Key 입력 → **목록 불러오기**로 모델 선택 → 저장
- **새 요약**: 리포트 `.md`를 드래그&드롭하거나 붙여넣기 → **한국어 요약 생성**
- 결과: 상단에 전체/심각/높음/보통 건수, 아래에 취약점별 카드(원문 전체를 한국어로). **PDF로 저장 / HTML·Markdown 다운로드**, **이력**에서 다시 보기·이름변경·삭제
- 작업은 백그라운드로 돌아가서 다른 메뉴로 이동해도 계속 진행됩니다

자세한 내용은 [`md2html/README.md`](md2html/README.md)를 참고하세요.

> LLM API Key 등 설정값은 서버의 `md2html/data/config.json`에 저장됩니다. `data/`는 `.gitignore`에 들어 있으니 저장소에 올리지 마세요.

---

## 전체 기동 순서(요약)

```bash
# 0) 저장소 준비
git clone https://github.com/lightorb25/deploy_artex_poc.git
cd deploy_artex_poc
git clone https://github.com/BaaRai/ARTEX.git

# 1) 보안 도구 MCP 서버  → http://<호스트>:8888
cd hexstrike-ai && docker compose up -d && cd ..

# 2) 리포트 변환기        → http://<호스트>:3002  (먼저 docker-compose.yml의 ADMIN_ID/ADMIN_PW/SESSION_SECRET 변경)
cd md2html && docker compose up -d --build && cd ..

# 3) ARTEX (설치 → .env에서 ARTEX_LLM_PRIVATE_ENDPOINTS, bind_address=0.0.0.0 설정)  → http://<호스트>:8787
cd ARTEX && ./install.sh

# 4) ARTEX 최초 setup token 확인
docker logs -f artex-artex-1
```

---

## 기동 이후: ARTEX에 HexStrike 연동

ARTEX 웹 UI(`http://<호스트>:8787`)에 접속한 뒤, HexStrike를 도구로 쓰도록 연동합니다. 각 단계의 화면은 `pics/` 폴더의 이미지를 참고하세요.

### 1) HexStrike MCP 등록

ARTEX의 MCP 서버 등록 화면에서 HexStrike를 추가합니다. 아래 화면처럼 **stdio** 방식으로, HexStrike MCP 클라이언트(`hexstrike_mcp.py`)가 8888 서버에 붙도록 설정합니다.

| 항목 | 값 |
|---|---|
| Transport | `stdio (local)` |
| Name | `hexstrike` |
| Command | `python3` |
| Arguments | `<hexstrike_mcp.py 경로> --server http://<호스트>:8888` (화면 예시: `/app/hexstrike-ai/hexstrike_mcp.py`) |

저장 후 **Tools** 탭에 도구 목록(약 150개)이 보이면 연결된 것입니다.

![HexStrike MCP 추가](pics/mcp1.png)

### 2) HexStrike Skill 추가

HexStrike용 스킬을 등록합니다. Name은 `hexstrike`, Description·Body는 **`hexstrike-skill.md` 파일 내용**을 사용하세요.

![HexStrike Skill 추가](pics/skill1.png)

### 3) Skill ↔ MCP 연동

스킬 화면의 **Linked MCP** 탭에서 `hexstrike`를 체크합니다. 연결된 MCP 도구는 이 스킬이 로드될 때만 열립니다.

![HexStrike Skill과 MCP 연동](pics/skill2.png)

---

## 업데이트

```bash
cd deploy_artex_poc
git fetch origin && git reset --hard origin/main   # 저장소 이력이 정리되어 git pull 대신 이 방법으로 맞춤
cd md2html && docker compose up -d --build         # md2html 변경 반영
```

> `git reset --hard`는 로컬에서 고친 파일을 덮어씁니다. `md2html/docker-compose.yml`에 넣은 계정·키 값은 먼저 따로 적어 두었다가 다시 넣으세요. (설정 화면에서 저장한 값과 이력은 `md2html/data/`에 있어 유지됩니다.)

---

> ⚠️ 본 환경은 **인가된 자체 랩·관리 서버 대상 점검** 용도입니다. 허가 범위를 벗어난 대상에는 사용하지 마세요.
