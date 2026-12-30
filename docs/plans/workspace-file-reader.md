# Implementation Plan: Workspace File Reader Endpoint

- **Slug:** `workspace-file-reader`
- **Spec:** `docs/specs/workspace-file-reader.md`
- **Status:** `verified`
- **Date:** `2026-12-30`
- **Owner:** `whitesnowlandme@gmail.com`

---

## 1. Engineering Overview

Adicionar o endpoint HTTP somente leitura `GET /files?path=<caminho>` ao servidor leve Python 3 stdlib do `aukai-runtime`, mantendo zero dependências externas e 100% de retrocompatibilidade com `/health`, `/auth/login/*`, `/acp` e o modo terminal.

Componentes principais:
- **Workspace File Reader (`server/file_reader.py`):** módulo isolado e determinístico responsável por normalizar o parâmetro `path` (relativo, absoluto dentro de `assistant_dir` ou `file:///...#L...`), resolver `realpath` com confinamento estrito em `assistant_dir` (bloqueando `../`, caminhos externos e symlinks que escapam da raiz), validar limite de `1 MiB` antes da leitura integral, rejeitar diretórios/inexistentes/binários/UTF-8 inválidos e retornar payload estruturado + código HTTP exato.
- **HTTP Routing (`server/aukai_server.py`):** preservar a query string em `_read_http_request` sem quebrar nenhuma rota existente, anunciar `"files_path": "/files"` em `GET /health`, rotear `GET /files` para `WorkspaceFileReader` (retornando `405` para outros métodos) e manter `Dockerfile` empacotando automaticamente `server/` em `/opt/aukai/server/`.
- **Automated Tests (`tests/test_server.py`):** cobrir todos os cenários da spec (`Scenario 1`–`Scenario 6`) via servidor HTTP real em `127.0.0.1` + testes de segurança com symlinks externos, travessia, arquivos `> 1 MiB` e binários.

## 2. Layer Stack

| Layer | Tasks | Responsibility | Depends On |
| :--- | :--- | :--- | :--- |
| `Service` | `TASK-01` | Módulo `server/file_reader.py` (normalização, confinamento `realpath`, limite `1 MiB`, detecção binária) | `None` |
| `Controller` | `TASK-02` | Integração da query string, `GET /files`, `405` e `"files_path"` em `GET /health` em `server/aukai_server.py` | `TASK-01` |
| `Tests` | `TASK-03` | Testes automatizados cobrindo `Scenario 1`–`Scenario 6` em `tests/test_server.py` | `TASK-02` |

## 3. Implementation Flow

```mermaid
flowchart LR
    T1["TASK-01 (Service: file_reader.py)"] --> T2["TASK-02 (Controller: aukai_server.py)"]
    T2 --> T3["TASK-03 (Tests: test_server.py)"]
```

## 4. Tasks

### TASK-01 — Confined Read-Only Workspace File Reader Service

- **Task ID:** `TASK-01`
- **Layer:** `Service`
- **Status:** `verified`
- **Depends On:** `None`
- **Spec Reference:** `BR-01`, `BR-02`, `BR-03`, `BR-04`, `BR-05`, `Scenario 1`, `Scenario 3`–`Scenario 5` em `docs/specs/workspace-file-reader.md`

**Technical Design:**
Criar `server/file_reader.py` com constante `MAX_FILE_BYTES = 1024 * 1024` (`1 MiB`) e função/classe `read_workspace_file(assistant_dir: str, raw_path: Optional[str], max_bytes: int = MAX_FILE_BYTES) -> Tuple[int, str, Dict[str, Any]]`:
- Validar `raw_path`: ausente, vazio, somente espaços ou contendo `\x00` / caracteres de controle → `(400, "Bad Request", {"error": "invalid_path", "message": "..."})`.
- Normalizar `raw_path`:
  - remover fragmento `#...` (ex.: `#L10-L20`);
  - se iniciar com `file://`, decodificar URI (`urllib.parse.urlparse` + `unquote`) para obter o caminho do filesystem;
  - normalizar barras `\` → `/` apenas em caminhos relativos.
- Resolver raiz real (`root_real = os.path.realpath(assistant_dir)`):
  - se o caminho normalizado for absoluto, verificar se está sob `assistant_dir` ou `root_real`; se estiver fora, retornar `(403, "Forbidden", {"error": "forbidden", "message": "..."})`;
  - construir candidato e resolver `target_real = os.path.realpath(candidate)`;
  - garantir `os.path.commonpath([root_real, target_real]) == root_real` — caso contrário (incluindo `../` e symlinks apontando para fora da raiz), retornar `403` sem expor caminhos reais do sistema;
  - se `target_real == root_real`, retornar `404` (`not_found`).
- Verificar existência e tipo regular: se não existir ou for diretório (`not os.path.isfile(target_real)`), retornar `(404, "Not Found", {"error": "not_found", "message": "..."})`.
- Verificar tamanho via `os.stat(target_real).st_size > max_bytes` e ler no máximo `max_bytes + 1` bytes em modo binário (`"rb"`): se exceder `max_bytes`, retornar `(413, "Payload Too Large", {"error": "file_too_large", "max_bytes": max_bytes, "message": "..."})`.
- Validar texto UTF-8: se contiver `\x00` ou `raw_bytes.decode("utf-8")` lançar `UnicodeDecodeError`, retornar `(415, "Unsupported Media Type", {"error": "binary_not_supported", "message": "..."})`.
- Calcular `rel_path = os.path.relpath(target_real, root_real).replace(os.sep, "/")`, `name = os.path.basename(target_real)`, `extension = os.path.splitext(name)[1].lower()` e retornar `(200, "OK", {"path": rel_path, "name": name, "extension": extension, "size_bytes": len(raw_bytes), "encoding": "utf-8", "content": content})`.

**Definition of Done (DoD):**
- [x] `read_workspace_file` normaliza caminhos relativos, absolutos em `assistant_dir` e `file:///...#L...`.
- [x] Bloqueia com `403` qualquer `../`, caminho externo (`/etc/passwd`, `/home/aukai/.gemini/...`) ou symlink externo, sem vazar caminhos do sistema.
- [x] Retorna `400`, `404`, `413` (`> 1 MiB`) e `415` (binário/não-UTF-8) com códigos e JSON exatos da spec.

