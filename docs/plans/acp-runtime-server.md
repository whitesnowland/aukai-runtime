# Implementation Plan: ACP Runtime Server, Discovery & Guided Login

- **Slug:** `acp-runtime-server`
- **Spec:** `docs/specs/acp-runtime-server.md`
- **Status:** `verified`
- **Date:** `2026-12-28`
- **Owner:** `whitesnowlandme@gmail.com`

---

## 1. Engineering Overview

Implementar o servidor leve HTTP + WebSocket do `aukai-runtime` usando **Python 3 stdlib (`asyncio`)** (zero dependências pip externas, leve e auditável), empacotado em `server/aukai_server.py` e instalado em `/opt/aukai/server/aukai_server.py`, executando o `agy` em modo autônomo (`--dangerously-skip-permissions`) dentro do container isolado.

Componentes principais:
- **Auth Orchestrator (`server/auth_manager.py`):** verifica autenticação via `agy login --status` (exit code `0`/`1`) e orquestra `agy login --no-browser` sob demanda (extrai a URL oficial completa delimitada por whitespace/EOF e entrega o código via `communicate()` ao `stdin` do processo sem gravar ou logar código/tokens).
- **WebSocket + HTTP Server (`server/aukai_server.py`):** implementação RFC 6455 sobre `asyncio.start_server` servindo `GET /health`, `POST /auth/login/start`, `POST /auth/login/code`, `GET /auth/login/status`, `POST /auth/login/cancel` e `GET /acp` (upgrade WebSocket bidirecional JSON-RPC 2.0 ligado a um processo isolado `agy acp --stdio --dangerously-skip-permissions` por conexão, com `limit=4 MiB`, teardown limpo e `SIGTERM`/`SIGINT` gracioso).
- **Container & Compose (`Dockerfile`, `entrypoint.sh`, `docker-compose.server.yml`):** mantém `docker-compose.yml` 100% retrocompatível para terminal (em modo YOLO) e adiciona o overlay `docker-compose.server.yml` com bind estrito `127.0.0.1:${AUKAI_PORT:-47821}:${AUKAI_PORT:-47821}` e `name: aukai`.

## 2. Layer Stack

| Layer | Tasks | Responsibility | Depends On |
| :--- | :--- | :--- | :--- |
| `Service` | `TASK-01` | Orquestrador oficial de autenticação (`server/auth_manager.py`) | `None` |
| `Controller` | `TASK-02` | Servidor HTTP + WebSocket RFC 6455 e ponte ACP multi-sessão (`server/aukai_server.py`) | `TASK-01` |
| `Infra` | `TASK-03` | Integração no `Dockerfile`, `entrypoint.sh` e `docker-compose.server.yml` | `TASK-02` |
| `Tests` | `TASK-04` | Testes unitários/integração Python (`tests/test_server.py`) e atualização de `tests/verify-container.sh` | `TASK-02, TASK-03` |
| `Docs` | `TASK-05` | Atualização de `README.md` e `CHANGELOG.md` | `TASK-03` |

## 3. Implementation Flow

```mermaid
flowchart LR
    T1["TASK-01 (Service)"] --> T2["TASK-02 (Controller)"]
    T2 --> T3["TASK-03 (Infra)"]
    T2 --> T4["TASK-04 (Tests)"]
    T3 --> T4
    T3 --> T5["TASK-05 (Docs)"]
```

## 4. Tasks

### TASK-01 — Official Auth Status and Guided Login Orchestrator

- **Task ID:** `TASK-01`
- **Layer:** `Service`
- **Status:** `verified`
- **Depends On:** `None`
- **Spec Reference:** `BR-02`, `BR-03`, `BR-07`, `Scenario 1`, `Scenario 2` em `docs/specs/acp-runtime-server.md`

**Technical Design:**
- Criar `server/auth_manager.py` com `AuthManager` assíncrono (`agy login --status` e `agy login --no-browser` com extração de URL delimitada e `communicate()` sem logar nem persistir códigos/tokens).

**Definition of Done (DoD):**
- [x] `check_authenticated()` usa exclusivamente exit code de `agy login --status`.
- [x] `start_login()` / `submit_code()` / `cancel_login()` operam sem gravar nem imprimir códigos ou tokens.

**Review Notes:**
- *(Auditado e aprovado em Stage 4.)*

---

### TASK-02 — Lightweight HTTP + RFC 6455 WebSocket ACP Bridge Server

