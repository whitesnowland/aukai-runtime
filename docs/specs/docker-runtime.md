# Execução do Assistente Aukai em Container Docker com Persistência

- **Slug:** `docker-runtime`
- **Status:** `done`
- **Depends On:** `docs/specs/personal-assistant-core.md`
- **Date:** `2026-12-17`
- **Owner:** `whitesnowlandme@gmail.com`

---

## 1. Contexto e Objetivo

Permitir que o assistente pessoal **Aukai** seja executado de forma isolada, reproduzível e portátil dentro de um **container Docker** — tanto localmente quanto em uma **VPS** acessada via terminal/SSH — com **persistência garantida** dos dados pessoais do assistente (`soul.md`, `memory.md` e `memory/[assunto].md`) em um volume nomeado do Docker.

Ao empacotar o Aukai em Docker com volumes persistentes e execução via terminal, o usuário consegue recriar ou atualizar a imagem do container para novas versões do Aukai sem perder sua persona, suas memórias nem precisar reconfigurar o ambiente do zero.

## 2. Escopo

### In Scope
- `Dockerfile` e `docker-compose.yml` para construir e executar o Aukai em container Linux com acesso via terminal (interativo ou por comando).
- Instalação/disponibilização do **Antigravity CLI (`agy`)** no container, operando sobre o workspace persistente do assistente.
- **Volume nomeado único do Docker** garantindo a persistência da estrutura canônica do assistente (`AGENTS.md`, `soul.md`, `memory.md` e subpasta `memory/`) e da sessão do ambiente ao recriar o container.
- Entrypoint de inicialização que:
  - Em volume vazio, cria automaticamente a estrutura canônica (`AGENTS.md`, `soul.md`, `memory.md` e `memory/`).
  - Em volume já existente, **atualiza automaticamente `AGENTS.md`** com a versão da imagem Docker e **preserva integralmente** `soul.md`, `memory.md` e `memory/[assunto].md`.
- Execução sem exposição de portas de rede (uso estritamente via terminal local ou SSH na VPS).
- Tratamento claro de erros caso o volume persistente não tenha permissão de escrita ou esteja indisponível.
- Documentação prática de build, login inicial (`agy login`), uso diário via terminal e backup do volume.

### Out of Scope (Non-Goals)
- Exposição como web service HTTP/WebSocket, API REST, interface web própria ou reverse proxy HTTPS (fica para uma especificação futura dedicada).
- Abertura de portas de rede públicas no container.
- Uso do **Antigravity SDK**.
- Orquestração multi-nó (Kubernetes, Docker Swarm) ou suporte multiusuário.
- Persistência de pacotes do sistema operacional ou ferramentas instaladas dinamicamente pelo assistente no container (tratamento do container como VM/ambiente pessoal mutável fica para uma especificação futura dedicada).
- Substituição da memória em arquivos Markdown por bancos de dados externos.

## 3. Regras de Negócio e Casos de Borda

- **`[BR-01]` Execução via Terminal sem Portas Expostas:** O container deve ser operado via terminal (`docker compose run` / `docker compose exec` executando `agy` no diretório do assistente) e não deve expor portas de rede por padrão.
- **`[BR-02]` Bootstrap Automático em Volume Vazio:** Ao subir o container com o volume do assistente vazio, o entrypoint deve provisionar automaticamente `AGENTS.md`, `soul.md` (`status: skeleton`), `memory.md` (`status: skeleton`) e a subpasta `memory/`.
- **`[BR-03]` Persistência Inviolável de Persona e Memória:** Reiniciar, destruir, recriar ou atualizar a imagem do container nunca pode sobrescrever, truncar ou apagar `soul.md`, `memory.md` nem qualquer arquivo em `memory/` já existente no volume persistente.
- **`[BR-04]` Atualização Automática de `AGENTS.md`:** A cada inicialização do container, o entrypoint deve atualizar `AGENTS.md` no volume do assistente com a versão empacotada na imagem Docker atual, garantindo que melhorias nas regras do Aukai sejam aplicadas automaticamente sem afetar `soul.md`, `memory.md` ou `memory/`.
- **`[BR-05]` Proteção contra Volume Inválido ou Sem Permissão:** Caso o diretório montado do volume do assistente não seja gravável ou apresente conflito (ex.: arquivo comum no lugar da pasta `memory/`), o entrypoint deve encerrar com mensagem de erro clara e código de saída diferente de zero, sem corromper arquivos existentes.
- **`[BR-06]` Execução como Usuário Não-Root (Boas Práticas de Segurança):** O container deve evitar executar a sessão do assistente como `root` quando tecnicamente viável, mantendo permissões compatíveis com o volume montado.

