# ARTEX 자율 침투테스트 랩

인가된(authorized) 대상에 대한 자율 AI 침투테스트 환경입니다. 총 3개 디렉토리로 구성됩니다.

| 디렉토리 | 출처 | 역할 | 포트 | 기동 방법 |
|---|---|---|---|---|
| `ARTEX/` | `BaaRai/ARTEX` | 자율 펜테스트 프레임워크 (메인) | `8787` | `./install.sh` |
| `hexstrike-ai/` | `lightorb25/deploy_artex_poc` | 보안 도구 MCP 서버 (150+ tools) | `8888` | `docker compose up -d` |
| `md2html/` | `lightorb25/deploy_artex_poc` | ARTEX 리포트 → HTML 변환기 | `3002` | `docker compose up -d` |

> `hexstrike-ai/`와 `md2html/`는 **`lightorb25/deploy_artex_poc` 한 번의 clone**으로 함께 받습니다. `ARTEX/`만 별도로 clone 합니다.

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
ARTEX_LLM_PRIVATE_ENDPOINTS=http://10.1.41.x:8000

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

## 3. md2html

ARTEX가 생성한 리포트를 **보기 좋은 HTML 문서로 변환**해주는 도구입니다. (위 `deploy_artex_poc` clone으로 이미 받아져 있음)

```bash
cd md2html
docker compose up -d
```

- 접속: **`http://<호스트>:3002`**

ARTEX의 점검 결과 리포트(Markdown)를 받아 스타일이 적용된 HTML로 렌더링해, 공유·열람하기 좋은 형태로 "이쁘게" 뽑아줍니다.

---

## 전체 기동 순서(요약)

```bash
# 0) 저장소 준비
git clone https://github.com/lightorb25/deploy_artex_poc.git
cd deploy_artex_poc
git clone https://github.com/BaaRai/ARTEX.git

# 1) 보안 도구 MCP 서버  → http://<호스트>:8888
cd hexstrike-ai && docker compose up -d && cd ..

# 2) 리포트 변환기        → http://<호스트>:3002
cd md2html && docker compose up -d && cd ..

# 3) ARTEX (설치 → .env에서 ARTEX_LLM_PRIVATE_ENDPOINTS, bind_address=0.0.0.0 설정)  → http://<호스트>:8787
cd ARTEX && ./install.sh

# 4) ARTEX 최초 setup token 확인
docker logs -f artex-artex-1
```

---

## 기동 이후: ARTEX에 HexStrike 연동

ARTEX 웹 UI(`http://<호스트>:8787`)에 접속한 뒤, HexStrike를 도구로 쓰도록 연동합니다. 각 단계의 화면은 `pic/` 폴더의 이미지를 참고하세요.

### 1) HexStrike MCP 등록

ARTEX의 MCP 서버 등록 기능으로 HexStrike(`http://<호스트>:8888`)를 추가합니다.

![HexStrike MCP 추가](pics/mcp1.png)

### 2) HexStrike Skill 추가

HexStrike용 스킬을 등록합니다. 스킬 정의(SKILL.md) 내용은 **`hexstrike-skill.md` 파일을 참고**하세요.

![HexStrike Skill 추가](pics/skill1.png)

### 3) Skill ↔ MCP 연동

등록한 스킬과 MCP 서버를 연결해 함께 동작하도록 설정합니다.

![HexStrike Skill과 MCP 연동](pics/skill2.png)

---

> ⚠️ 본 환경은 **인가된 자체 랩·관리 서버 대상 점검** 용도입니다. 허가 범위를 벗어난 대상에는 사용하지 마세요.
