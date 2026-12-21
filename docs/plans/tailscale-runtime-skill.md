# Implementation Plan: Tailscale Sidecar Runtime & Private Remote Access Skill

- **Slug:** `tailscale-runtime-skill`
- **Spec:** `docs/specs/tailscale-runtime-skill.md`
- **Status:** `verified`
- **Date:** `2026-12-20`
- **Owner:** `whitesnowlandme@gmail.com`

---

## 1. Engineering Overview

Entregar o acesso remoto privado via **Sidecar Tailscale** no Docker Compose (`runtime/docker-compose.tailscale.yml`) junto com a camada de skills de ambiente (`runtime/skills/tailscale-setup/SKILL.md`), sincronizada automaticamente pelo `runtime/entrypoint.sh`, empacotada no `dist/Aukai.app` e validada pelas suítes automatizadas.

## 2. Layer Stack

| Layer | Tasks | Responsibility | Depends On |
| :--- | :--- | :--- | :--- |
| `Docs` | `TASK-04` | Documentar sidecar e `runtime/skills/` na wiki e `CHANGELOG` | `TASK-03` |
| `Tests` | `TASK-03` | Atualizar `verify-assistant.sh`, `verify-container.sh` e `verify-macos-app.sh` | `TASK-02` |
| `Service` | `TASK-02` | Injetar `runtime/skills/` e overlay no `Dockerfile`, `entrypoint.sh` e `build-macos-app.sh` | `TASK-01` |
| `Infra` | `TASK-01` | Criar `runtime/docker-compose.tailscale.yml` e `runtime/skills/tailscale-setup/SKILL.md` | `None` |

## 3. Implementation Flow

```mermaid
flowchart LR
    T1["TASK-01 (Sidecar + Skill MD)"] --> T2["TASK-02 (Runtime & Bundle)"]
    T2 --> T3["TASK-03 (Tests)"]
    T3 --> T4["TASK-04 (Docs)"]
```

## 4. Tasks

### TASK-01 — Create `runtime/docker-compose.tailscale.yml` and `runtime/skills/tailscale-setup/SKILL.md`

- **Task ID:** `TASK-01`
- **Layer:** `Infra`
- **Status:** `verified`
- **Depends On:** `None`
- **Spec Reference:** `BR-01`, `BR-02`, `BR-03`, `BR-05`, `Scenario 1`, `Scenario 5` em `docs/specs/tailscale-runtime-skill.md`

**Technical Design:**
- Criar `runtime/docker-compose.tailscale.yml` como overlay opcional:
  - Serviço `tailscale` com `image: tailscale/tailscale:stable`, `hostname: ${AUKAI_TAILSCALE_HOSTNAME:-aukai}`, `TS_AUTHKEY=${TS_AUTHKEY:-}`, `TS_STATE_DIR=/var/lib/tailscale`, `TS_USERSPACE=${TS_USERSPACE:-true}`, volume `aukai-tailscale-state:/var/lib/tailscale` e `restart: unless-stopped`.
  - Serviço `aukai` com `network_mode: service:tailscale` e `depends_on: [tailscale]`.
- Criar `runtime/skills/tailscale-setup/SKILL.md` com frontmatter YAML (`name: tailscale-setup` e `description` de gatilho sob demanda) guiando o usuário pelo modelo Sidecar (Windows/WSL2, VPS Linux e macOS), autenticação via `TS_AUTHKEY` ou link de login, configuração do cliente (Mac/celular), validação e regras estritas de privacidade (nunca salvar `tskey-*` em memória).

**Definition of Done (DoD):**
- [x] `runtime/docker-compose.tailscale.yml` válido quando mesclado com `runtime/docker-compose.yml` (`config --quiet`), sem `ports:`.
- [x] `runtime/skills/tailscale-setup/SKILL.md` criado com frontmatter YAML válido (`name` e `description`) e guia completo do Sidecar + segurança.

**Review Notes:**
- *(Vazio até ser revisado.)*

---

### TASK-02 — Provisioning in `Dockerfile`, `entrypoint.sh`, and `build-macos-app.sh`

- **Task ID:** `TASK-02`
- **Layer:** `Service`
- **Status:** `verified`
- **Depends On:** `TASK-01`
- **Spec Reference:** `BR-01`, `BR-04`, `BR-06`, `Scenario 2`, `Scenario 4` em `docs/specs/tailscale-runtime-skill.md`

**Technical Design:**
- `runtime/Dockerfile`: definir `ENV AUKAI_RUNTIME_SKILLS_DIR=/opt/aukai/runtime-skills` e adicionar `COPY runtime/skills/ /opt/aukai/runtime-skills/`.
- `runtime/entrypoint.sh`: implementar `sync_runtime_skills()` que, se `AUKAI_RUNTIME_SKILLS_DIR` existir, sincroniza cada subdiretório de skill para `$AUKAI_DATA_DIR/.agents/skills/<skill-name>/` preservando `soul.md`, `memory/` e quaisquer skills customizadas criadas pelo usuário.
- `clients/macos/build-macos-app.sh`: copiar `runtime/docker-compose.tailscale.yml` e `runtime/skills/` para `$RUNTIME_DIR/runtime/`.

