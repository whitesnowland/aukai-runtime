# Changelog

Todas as mudanças relevantes deste repositório serão documentadas neste arquivo.

O formato segue [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) e este projeto adota [Semantic Versioning](https://semver.org/lang/pt-BR/).

## [Unreleased]

## [0.4.0] - 2026-12-30

### Added
- Endpoint HTTP somente leitura `GET /files?path=<caminho>` (`server/file_reader.py` + `server/aukai_server.py`) anunciado em `GET /health` via `"files_path": "/files"` (`workspace-file-reader`: `BR-01`–`BR-06`).
- Normalização de caminhos relativos, absolutos em `assistant_dir` e URIs `file://` (descartando fragmentos `#...`), confinamento estrito via `realpath`/`commonpath` + `O_NOFOLLOW` (bloqueando `../`, UNC/barra dupla, caminhos externos e symlinks externos com `403` sem vazar caminhos do sistema), limite seguro de `1 MiB` (`413`), rejeição de binários/não-UTF-8 (`415`) e `405` para métodos de escrita.
- Testes automatizados de integração e segurança em `tests/test_server.py` cobrindo `Scenario 1`–`Scenario 6`.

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