**Review Notes:**
- *(Auditado e aprovado em Stage 4 com bloqueio de UNC/barra dupla, normalização consistente POSIX, validação prévia de caracteres de controle e leitura `O_NOFOLLOW` limitada.)*

---

### TASK-02 — Integrate `GET /files` and `/health` Capability in `aukai_server.py`

- **Task ID:** `TASK-02`
- **Layer:** `Controller`
- **Status:** `verified`
- **Depends On:** `TASK-01`
- **Spec Reference:** `BR-01`, `BR-05`, `BR-06`, `Scenario 1`, `Scenario 2`, `Scenario 6` em `docs/specs/workspace-file-reader.md`

**Technical Design:**
Atualizar `server/aukai_server.py`:
- Importar `read_workspace_file` de `server.file_reader` (com fallback `from file_reader import read_workspace_file` para execução direta no container, igual `AuthManager`).
- Em `_read_http_request`, preservar a query string separando `(path, query_string)` (ou retornar `raw_target` e fazer `urlsplit`), mantendo compatibilidade total com todas as rotas existentes (`/health`, `/auth/login/*`, `/acp`).
- Em `GET /health`, incluir `"files_path": "/files"` no JSON de resposta mantendo todos os campos existentes inalterados.
- Adicionar rota `/files`:
  - se `method != "GET"`, responder HTTP `405 Method Not Allowed` com `{"error": "method_not_allowed", "message": "Only GET is allowed on /files."}`;
  - extrair `path` via `urllib.parse.parse_qs(query_string, keep_blank_values=True)` (usando `first` se presente);
  - executar `read_workspace_file(self.assistant_dir, file_path)` (via `asyncio.to_thread` para não bloquear o loop `asyncio` das sessões ACP) e responder com `_send_http_json`.
- Nota: `Dockerfile` já executa `COPY server/ /opt/aukai/server/`, empacotando automaticamente `server/file_reader.py` no container.

**Definition of Done (DoD):**
- [x] `GET /health` inclui `"files_path": "/files"` sem quebrar nenhum campo existente.
- [x] `GET /files?path=...` decodifica UTF-8/percent-encoding corretamente e retorna `200`/`400`/`403`/`404`/`413`/`415`.
- [x] `POST`/`PUT`/`DELETE` em `/files` retornam `405 Method Not Allowed`.
- [x] Sessões WebSocket `/acp` continuam operando normalmente sem interferência.

**Review Notes:**
- *(Auditado e aprovado em Stage 4.)*

---

### TASK-03 — Automated Integration & Security Tests (`tests/test_server.py`)

- **Task ID:** `TASK-03`
- **Layer:** `Tests`
- **Status:** `verified`
- **Depends On:** `TASK-02`
- **Spec Reference:** `Scenario 1`–`Scenario 6` em `docs/specs/workspace-file-reader.md`

**Technical Design:**
Expandir `tests/test_server.py` com casos executados contra `AukaiRuntimeServer` real em loopback:
- `Scenario 1`: leitura de `soul.md`, `memory/notas.md` (com acentuação UTF-8) e `file:///.../memory/notas.md#L1-L5` via percent-encoding retornando `200` com `path` relativo normalizado, `name`, `extension`, `size_bytes`, `encoding: "utf-8"` e `content`.
- `Scenario 2`: `GET /health` inclui `"files_path": "/files"` preservando os demais campos.
- `Scenario 3`: bloqueio `403` (`error: "forbidden"`) para `../outside.txt`, caminho absoluto fora de `assistant_dir`, caminho simulando `.gemini/config` e symlink dentro de `assistant_dir` apontando para arquivo externo — validando ausência de vazamento do caminho real na resposta.
- `Scenario 4`: `404` (`not_found`) para arquivo inexistente e para diretório (`memory`), e `400` (`invalid_path`) para `GET /files` sem `path` ou com `path` vazio.
- `Scenario 5`: `413` (`file_too_large`) para arquivo `> 1 MiB` e `415` (`binary_not_supported`) para arquivo contendo `\x00` ou bytes inválidos em UTF-8.
- `Scenario 6`: `405` (`method_not_allowed`) para `POST /files?path=soul.md` e `DELETE /files?path=soul.md`, confirmando que o arquivo permanece inalterado.

**Definition of Done (DoD):**
- [x] `python -m unittest discover -s tests` passa 100% sem regressões nos testes existentes de `/health`, `/auth/login/*` e `/acp`.

**Review Notes:**
- *(Auditado e aprovado em Stage 4; 4/4 suites em `tests/test_server.py` + smoke test no container real.)*
