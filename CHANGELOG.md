# Changelog

Todas as mudanças relevantes deste repositório serão documentadas neste arquivo.

O formato segue [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) e este projeto adota [Semantic Versioning](https://semver.org/lang/pt-BR/).

## [Unreleased]

### Added
- Extração inicial do módulo `runtime/` a partir do monorepo [`whitesnowland/aukai`](https://github.com/whitesnowland/aukai) (`docker-runtime` `v0.2.0` e `tailscale-runtime-skill`).
- Container Linux não-root (`Dockerfile`, `.dockerignore`, `docker-compose.yml` com `name: aukai` e volume `aukai-data`), `entrypoint.sh` não-destrutivo e suíte `tests/verify-container.sh`.
- Overlay opcional de Sidecar Tailscale (`docker-compose.tailscale.yml`) e camada `skills/` com a skill nativa `tailscale-setup/SKILL.md`.
- Base de governança do Stoat Framework `v2.0.0` em `docs/` (`docs/guides/`, `docs/templates/` e `docs/examples/`).
