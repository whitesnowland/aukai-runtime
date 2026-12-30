# Aukai Runtime

Ambiente de execução isolado em container Docker para o assistente pessoal **Aukai** — compatível com Linux/VPS, Windows (Docker Desktop/WSL2) e macOS (Colima/Docker), com volume persistente único (`aukai-data`), usuário não-root (`aukai`), zero portas públicas, overlay opcional de **Sidecar Tailscale** e **servidor ACP (`GET /health`, login guiado e `ws://.../acp`)**.

> Este repositório faz parte do ecossistema **[Aukai](https://github.com/whitesnowland/aukai)**. Consulte a documentação completa na [Wiki do Aukai](https://github.com/whitesnowland/aukai/tree/main/wiki).

---

## O que este repositório contém

```text
aukai-runtime/
├── Dockerfile                     # Imagem Linux não-root com agy e python3
├── .dockerignore                  # Exclusões do contexto de build
├── docker-compose.yml             # Orquestração padrão em modo terminal (name: aukai, volume aukai-data)
├── docker-compose.server.yml      # Overlay de modo servidor ACP (bind estrito 127.0.0.1:47821)
├── docker-compose.tailscale.yml   # Overlay opcional de Sidecar Tailscale
├── entrypoint.sh                  # Validação de volume, bootstrap, AGENTS.md e sync de skills/
├── scripts/
│   └── aukai-server.sh            # Entrada do servidor HTTP + WebSocket ACP
├── server/
│   ├── aukai_server.py            # Servidor leve HTTP (/health, /files, /auth/login/*) + WebSocket (/acp)
│   ├── auth_manager.py            # Orquestrador oficial via agy login --status / --no-browser
│   └── file_reader.py             # Leitor somente leitura confinado ao workspace (GET /files)
├── skills/
│   └── tailscale-setup/SKILL.md   # Guia sob demanda de acesso remoto privado com Tailscale
├── tests/
│   ├── test_server.py             # Suíte unitária/integração do servidor ACP
│   └── verify-container.sh        # Suíte automatizada de contrato e execução em container
└── docs/                          # Stoat Framework v2.0.0 (guides/, templates/, specs/, plans/)
```

---

## Uso no Modo Servidor ACP (para Interfaces Clientes)

```bash
# 1. Build e subida do servidor ACP vinculado exclusivamente a 127.0.0.1:47821
docker compose -f docker-compose.yml -f docker-compose.server.yml up -d --build

# 2. Verificar saúde e autenticação oficial (agy login --status)
curl http://127.0.0.1:47821/health
```

- **Endpoints expostos localmente em `127.0.0.1:47821`:**
  - `GET /health` — identificação, `files_path: "/files"`, `authenticated` (via `agy login --status`) e `active_sessions`.
  - `GET /files?path=<caminho>` — leitura segura somente leitura de arquivos UTF-8 confinados a `/home/aukai/assistant` (limite `1 MiB`, bloqueio `403` para travessias/symlinks externos e rejeição `415` para binários).
  - `POST /auth/login/start` / `POST /auth/login/code` / `GET /auth/login/status` / `POST /auth/login/cancel` — login oficial guiado (`agy login --no-browser`) sem armazenar nem logar tokens.
  - `ws://127.0.0.1:47821/acp` — ponte WebSocket JSON-RPC 2.0 sobre `agy acp --stdio --dangerously-skip-permissions` com múltiplas sessões concorrentes.

---

## Uso no Modo Terminal (100% Retrocompatível)

```bash
# 1. Build da imagem
docker compose build

# 2. Login inicial no Antigravity CLI (apenas na primeira vez)
docker compose run --rm aukai agy login --no-browser

# 3. Iniciar o assistente
docker compose run --rm aukai
```

> **Preservação de dados:** o projeto Compose declara explicitamente `name: aukai`, preservando o volume `aukai_aukai-data` (`soul.md`, `memory.md`, `memory/` e sessão do `agy`) em atualizações e recriações de imagem.

---

## Verificação e Testes

```bash
python3 -m unittest discover -s tests -v
AUKAI_CORE_DIR=../aukai-core ./tests/verify-container.sh
```