## 4. Requisitos Não-Funcionais e Restrições

- **Portabilidade:** Compatível com Docker Engine / Docker Compose em Linux (VPS) e macOS (Docker Desktop / Colima / OrbStack).
- **Backup e Migração Simples:** Todos os dados do assistente (`soul.md`, `memory.md`, `memory/`) devem ficar isolados em um volume nomeado do Docker dedicado, permitindo consulta/edição via conversa com a própria IA e backup/migração padrão via comandos de volume do Docker.
- **Segurança de Credenciais:** Nenhuma credencial ou token de autenticação do `agy` CLI pode ser gravado dentro da imagem Docker (build-time) nem dentro da pasta de memória do assistente.
- **Consistência com o Núcleo:** Todo o comportamento conversacional, onboarding mínimo (apenas nome), captura silenciosa/reativa e privacidade de `docs/specs/personal-assistant-core.md` deve funcionar integralmente dentro do container.

## 5. Critérios de Aceite (BDD / Gherkin)

- **Scenario 1 (Primeira subida com volume vazio):**
  - **Given** o container Docker do Aukai é iniciado pela primeira vez com o volume do assistente vazio
  - **When** o entrypoint conclui a inicialização
  - **Then** o volume contém `AGENTS.md`, `soul.md` (`status: skeleton`), `memory.md` (`status: skeleton`) e a subpasta `memory/`, pronto para o onboarding via `agy` no terminal.

- **Scenario 2 (Persistência após recriação do container):**
  - **Given** o assistente já possui `soul.md` personalizado (ex.: `Kael`) e memórias gravadas em `memory.md` e `memory/[assunto].md` dentro do volume persistente
  - **When** o container é removido e recriado apontando para o mesmo volume
  - **Then** `soul.md`, `memory.md` e todos os arquivos em `memory/` permanecem intactos e uma nova sessão `agy` no container retoma a persona e as memórias sem repetir o onboarding.

- **Scenario 3 (Atualização automática de `AGENTS.md` ao atualizar a imagem):**
  - **Given** existe um volume persistente já personalizado com uma versão antiga de `AGENTS.md`, além de `soul.md` e `memory.md` inicializados e arquivos em `memory/`
  - **When** o container sobe com uma nova versão da imagem Docker contendo um `AGENTS.md` atualizado
  - **Then** o `AGENTS.md` no volume é atualizado automaticamente para a nova versão da imagem, enquanto `soul.md`, `memory.md` e `memory/*.md` permanecem 100% preservados.

- **Scenario 4 (Falha explícita em volume não gravável):**
  - **Given** o volume do assistente é montado em modo somente leitura ou sem permissão de escrita
  - **When** o container tenta inicializar
  - **Then** o entrypoint falha com mensagem de erro clara e código de saída diferente de zero, sem falha silenciosa.

## 6. Decisões e Referências

- **Decisões Registradas:**
  - Escopo focado exclusivamente em **Docker com persistência e execução via terminal** (sem web service HTTP nem exposição de portas nesta spec; web service ficará para uma spec futura).
  - Atualização de `AGENTS.md`: **automática na subida do container**, preservando integralmente `soul.md`, `memory.md` e `memory/`.
  - Persistência em **um único volume nomeado do Docker** (dados do assistente consultados e editados pelo usuário por meio da própria IA).
- **Evolução futura registrada (fora desta spec):** Tratar o container como uma "VM pessoal" do assistente — permitindo que ferramentas, pacotes e utilitários instalados dinamicamente pelo próprio assistente também sejam persistidos entre recriações — será abordado em uma especificação futura dedicada (em conjunto com [`docs/specs/environment-tools-and-mcp.md`](environment-tools-and-mcp.md) e [`docs/specs/assistant-permissions.md`](assistant-permissions.md)).
- **Referências:** [`docs/specs/personal-assistant-core.md`](personal-assistant-core.md) · [`docs/framework.md`](../framework.md) · [`docs/rules.md`](../rules.md).