- **Task ID:** `TASK-02`
- **Layer:** `Controller`
- **Status:** `verified`
- **Depends On:** `TASK-01`
- **Spec Reference:** `BR-01`–`BR-09`, `Scenario 1`–`Scenario 4` em `docs/specs/acp-runtime-server.md`

**Technical Design:**
- Criar `server/aukai_server.py` e `scripts/aukai-server.sh` (Python 3 stdlib `asyncio`, RFC 6455 com limite cumulativo de 4 MiB, subprocesso `agy acp --stdio --dangerously-skip-permissions` com `limit=4 MiB`, múltiplas sessões isoladas, parse error `-32700` e encerramento gracioso `SIGTERM`/`SIGINT`).

**Definition of Done (DoD):**
- [x] `GET /health` retorna todos os campos exigidos por `BR-02`.
- [x] `/auth/login/*` conduz login guiado completo sem vazamento de credenciais.
- [x] `/acp` suporta múltiplas conexões simultâneas e teardown limpo sem processos órfãos.

**Review Notes:**
- *(Auditado e aprovado em Stage 4.)*

---

### TASK-03 — Container Integration (`Dockerfile`, `entrypoint.sh`, Compose)

- **Task ID:** `TASK-03`
- **Layer:** `Infra`
- **Status:** `verified`
- **Depends On:** `TASK-02`
- **Spec Reference:** `BR-01`, `BR-06`, `BR-08`, `Scenario 5`, `Scenario 6` em `docs/specs/acp-runtime-server.md`

**Technical Design:**
- Instalar `python3` no `Dockerfile`, copiar `server/` e `scripts/aukai-server.sh` → `/usr/local/bin/aukai-server`, atualizar `entrypoint.sh` para executar `agy --dangerously-skip-permissions` no modo terminal padrão e criar `docker-compose.server.yml` com bind estrito em `127.0.0.1:47821`.

**Definition of Done (DoD):**
- [x] Modo terminal retrocompatível executa `agy --dangerously-skip-permissions`.
- [x] `docker-compose.server.yml` vincula porta estritamente a `127.0.0.1` e preserva `name: aukai` e `aukai-data`.

**Review Notes:**
- *(Auditado e aprovado em Stage 4.)*

---

### TASK-04 — Automated Server Unit/Integration Tests and Container Suite

- **Task ID:** `TASK-04`
- **Layer:** `Tests`
- **Status:** `verified`
- **Depends On:** `TASK-02, TASK-03`
- **Spec Reference:** `Scenario 1`–`Scenario 6` em `docs/specs/acp-runtime-server.md`

**Technical Design:**
- Criar `tests/test_server.py` e atualizar `tests/verify-container.sh` cobrindo `/health`, login guiado, WebSocket `/acp` multi-sessão em modo YOLO, isolamento `127.0.0.1`, modo terminal e container real.

**Definition of Done (DoD):**
- [x] `python3 -m unittest discover -s tests` passa 100%.
- [x] `./tests/verify-container.sh` passa 100%.

**Review Notes:**
- *(Auditado e aprovado em Stage 4.)*

---

### TASK-05 — Documentation and Changelog Sync

- **Task ID:** `TASK-05`
- **Layer:** `Docs`
- **Status:** `verified`
- **Depends On:** `TASK-03`
- **Spec Reference:** `BR-01`, `BR-08` em `docs/specs/acp-runtime-server.md`

**Technical Design:**
- Atualizar `README.md` e `CHANGELOG.md` documentando o modo servidor ACP e a retrocompatibilidade do modo terminal.

**Definition of Done (DoD):**
- [x] `README.md` e `CHANGELOG.md` atualizados com clareza e precisão.

**Review Notes:**
- *(Auditado e aprovado em Stage 4.)*

---

## 5. Verification Plan

- **Prerequisites / Environment:** `python3`, `AUKAI_CORE_DIR=../aukai-core` (e Docker Engine opcional para cenários em container real)

```bash
python3 -m unittest discover -s tests -v
./tests/verify-container.sh
```

## 6. Verification

- [x] Todos os cenários BDD em `docs/specs/acp-runtime-server.md` passaram.
- [x] Nenhum comportamento não intencional ou violação da spec foi introduzido.
- [x] Plano de verificação executado e aprovado.
- [x] `CHANGELOG.md` e documentação relevante atualizados.
- **Auditor Notes:** Aprovado em auditoria independente (Princípio dos Quatro Olhos) após simplificação para modo autônomo (`--dangerously-skip-permissions`) no container dedicado. `tests/test_server.py` e `tests/verify-container.sh` 100% aprovados.
