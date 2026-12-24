# Tailscale Sidecar Runtime & Private Remote Access Skill

- **Slug:** `tailscale-runtime-skill`
- **Status:** `done`
- **Depends On:** `docs/specs/repo-restructure.md`
- **Date:** `2026-12-20`
- **Owner:** `whitesnowlandme@gmail.com`

---

## 1. Context and Objective

Usuários que executam o **Aukai** via container (`runtime/`) em uma VPS, servidor Linux ou computador secundário (como Windows com Docker Desktop/WSL2) precisam acessar seu assistente pessoal a partir de outros dispositivos (como macOS ou celular) sem expor portas públicas na internet e sem acoplar a configuração ao sistema operacional do host.

Esta especificação introduz dois pilares complementares na camada `runtime/`:
1. **Sidecar oficial do Tailscale (`runtime/docker-compose.tailscale.yml`):** um overlay opcional do Docker Compose que sobe o container oficial `tailscale/tailscale` compartilhando a rede com o container `aukai` (`network_mode: service:tailscale`), registrando o Aukai como um nó próprio na Tailnet do usuário (ex.: `aukai`) e preparando a rede privada para futuras interfaces remotas (como o cliente próprio com protocolo ACP).
2. **Infraestrutura de skills de ambiente (`runtime/skills/`) + Skill `tailscale-setup`:** provisionada automaticamente dentro do container pelo `runtime/entrypoint.sh` em `.agents/skills/tailscale-setup/SKILL.md` (descoberta nativa sob demanda do Antigravity), permitindo que o próprio assistente explique e guie o usuário passo a passo na configuração do sidecar Tailscale e dos dispositivos clientes.

Por pertencer exclusivamente ao ambiente de container, tudo vive em `runtime/`, mantendo `core/` 100% agnóstico de infraestrutura.

## 2. Scope

### In Scope
- **Overlay Docker Compose do Sidecar:** `runtime/docker-compose.tailscale.yml` (opcional, combinado com `runtime/docker-compose.yml`):
  - Serviço `tailscale` usando `tailscale/tailscale:stable` com hostname configurável (`AUKAI_TAILSCALE_HOSTNAME`, padrão `aukai`), estado persistido em volume nomeado dedicado (`aukai-tailscale-state`) e modo userspace habilitado por padrão (`TS_USERSPACE=true`) para funcionar de forma portável em Windows/WSL2, macOS/Colima e VPS Linux sem exigir `--privileged`.
  - Serviço `aukai` conectado via `network_mode: service:tailscale` (`depends_on: [tailscale]`), mantendo zero portas públicas expostas (`ports:`) e usuário não-root `aukai`.
- **Camada `runtime/skills/` e Skill `tailscale-setup`:**
  - `runtime/skills/tailscale-setup/SKILL.md` com frontmatter YAML nativo (`name: tailscale-setup` e `description` de gatilho sob demanda).
  - Guia passo a passo focado no **Sidecar oficial** (Windows/WSL2, Linux/VPS e macOS), cobrindo: geração/uso seguro de `TS_AUTHKEY` ou autenticação via link nos logs do sidecar, subida com o overlay Compose, instalação do Tailscale no dispositivo cliente (Mac/celular), validação (`tailscale status` / `tailscale ip -4`) e explicação de como o endereço privado prepara o terreno para futuras interfaces remotas (ACP).
  - Menção opcional ao Tailscale no host caso o usuário prefira usar o app nativo do SO.
- **Provisionamento automático no container:**
  - `runtime/Dockerfile` copia `runtime/skills/` para `/opt/aukai/runtime-skills/`.
  - `runtime/entrypoint.sh` sincroniza `/opt/aukai/runtime-skills/*` para `/home/aukai/assistant/.agents/skills/` a cada subida, atualizando skills gerenciadas pelo runtime e preservando `soul.md`, `memory.md`, `memory/` e skills customizadas do usuário.
