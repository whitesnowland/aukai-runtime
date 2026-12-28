# ACP Runtime Server, Discovery & Guided Login

- **Slug:** `acp-runtime-server`
- **Status:** `done`
- **Depends On:** `docs/specs/docker-runtime.md`
- **Date:** `2026-12-28`
- **Owner:** `whitesnowlandme@gmail.com`

---

## 1. Context and Objective

Atualmente o `aukai-runtime` opera exclusivamente via terminal interativo (`docker compose run --rm aukai`), o que impede interfaces clientes dedicadas (Windows, macOS, mobile ou web) de descobrir o runtime, verificar se o login oficial do Antigravity está ativo, conduzir esse login pela interface e conversar com múltiplas sessões simultâneas.

Esta especificação define o modo servidor do `aukai-runtime`, provendo:
1. **Endpoint de descoberta e saúde (`GET /health`)** usando a verificação oficial `agy login --status` (sem heurísticas nem leitura de tokens);
2. **Acionamento guiado do login oficial (`agy login --no-browser`)** pela interface sem interceptar, armazenar ou logar credenciais;
3. **Ponte WebSocket ACP (`ws://.../acp`)** conectada ao servidor nativo `agy acp --stdio --dangerously-skip-permissions` (o container é o ambiente isolado dedicado do assistente), com múltiplas sessões concorrentes e encerramento limpo;
4. **Isolamento estrito de rede** (`127.0.0.1` localmente e zero exposição pública na internet), mantendo 100% de retrocompatibilidade com o modo terminal existente.

## 2. Scope

### In Scope
- Modo servidor HTTP + WebSocket no `aukai-runtime` (`docker-compose.server.yml` + `aukai-server`), mantendo `docker compose run --rm aukai` 100% retrocompatível para uso em terminal.
- Endpoint `GET /health` retornando HTTP `200` com payload JSON estruturado contendo: `service` (`"aukai-runtime"`), `status` (`"ok"`), `version`, `protocol` (`"acp"`), `acp_path` (`"/acp"`), `authenticated` (`true | false`, verificado estritamente via `agy login --status`) e `active_sessions` (inteiro `>= 0`).
- Endpoints leves de orquestração do fluxo oficial de login sem armazenamento de credenciais:
  - `POST /auth/login/start`: executa `agy login --no-browser` no container e retorna a URL oficial de login do Google emitida pelo `agy`.
  - `POST /auth/login/code`: entrega o código digitado pelo usuário diretamente ao `stdin` do processo oficial `agy login --no-browser` em andamento e retorna `authenticated: true | false`, sem logar nem persistir o código ou tokens.
  - `GET /auth/login/status` e `POST /auth/login/cancel` para consulta e cancelamento limpo.
- Ponte WebSocket (`ws://.../acp`) transportando mensagens JSON-RPC 2.0 bidirecionais entre cada interface cliente e um processo dedicado `agy acp --stdio --dangerously-skip-permissions` rodando em `/home/aukai/assistant`.
- Suporte a **múltiplas sessões simultâneas** de clientes com isolamento e encerramento limpo dos processos filhos quando cada cliente desconecta.
- Isolamento de rede: bind estrito em `127.0.0.1` no host (`127.0.0.1:${AUKAI_PORT:-47821}:${AUKAI_PORT:-47821}`, nunca `0.0.0.0`).
- Encerramento gracioso (`SIGTERM` / `SIGINT`) finalizando conexões WebSocket, processos `agy acp` e eventual fluxo de login pendente, preservando `soul.md`, `memory.md` e `memory/`.

### Out of Scope (Non-Goals)
- Implementação das interfaces clientes (`aukai-windows`, `aukai-macos`, `aukai-web`, `aukai-ios`).
- Uso do Antigravity SDK ou reimplementação da lógica de agente fora do binário oficial `agy`.
- Interceptação, leitura, armazenamento ou proxy de tokens OAuth fora do binário oficial `agy`.
- Níveis granulares de permissão ou regras `Do Not` (o container isolado executa o `agy` em modo autônomo `--dangerously-skip-permissions`).
- Exposição pública na internet, autenticação multiusuário ou múltiplos tenants no mesmo container.