**Definition of Done (DoD):**
- [x] `runtime/Dockerfile` copia `runtime/skills/` para `/opt/aukai/runtime-skills/`.
- [x] `runtime/entrypoint.sh` sincroniza skills de runtime preservando dados e skills customizadas do usuário.
- [x] `clients/macos/build-macos-app.sh` embute `docker-compose.tailscale.yml` e `skills/` no bundle standalone.

**Review Notes:**
- *(Vazio até ser revisado.)*

---

### TASK-03 — Verification Suite Coverage (`tests/`)

- **Task ID:** `TASK-03`
- **Layer:** `Tests`
- **Status:** `verified`
- **Depends On:** `TASK-02`
- **Spec Reference:** `Scenario 1`–`Scenario 4` em `docs/specs/tailscale-runtime-skill.md`

**Technical Design:**
- `tests/verify-container.sh`:
  - Validar existência de `runtime/docker-compose.tailscale.yml` (sem `ports:`, com `network_mode: service:tailscale` e `tailscale/tailscale:stable`) e de `runtime/skills/tailscale-setup/SKILL.md` (com `^name: tailscale-setup$`).
  - Validar `docker compose -f runtime/docker-compose.yml -f runtime/docker-compose.tailscale.yml config --quiet` (com fallback `docker-compose`).
  - Validar em teste local e de container real que `entrypoint.sh` provisiona `.agents/skills/tailscale-setup/SKILL.md`, atualiza quando muda e preserva uma skill customizada `.agents/skills/minha-skill/SKILL.md`.
- `tests/verify-assistant.sh`:
  - Garantir que `./core/scripts/init-assistant.sh` NÃO cria `.agents/skills/tailscale-setup` no workspace local (`Scenario 3`).
- `tests/verify-macos-app.sh`:
  - Validar que `runtime/docker-compose.tailscale.yml` e `runtime/skills/tailscale-setup/SKILL.md` estão presentes no bundle standalone (`Scenario 4`).
- Reconstruir `aukai:latest` e executar as 3 suítes (`verify-assistant.sh`, `verify-container.sh`, `verify-macos-app.sh`).

**Definition of Done (DoD):**
- [x] `./tests/verify-assistant.sh` passa 100%.
- [x] `./tests/verify-container.sh` passa 100% (local + container real no Colima).
- [x] `./tests/verify-macos-app.sh` passa 100%.

**Review Notes:**
- *(Vazio até ser revisado.)*

---

### TASK-04 — Update `wiki/` and `CHANGELOG.md`

- **Task ID:** `TASK-04`
- **Layer:** `Docs`
- **Status:** `verified`
- **Depends On:** `TASK-03`
- **Spec Reference:** `docs/specs/tailscale-runtime-skill.md`

**Technical Design:**
- Atualizar `wiki/arquitetura-de-arquivos.md` incluindo `runtime/docker-compose.tailscale.yml` e `runtime/skills/` na árvore do repositório.
- Atualizar `wiki/container-docker.md` documentando o uso opcional do Sidecar Tailscale e a skill nativa `tailscale-setup`.
- Registrar a nova feature em `CHANGELOG.md` sob `## [Unreleased]`.

**Definition of Done (DoD):**
- [x] `wiki/arquitetura-de-arquivos.md` e `wiki/container-docker.md` atualizados.
- [x] `CHANGELOG.md` atualizado.

**Review Notes:**
- *(Vazio até ser revisado.)*

---

## 5. Verification Plan

- **Prerequisites / Environment:** `None` (além dos pré-requisitos globais do ambiente Docker/Colima e Swift Toolchain).

```bash
./tests/verify-assistant.sh
docker compose -f runtime/docker-compose.yml build
./tests/verify-container.sh
./tests/verify-macos-app.sh
```

## 6. Verification

> Auditoria independente inspecionando código, camadas, testes e cenários BDD. Tasks mudam para `verified` na aprovação; a spec transiciona para `done` na aprovação (ou `rejected` na falha).

- [x] Todos os cenários BDD em `docs/specs/tailscale-runtime-skill.md` passaram.
- [x] Nenhum comportamento não intencional ou violação da spec foi introduzido.
- [x] Plano de verificação executado e aprovado.
- [x] `CHANGELOG.md` e documentação relevante atualizados.
- **Auditor Notes:** Todas as 3 suítes (`verify-assistant.sh` 35/35, `verify-container.sh` 40/40, `verify-macos-app.sh` 18/18) aprovadas; merge autorizado pelo proprietário.