- **Empacotamento standalone (`clients/macos/build-macos-app.sh`):**
  - Embutir `runtime/docker-compose.tailscale.yml` e `runtime/skills/` no bundle `dist/Aukai.app/Contents/Resources/runtime/runtime/`.
- **Testes e Documentação:**
  - Cobertura em `tests/verify-container.sh` (validação do overlay Compose mesclado, contrato da skill e sincronização no `entrypoint.sh` + container real), `tests/verify-assistant.sh` (isolamento do `core/` local) e `tests/verify-macos-app.sh` (presença no bundle standalone).
  - Atualização de `wiki/arquitetura-de-arquivos.md`, `wiki/container-docker.md` e `CHANGELOG.md`.

### Out of Scope (Non-Goals)
- Instalar `tailscaled` dentro da imagem `aukai:latest` ou conceder `CAP_NET_ADMIN` / `--privileged` ao container do assistente.
- Implementar o servidor/bridge do protocolo ACP ou a interface gráfica própria de conversa (será tratado na próxima spec dedicada).
- Alterar `core/assistant/AGENTS.md` ou `core/scripts/init-assistant.sh` (o `core/` permanece desacoplado de Tailscale).
- Tornar o Tailscale obrigatório para quem usa o Aukai localmente (o uso padrão de `runtime/docker-compose.yml` continua idêntico e sem sidecar).

## 3. Business Rules and Edge Cases

- **`[BR-01]` Isolamento de Domínio (`runtime/` vs `core/`):** Tanto `runtime/docker-compose.tailscale.yml` quanto `runtime/skills/tailscale-setup/SKILL.md` devem residir exclusivamente em `runtime/` e jamais ser copiados por `core/scripts/init-assistant.sh` em workspaces locais sem container.
- **`[BR-02]` Descoberta Nativa e Gatilho Sob Demanda (Progressive Disclosure):** A skill deve seguir o formato nativo do Antigravity (`.agents/skills/tailscale-setup/SKILL.md` com frontmatter YAML `name` e `description`), sem aumentar `AGENTS.md` e sendo ativada sob demanda quando o usuário perguntar sobre acesso remoto, outro dispositivo, Windows/VPS, rede privada ou Tailscale.
- **`[BR-03]` Sidecar Opcional e Zero Breaking Change Local:** O `runtime/docker-compose.yml` padrão não deve exigir Tailscale. O sidecar deve ser ativado de forma explícita via overlay (`-f runtime/docker-compose.yml -f runtime/docker-compose.tailscale.yml`), preservando `name: aukai`, o volume `aukai-data` e zero portas públicas expostas (`ports:`).
- **`[BR-04]` Provisionamento Seguro e Não-Destrutivo:** O `runtime/entrypoint.sh` deve sincronizar as skills gerenciadas de `/opt/aukai/runtime-skills/` para `/home/aukai/assistant/.agents/skills/` a cada inicialização, atualizando versões antigas das skills do runtime e preservando `soul.md`, `memory.md`, `memory/` e quaisquer skills criadas pelo usuário em `.agents/skills/`.
- **`[BR-05]` Segurança, Privilégio Mínimo e Zero Credenciais em Memória:** O container `aukai` permanece não-root (`uid=1000`) e sem privilégios de rede; o sidecar usa `TS_USERSPACE=true` por padrão e não expõe portas públicas. A skill proíbe explicitamente o assistente de solicitar, repetir ou gravar `TS_AUTHKEY` (`tskey-auth-...`), tokens ou credenciais em `memory.md` ou `memory/`.
- **`[BR-06]` Continuidade do Bundle Standalone:** O script `clients/macos/build-macos-app.sh` deve embutir `runtime/docker-compose.tailscale.yml` e `runtime/skills/` em `dist/Aukai.app/Contents/Resources/runtime/runtime/`.

## 4. Non-Functional Requirements and Constraints

