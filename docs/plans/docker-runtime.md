# Implementation Plan: Docker Container Runtime with Persistence

- **Slug:** `docker-runtime`
- **Spec:** `docs/specs/docker-runtime.md`
- **Status:** `verified`
- **Date:** `2026-12-17`
- **Owner:** `whitesnowlandme@gmail.com`

---

## 1. Engineering Overview

O runtime Docker do **Aukai** empacota o **Antigravity CLI (`agy`)**, os templates canônicos (`assistant/`) e o inicializador (`scripts/init-assistant.sh`) em uma imagem Linux leve (`debian:bookworm-slim`) executada como usuário não-root (`aukai`), operada via terminal sem portas de rede expostas.

### Architecture and Technical Decisions
- **Isolamento entre binários/templates da imagem e volume persistente:**
  - O binário `agy` é instalado em `/usr/local/bin` e os templates/scripts do Aukai ficam em `/opt/aukai/`.
  - O **volume nomeado único** (`aukai-data`) é montado em `/home/aukai`. Dessa forma, um volume vazio nunca oculta o binário `agy` nem os templates da imagem, ao mesmo tempo em que persiste naturalmente tanto `/home/aukai/assistant/` (`AGENTS.md`, `soul.md`, `memory.md`, `memory/`) quanto a sessão padrão do `agy` (`~/.gemini`).
- **Entrypoint determinístico (`docker/entrypoint.sh`):**
  - Valida permissão de escrita em `$AUKAI_DATA_DIR` (padrão `/home/aukai/assistant`) e ausência de conflito estrutural (ex.: arquivo comum no lugar de `memory/`), falhando explicitamente com código != 0 em caso de erro (`BR-05`).
  - Executa `/opt/aukai/scripts/init-assistant.sh --update-rules "$AUKAI_DATA_DIR"`, garantindo bootstrap automático em volume vazio (`BR-02`), atualização automática de `AGENTS.md` a cada subida (`BR-04`) e preservação integral de `soul.md`, `memory.md` e `memory/*` (`BR-03`).
  - Troca para `$AUKAI_DATA_DIR` e repassa o comando via `exec "$@"` (padrão `agy`, permitindo também `agy login` ou `bash`).
- **Segurança e simplicidade (`docker-compose.yml`):**
  - Zero portas (`ports:`) expostas (`BR-01`).
  - Execução interativa no terminal (`stdin_open: true`, `tty: true`) com usuário não-root `aukai` (`BR-06`).
  - Um único volume nomeado (`aukai-data`) gerenciado pelo Docker.

## 2. Layer Stack

| Layer | Tasks | Responsibility | Depends On |
| :--- | :--- | :--- | :--- |
| `Docs` | `TASK-04` | Guia Docker no `README.md` e `CHANGELOG.md` | `TASK-03` |
| `Tests` | `TASK-03` | Suíte automatizada de verificação Docker | `TASK-02` |
| `Infra` | `TASK-02` | `Dockerfile`, `.dockerignore` e `docker-compose.yml` | `TASK-01` |
| `Infra` | `TASK-01` | Entrypoint de inicialização e validação de volume | `None` |

## 3. Implementation Flow

Ordem de execução derivada das declarações de `Depends On` das tasks:

```mermaid
flowchart LR
    T1["TASK-01 (Infra)"] --> T2["TASK-02 (Infra)"]
    T2 --> T3["TASK-03 (Tests)"]
    T3 --> T4["TASK-04 (Docs)"]
```

## 4. Tasks

### TASK-01 — Initialization and Volume Validation Entrypoint (`docker/entrypoint.sh`)

- **Task ID:** `TASK-01`
- **Layer:** `Infra`
- **Status:** `verified`
- **Depends On:** `None`
- **Spec Reference:** `BR-02`, `BR-03`, `BR-04`, `BR-05`, `Scenario 1`, `Scenario 2`, `Scenario 3`, `Scenario 4` em `docs/specs/docker-runtime.md`

**Technical Design:**
- Criar `docker/entrypoint.sh` (POSIX `sh` executável, 2 espaços de indentação, sem dependências externas) parametrizável via variáveis de ambiente com defaults seguros:
  - `AUKAI_DATA_DIR="${AUKAI_DATA_DIR:-/home/aukai/assistant}"`
  - `AUKAI_INIT_SCRIPT="${AUKAI_INIT_SCRIPT:-/opt/aukai/scripts/init-assistant.sh}"`