## 3. Business Rules and Edge Cases

- **`[BR-01]` Isolamento de Rede e Zero Exposição Pública:** O modo servidor nunca deve publicar portas em `0.0.0.0` na internet. Em execução local, o mapeamento de porta no `docker-compose.server.yml` deve vincular estritamente a `127.0.0.1:${AUKAI_PORT:-47821}:${AUKAI_PORT:-47821}`.
- **`[BR-02]` Endpoint de Descoberta e Saúde (`GET /health`) com `agy login --status`:** O servidor deve responder `200 OK` em `GET /health` com JSON contendo `service` (`"aukai-runtime"`), `status` (`"ok"`), `protocol` (`"acp"`), `acp_path` (`"/acp"`), `authenticated` (`true` ou `false`) e `active_sessions` (`>= 0`). O campo `authenticated` deve ser determinado exclusivamente pelo exit code do comando oficial `agy login --status` (`0` = autenticado, diferente de `0` = não autenticado), nunca lendo nem expondo arquivos de credenciais.
- **`[BR-03]` Fluxo Guiado de Login Oficial sem Captura de Credenciais:**
  - `POST /auth/login/start` inicia `agy login --no-browser`, extrai a URL oficial completa de autenticação emitida pelo `agy` e a devolve à interface para abertura no navegador padrão do usuário. Se já estiver autenticado, retorna `authenticated: true`.
  - `POST /auth/login/code` entrega o código fornecido pelo usuário diretamente ao `stdin` do processo `agy login --no-browser` ativo, aguarda conclusão drenando stdout/stderr e confirma via `agy login --status`.
  - O código submetido e quaisquer tokens nunca são gravados em disco, impressos em logs ou devolvidos em respostas.
  - Apenas um fluxo de login ativo é mantido por vez; novo `start` ou `cancel` encerra limpo qualquer processo anterior pendente.
- **`[BR-04]` Ponte ACP sobre WebSocket (`ws://.../acp`):** Cada conexão WebSocket em `/acp` inicia uma sessão dedicada vinculada a `agy acp --stdio --dangerously-skip-permissions` com diretório de trabalho `/home/aukai/assistant` (garantindo carregamento de `AGENTS.md`, `soul.md`, `memory.md`, `memory/` e `.agents/skills/`). Mensagens JSON-RPC inválidas retornam erro JSON-RPC `-32700` sem derrubar o servidor nem afetar outras conexões.
- **`[BR-05]` Múltiplas Sessões Simultâneas e Ciclo de Vida Limpo:** Múltiplas conexões WebSocket concorrentes operam de forma isolada. Ao desconectar qualquer cliente (normal ou abruptamente), o servidor encerra o processo filho `agy acp` correspondente sem deixar processos órfãos e atualiza `active_sessions`.
- **`[BR-06]` Execução Autônoma no Container Dedicado (YOLO):** Por rodar dentro do container isolado dedicado ao assistente, tanto a ponte ACP quanto o modo terminal executam `agy` com `--dangerously-skip-permissions` para evitar interrupções manuais na gravação silenciosa de memória (`BR-06` do núcleo).
- **`[BR-07]` Comportamento Quando Não Autenticado:** Com o volume `aukai-data` sem login do `agy`, o servidor sobe normalmente, reporta `authenticated: false` em `GET /health` e permite iniciar o fluxo guiado de login (`BR-03`); tentativas de operar `/acp` sem autenticação retornam erro JSON-RPC `-32001` sem travar o container.
- **`[BR-08]` Retrocompatibilidade Total com o Modo Terminal:** A execução tradicional (`docker compose run --rm aukai`, `agy login --no-browser`, `entrypoint.sh`, usuário não-root `aukai` uid `1000`, `name: aukai` e volume `aukai_aukai-data`) continua funcionando integralmente.
- **`[BR-09]` Encerramento Gracioso (`SIGTERM` / `SIGINT`):** Ao receber sinal de parada, o servidor fecha conexões WebSocket ativas, encerra processos filhos `agy acp` e eventual processo de login pendente de forma limpa, preservando integridade dos arquivos no volume.