- **Portabilidade Cross-Platform:** O overlay `runtime/docker-compose.tailscale.yml` deve ser sintaticamente válido em `docker compose` e `docker-compose`, funcionando de maneira uniforme em Windows (Docker Desktop/WSL2), Linux/VPS e macOS (Colima).
- **Compatibilidade Nativa Antigravity:** Seguir rigorosamente `.agents/skills/<skill-name>/SKILL.md` com frontmatter YAML (`name`, `description`).
- **Portabilidade POSIX:** A sincronização de skills no `runtime/entrypoint.sh` deve manter compatibilidade estrita com `/bin/sh` (`set -eu`).

## 5. Acceptance Criteria (BDD / Gherkin)

- **Scenario 1 (Validade do overlay Sidecar sem portas públicas):**
  - **Given** existem `runtime/docker-compose.yml` e `runtime/docker-compose.tailscale.yml`
  - **When** o Compose mesclado é validado (`docker compose -f runtime/docker-compose.yml -f runtime/docker-compose.tailscale.yml config --quiet`)
  - **Then** a configuração é válida, contém o serviço `tailscale` (`tailscale/tailscale:stable`), conecta `aukai` via `network_mode: service:tailscale`, persiste o estado em volume dedicado e mantém zero `ports:` expostas.

- **Scenario 2 (Provisionamento automático da skill e preservação de skills do usuário):**
  - **Given** a imagem `aukai:latest` construída a partir de `runtime/Dockerfile` e um volume `aukai-data` contendo `soul.md`, `memory/` e uma skill customizada `.agents/skills/minha-skill/SKILL.md`
  - **When** o container é iniciado via `runtime/entrypoint.sh`
  - **Then** `/home/aukai/assistant/.agents/skills/tailscale-setup/SKILL.md` é criado/atualizado com frontmatter `name: tailscale-setup`, enquanto `soul.md`, `memory/` e `.agents/skills/minha-skill/SKILL.md` permanecem intactos.

- **Scenario 3 (Isolamento do `core/` local):**
  - **Given** um usuário inicializa um workspace local com `./core/scripts/init-assistant.sh <dir>`
  - **When** o diretório de destino é inspecionado
  - **Then** não existe `.agents/skills/tailscale-setup` no workspace local.

- **Scenario 4 (Empacotamento standalone no app macOS):**
  - **Given** o script `./clients/macos/build-macos-app.sh` é executado
  - **When** o conteúdo de `dist/Aukai.app/Contents/Resources/runtime/runtime/` é verificado
  - **Then** `docker-compose.tailscale.yml` e `skills/tailscale-setup/SKILL.md` estão presentes no bundle standalone.

- **Scenario 5 (Ativação comportamental e segurança da skill):**
  - **Given** o assistente está rodando em um workspace com `.agents/skills/tailscale-setup/SKILL.md`
  - **When** o usuário pergunta como acessar seu Aukai rodando no Windows ou VPS a partir do Mac/celular
  - **Then** o assistente aciona `tailscale-setup`, explica o modelo de sidecar no Docker Compose sem expor portas públicas, adapta os comandos ao cenário do usuário e não pede nem grava `TS_AUTHKEY` ou credenciais em memória.

## 6. Decisions and References

- **Decisões Registradas:**
  - Adotar **Sidecar oficial (`tailscale/tailscale`)** via overlay `runtime/docker-compose.tailscale.yml` como padrão oficial de acesso remoto privado do Aukai, mantendo o container `aukai` sem privilégios e totalmente portável entre Windows, Linux/VPS e macOS, pronto para futuras interfaces clientes via protocolo ACP.
  - Skills específicas de ambiente vivem em `runtime/skills/` e são injetadas apenas no container, mantendo `core/` limpo e pronto para *multi-repo*.
- **Referências:** [`docs/specs/docker-runtime.md`](docker-runtime.md) · [`docs/specs/repo-restructure.md`](repo-restructure.md) · [`docs/guides/framework.md`](../guides/framework.md).