- Fluxo determinístico do entrypoint:
  1. Verificar se `$AUKAI_INIT_SCRIPT` existe e é executável; falhar com erro claro caso contrário.
  2. Garantir criação ou acesso ao diretório `$AUKAI_DATA_DIR`, verificando se o caminho não é um arquivo comum e se possui permissão de escrita (`[ -w "$AUKAI_DATA_DIR" ]` + validação de gravação real); caso contrário, imprimir erro claro em `stderr` e sair com código `1` (`BR-05`).
  3. Verificar se `$AUKAI_DATA_DIR/memory` não existe como arquivo comum (conflito estrutural); se existir e não for diretório, encerrar com erro claro e código `1` (`BR-05`).
  4. Executar `"$AUKAI_INIT_SCRIPT" --update-rules "$AUKAI_DATA_DIR"` para provisionar volume vazio (`BR-02`), atualizar `AGENTS.md` automaticamente (`BR-04`) e preservar `soul.md`, `memory.md` e `memory/*` (`BR-03`).
  5. Alterar o diretório de trabalho para `$AUKAI_DATA_DIR` e executar `exec "$@"` (se nenhum argumento for passado, executar `exec agy`).

**Definition of Done (DoD):**
- [x] `docker/entrypoint.sh` criado com permissão de execução (`chmod +x`) e validado com `sh -n`.
- [x] Provisiona estrutura canônica completa em diretório vazio.
- [x] Atualiza `AGENTS.md` automaticamente preservando `soul.md`, `memory.md` e arquivos em `memory/`.
- [x] Falha com mensagem clara e exit code != 0 em diretório somente leitura ou conflito de arquivo em `memory/`.

**Review Notes:**
- *(Vazio até ser revisado.)*

---

### TASK-02 — `Dockerfile`, `.dockerignore`, and `docker-compose.yml`

- **Task ID:** `TASK-02`
- **Layer:** `Infra`
- **Status:** `verified`
- **Depends On:** `TASK-01`
- **Spec Reference:** `BR-01`, `BR-02`, `BR-03`, `BR-04`, `BR-06`, `Scenario 1`, `Scenario 2`, `Scenario 3` em `docs/specs/docker-runtime.md`

**Technical Design:**
- Criar `.dockerignore` excluindo `.git`, `docs/`, `template/`, `tests/` e arquivos temporários do contexto de build.
- Criar `Dockerfile`:
  - Base: `debian:bookworm-slim` com `ca-certificates`, `curl`, `bash`, `git`.
  - Criar usuário não-root `aukai` (UID `1000`, home `/home/aukai`) (`BR-06`).
  - Instalar o **Antigravity CLI (`agy`)** via instalador oficial (`curl -fsSL https://antigravity.google/cli/install.sh | bash`) e disponibilizar o binário em `/usr/local/bin/agy` para não ser encoberto pela montagem do volume em `/home/aukai`.
  - Copiar `assistant/` e `scripts/init-assistant.sh` para `/opt/aukai/` e `docker/entrypoint.sh` para `/usr/local/bin/aukai-entrypoint.sh`.
  - Preparar `/home/aukai/assistant` pertencente a `aukai:aukai`, definir `USER aukai`, `WORKDIR /home/aukai/assistant`, `ENTRYPOINT ["/usr/local/bin/aukai-entrypoint.sh"]` e `CMD ["agy"]`.
- Criar `docker-compose.yml`:
  - Serviço `aukai` com `build: .`, `stdin_open: true`, `tty: true`, sem bloco `ports:` (`BR-01`).
  - Volume nomeado único `aukai-data:/home/aukai` declarado em `volumes:`.

**Definition of Done (DoD):**
- [x] `.dockerignore`, `Dockerfile` e `docker-compose.yml` criados na raiz do repositório.
- [x] `Dockerfile` configura usuário não-root `aukai`, instala `agy` fora de `/home/aukai` e usa `aukai-entrypoint.sh`.
- [x] `docker-compose.yml` declara apenas o volume nomeado `aukai-data` e não expõe nenhuma porta de rede.

**Review Notes:**
- *(Vazio até ser revisado.)*

---

### TASK-03 — Automated Container Runtime Verification Suite (`tests/verify-container.sh`)

- **Task ID:** `TASK-03`
- **Layer:** `Tests`
- **Status:** `verified`
- **Depends On:** `TASK-02`
- **Spec Reference:** `BR-01`, `BR-02`, `BR-03`, `BR-04`, `BR-05`, `BR-06`, `Scenario 1`, `Scenario 2`, `Scenario 3`, `Scenario 4` em `docs/specs/docker-runtime.md`