## 4. Non-Functional Requirements and Constraints

- **Segurança e Privacidade:** Execução estritamente como usuário não-root `aukai` (`uid=1000`); zero logs ou persistência de códigos de autorização ou tokens OAuth; limite de 4 MiB por mensagem WebSocket/linha ACP contra consumo ilimitado de memória.
- **Portabilidade e Leveza:** Servidor leve em Python 3 stdlib (`asyncio`), sem dependências pip externas.
- **Conformidade de Termos de Uso:** Toda interação de agente e autenticação ocorre exclusivamente pelo binário oficial `agy`.

## 5. Acceptance Criteria (BDD / Gherkin)

- **Scenario 1 (Discovery & Unauthenticated Status via Official CLI):**
  - **Given** o servidor ACP do `aukai-runtime` rodando com volume `aukai-data` sem login do `agy`
  - **When** uma interface cliente consulta `GET /health`
  - **Then** o servidor responde HTTP `200` com `service: "aukai-runtime"`, `protocol: "acp"`, `acp_path: "/acp"`, `authenticated: false` e `active_sessions: 0`, determinado via `agy login --status` sem ler nem expor tokens
- **Scenario 2 (Guided Login Flow Without Token Storage):**
  - **Given** o servidor ACP ativo com `authenticated: false`
  - **When** o cliente aciona `POST /auth/login/start` e em seguida submete o código em `POST /auth/login/code`
  - **Then** o servidor devolve a URL oficial emitida por `agy login --no-browser`, repassa o código diretamente ao processo oficial do `agy` sem gravá-lo em logs/disco e `GET /health` passa a reportar `authenticated: true`
- **Scenario 3 (ACP WebSocket Handshake and Session Counting):**
  - **Given** o servidor ACP ativo e autenticado
  - **When** um cliente conecta em `ws://127.0.0.1:<porta>/acp` e envia uma requisição JSON-RPC válida (`initialize`)
  - **Then** a ponte encaminha ao `agy acp --stdio --dangerously-skip-permissions` em `/home/aukai/assistant`, retorna a resposta JSON-RPC pelo WebSocket e `GET /health` reflete `active_sessions: 1`
- **Scenario 4 (Multiple Concurrent Sessions and Clean Teardown):**
  - **Given** dois clientes conectados simultaneamente em `/acp`
  - **When** ambos trocam mensagens e o primeiro desconecta
  - **Then** ambos operam sem interferência (`active_sessions: 2` durante uso simultâneo), o processo do primeiro é encerrado sem derrubar o segundo (`active_sessions: 1`) e retorna a `0` ao desconectar o segundo, sem processos `agy` órfãos
- **Scenario 5 (Network Isolation & Zero Public Exposure):**
  - **Given** a configuração Docker Compose do `aukai-runtime`
  - **When** `docker compose config` é validado
  - **Then** o mapeamento de porta local vincula estritamente a `127.0.0.1`, `name: aukai` e o volume `aukai-data` são preservados e nenhuma porta pública em `0.0.0.0` é exposta
- **Scenario 6 (Terminal Mode Backwards Compatibility):**
  - **Given** a imagem atualizada do `aukai-runtime`
  - **When** o usuário executa o modo terminal tradicional ou a suíte `tests/verify-container.sh`
  - **Then** todos os cenários existentes de bootstrap, atualização de `AGENTS.md`, sync de `skills/`, preservação de `soul.md`/`memory/` e usuário não-root `uid=1000` continuam passando 100%

## 6. Decisions and References

- **Verificação oficial de login:** `agy login --status` (exit code `0`/`1`) em vez de heurísticas em `.gemini/`.
- **Login guiado pela interface:** orquestração de `agy login --no-browser` sem armazenar ou logar código ou tokens.
- **Execução autônoma (YOLO):** container dedicado executa `agy` com `--dangerously-skip-permissions` para manter captura silenciosa de memória sem fricção.
- **Implementação leve:** ponte HTTP + WebSocket em Python 3 stdlib (`asyncio`).
- **Referências:** [`docs/specs/docker-runtime.md`](docker-runtime.md) · [`docs/rules.md`](../rules.md).
