# Aukai Runtime

Ambiente de execução isolado em container Docker para o assistente pessoal **Aukai** — compatível com Linux/VPS, Windows (Docker Desktop/WSL2) e macOS (Colima/Docker), com volume persistente único (`aukai-data`), usuário não-root (`aukai`), zero portas públicas e overlay opcional de **Sidecar Tailscale**.

> Este repositório faz parte do ecossistema **[Aukai](https://github.com/whitesnowland/aukai)**. Consulte a documentação completa na [Wiki do Aukai](https://github.com/whitesnowland/aukai/tree/main/wiki) — especialmente [Instalação via Container (Docker / Colima)](https://github.com/whitesnowland/aukai/blob/main/wiki/container-docker.md).

---

## O que este repositório contém

```text
aukai-runtime/
├── Dockerfile                     # Imagem Linux não-root com Antigravity CLI (agy)
├── .dockerignore                  # Exclusões do contexto de build
├── docker-compose.yml             # Orquestração padrão (name: aukai, volume aukai-data:/home/aukai)
├── docker-compose.tailscale.yml   # Overlay opcional de Sidecar Tailscale (rede privada sem portas públicas)
├── entrypoint.sh                  # Validação de volume, bootstrap, AGENTS.md e sync de skills/
├── skills/                        # Skills específicas de ambiente (injetadas em .agents/skills/)
│   └── tailscale-setup/SKILL.md   # Guia sob demanda de acesso remoto privado com Tailscale
├── tests/
│   └── verify-container.sh        # Suíte automatizada de contrato e execução em container
└── docs/                          # Stoat Framework v2.0.0 (guides/, templates/, specs/, plans/)
```

---

## Integração com `aukai-core`

Este repositório consome o núcleo agnóstico **[`aukai-core`](https://github.com/whitesnowland/aukai-core)** durante o build da imagem via argumento configurável (`ARG AUKAI_CORE_REF`, fixado por padrão na tag `v0.1.0`), permitindo atualizar regras e skills comportamentais do núcleo sem alterar o runtime.

---

## Uso Básico

```bash
# 1. Build da imagem
docker compose build

# 2. Login inicial no Antigravity CLI (apenas na primeira vez)
docker compose run --rm aukai agy login --no-browser

# 3. Iniciar o assistente
docker compose run --rm aukai
```

### Com Sidecar Tailscale (acesso remoto privado)

```bash
docker compose -f docker-compose.yml -f docker-compose.tailscale.yml up -d tailscale
docker compose -f docker-compose.yml -f docker-compose.tailscale.yml run --rm aukai
```

> **Preservação de dados:** o projeto Compose declara explicitamente `name: aukai`, preservando o volume `aukai_aukai-data` (`soul.md`, `memory.md`, `memory/` e sessão do `agy`) em atualizações e recriações de imagem.

---

## Verificação e Testes

Para executar a suíte automatizada (`tests/verify-container.sh`), mantenha `aukai-core` clonado como diretório irmão (`../aukai-core`) ou informe o caminho via `AUKAI_CORE_DIR`:

```bash
./tests/verify-container.sh
# ou:
AUKAI_CORE_DIR=/caminho/para/aukai-core ./tests/verify-container.sh
```

---

## Governança e Desenvolvimento

Novas features seguem o **Stoat Framework `v2.0.0`** documentado em [`docs/guides/framework.md`](docs/guides/framework.md) e [`docs/guides/workflow.md`](docs/guides/workflow.md):
- **Especificações:** [`docs/specs/`](docs/specs/)
- **Planos de implementação:** [`docs/plans/`](docs/plans/)
- **Versionamento e commits:** [`docs/versioning.md`](docs/versioning.md)