**Technical Design:**
- Criar `tests/verify-container.sh` (POSIX `sh` executável, `trap cleanup`, zero dependências externas obrigatórias) cobrindo:
  1. **Validações estáticas e de contrato:** existência de `Dockerfile`, `.dockerignore`, `docker-compose.yml`, `docker/entrypoint.sh` (`+x` e `sh -n`); ausência de `ports:` em `docker-compose.yml` (`BR-01`); presença de volume nomeado `aukai-data`; `USER aukai` no `Dockerfile` (`BR-06`); ausência de referências ao Antigravity SDK.
  2. **Testes funcionais do `docker/entrypoint.sh` em workspaces temporários (`/tmp`):**
     - `Scenario 1`: volume vazio → provisiona `AGENTS.md`, `soul.md` (`status: skeleton`), `memory.md` (`status: skeleton`) e `memory/`.
     - `Scenario 2` & `Scenario 3`: volume já personalizado (`Kael`, `memory/projetos.md`) + `AGENTS.md` antigo → atualiza `AGENTS.md` automaticamente e preserva 100% `soul.md`, `memory.md` e `memory/projetos.md`.
     - `Scenario 4`: diretório somente leitura (`chmod 555`) e conflito de arquivo comum em `$AUKAI_DATA_DIR/memory` → falha com exit code != 0 e mensagem de erro clara.
  3. **Validação condicional com Docker Engine (se `docker` estiver instalado):** `docker compose config --quiet` (com aviso informativo se Docker não estiver instalado no host de teste).

**Definition of Done (DoD):**
- [x] `tests/verify-container.sh` criado com permissão de execução (`chmod +x`) e validado com `sh -n`.
- [x] Todos os testes de contrato e do entrypoint passam com exit code `0` e limpam arquivos temporários ao final.

**Review Notes:**
- *(Vazio até ser revisado.)*

---

### TASK-04 — Docker Guide in `README.md` and `CHANGELOG.md` Update

- **Task ID:** `TASK-04`
- **Layer:** `Docs`
- **Status:** `verified`
- **Depends On:** `TASK-03`
- **Spec Reference:** `BR-01`, `BR-02`, `BR-03`, `BR-04` em `docs/specs/docker-runtime.md`

**Technical Design:**
- Atualizar `README.md` adicionando uma seção enxuta **Executando com Docker (Local ou VPS)** cobrindo:
  - Build da imagem (`docker compose build`)
  - Autenticação inicial (`docker compose run --rm aukai agy login`)
  - Uso diário via terminal (`docker compose run --rm aukai`)
  - Atualização da imagem preservando persona e memórias (`docker compose build --no-cache`)
  - Backup simples do volume nomeado `aukai-data`
- Atualizar `CHANGELOG.md` adicionando a seção `## [0.2.0] - 2026-12-17` seguindo Keep a Changelog (`docs/versioning.md`) referenciando `docker-runtime` e `BR-01`–`BR-06`.

**Definition of Done (DoD):**
- [x] `README.md` atualizado com instruções claras de uso com Docker (mantendo o estilo enxuto aprovado).
- [x] `CHANGELOG.md` atualizado com a entrada `0.2.0` referenciando `docker-runtime` e as regras entregues.

**Review Notes:**
- *(Vazio até ser revisado.)*

---

## 5. Verification Plan

- **Prerequisites / Environment:** Docker Engine + Docker Compose (`docker compose` ou `docker-compose`) para os cenários reais de container.

### Automated Verification (Core + Container Runtime)

```bash
./tests/verify-assistant.sh
./tests/verify-container.sh
```

### Manual Verification with Docker Engine (Local or VPS)

```bash
# 1. Build da imagem
docker compose build

# 2. Primeira subida (volume vazio -> onboarding) e login
docker compose run --rm aukai agy login
docker compose run --rm aukai

# 3. Recriar container e confirmar persistencia (persona e memorias intactas)
docker compose run --rm aukai
```

## 6. Verification

> Auditoria independente inspecionando código, camadas, testes e cenários BDD. Tasks mudam para `verified` na aprovação; a spec transiciona para `done` na aprovação (ou `rejected` na falha).

- [x] Todos os cenários BDD em `docs/specs/docker-runtime.md` passaram.
- [x] Nenhum comportamento não intencional ou violação da spec foi introduzido.
- [x] Plano de verificação executado e aprovado.
- [x] `CHANGELOG.md` e documentação relevante atualizados.
- **Auditor Notes:** Auditoria independente concluída com status **APPROVED** em `2026-12-17` na branch `feat/docker-runtime`. `./tests/verify-assistant.sh` (`34/34` PASS) e `./tests/verify-container.sh` (`27/27` PASS, incluindo `Scenario 1`–`Scenario 4` em container Docker real) passaram integralmente. Validação ao vivo ponta a ponta realizada em volume nomeado temporário (`aukai-validator-vol`, removido ao final): `agy login --no-browser` autenticou com sucesso dentro do container sem gravar credenciais em `/home/aukai/assistant/`; onboarding em volume vazio perguntou apenas o nome e gravou `soul.md` (`name: "Kael"`, `status: initialized`) e `memory.md` (`status: initialized`); gravação explícita de memória criou `memory/compromissos.md` e indexou em `memory.md`; novo container recriado no mesmo volume (sem `--continue`) retomou autenticação, persona (`Kael`) e memória (`Reunião de arquitetura — 18/12/2026 às 10:00`) sem re-login nem re-onboarding. Histórico `main..HEAD` limpo sem incluir rascunhos untracked. Todas as subtasks (`TASK-01`–`TASK-04`) aprovadas como `verified`.
