# Changelog

Todas as mudanças relevantes deste repositório serão documentadas neste arquivo.

O formato segue [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) e este projeto adota [Semantic Versioning](https://semver.org/lang/pt-BR/).

## [Unreleased]

## [0.3.0] - 2026-12-28

### Added
- Servidor leve HTTP + WebSocket ACP em Python 3 stdlib (`server/aukai_server.py`, `server/auth_manager.py`, `scripts/aukai-server.sh` e `docker-compose.server.yml` com bind estrito em `127.0.0.1:47821`), provendo `GET /health` via `agy login --status`, fluxo guiado de login oficial (`agy login --no-browser`) sem armazenamento de credenciais e ponte `ws://.../acp` sobre `agy acp --stdio --dangerously-skip-permissions` com múltiplas sessões simultâneas (`acp-runtime-server`: `BR-01`–`BR-09`).
- Suíte unitária e de integração do servidor ACP em `tests/test_server.py` integrada a `tests/verify-container.sh`.

### Changed
- Execução do `agy` no container (modo terminal em `entrypoint.sh` e modo servidor ACP em `server/aukai_server.py`) padronizada em modo autônomo (`--dangerously-skip-permissions`), já isolado pelo container não-root e volume dedicado.

## [0.2.0] - 2026-12-18

### Added
- Extração inicial do módulo `runtime/` a partir do monorepo [`whitesnowland/aukai`](https://github.com/whitesnowland/aukai) (`docker-runtime` `v0.2.0` e `tailscale-runtime-skill`).
- Container Linux não-root (`Dockerfile`, `.dockerignore`, `docker-compose.yml` com `name: aukai` e volume `aukai-data`), `entrypoint.sh` não-destrutivo e suíte `tests/verify-container.sh`.
- Overlay opcional de Sidecar Tailscale (`docker-compose.tailscale.yml`) e camada `skills/` com a skill nativa `tailscale-setup/SKILL.md`.
- Base de governança do Stoat Framework `v2.0.0` em `docs/` (`docs/guides/`, `docs/templates/` e `docs/examples/`).
