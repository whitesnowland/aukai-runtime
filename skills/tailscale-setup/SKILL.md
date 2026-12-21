---
name: tailscale-setup
description: >-
  Guia de configuração de acesso remoto privado com Tailscale (via Sidecar Docker)
  para o container do Aukai. Use esta skill quando o usuário perguntar como acessar
  o assistente remotamente a partir de outro dispositivo (ex.: Mac ou celular acessando
  container no Windows, Linux ou VPS), configurar rede privada, VPN, Tailscale ou usar
  o Aukai fora da máquina onde o container está rodando.
---

# Acesso Remoto Privado com Tailscale (Sidecar Docker)

Esta skill orienta o usuário a conectar o container do Aukai aos seus demais dispositivos
(Mac, celular, outro computador) usando uma rede privada **Tailscale** via **Sidecar Docker**
(`docker-compose.tailscale.yml`), sem abrir portas públicas na internet.

## Regras Obrigatórias

1. **Padrão oficial: Sidecar (`tailscale/tailscale`), nunca dentro da imagem do Aukai:**
   - O container `aukai` é propositalmente isolado (usuário não-root `aukai`, sem `CAP_NET_ADMIN`,
     sem portas públicas).
   - O overlay `docker-compose.tailscale.yml` sobe o container oficial
     `tailscale/tailscale:stable` ao lado do `aukai` e conecta ambos via
     `network_mode: service:tailscale`, usando `TS_USERSPACE=true` por padrão para funcionar
     em Windows (Docker Desktop/WSL2), Linux/VPS e macOS (Colima) sem `--privileged`.
2. **Não execute comandos privilegiados silenciosamente:** nunca tente rodar `sudo` ou instalar
   `tailscaled` dentro do container `aukai`. Forneça os comandos claros para o usuário executar
   no terminal do host.
3. **Privacidade e credenciais (tolerância zero):** nunca solicite, repita nem salve chaves de
   autenticação (`tskey-auth-...`), tokens ou senhas do Tailscale em `memory.md` ou `memory/`.

## Fluxo de Atendimento

### 1. Explicar a arquitetura em 1 parágrafo curto
Explique que o Aukai inclui um overlay oficial do Docker Compose (`docker-compose.tailscale.yml`)
que sobe um container sidecar do **Tailscale** compartilhando a rede com o container `aukai`.
Assim, o Aukai aparece como um dispositivo próprio na rede privada do usuário (ex.: `aukai`
via MagicDNS ou IP `100.x.y.z`), criptografado ponta a ponta (WireGuard) e sem expor nenhuma
porta no roteador ou firewall.

### 2. Diagnosticar o cenário antes de passar comandos
Se o usuário ainda não informou, pergunte de forma breve:
- **Onde o container do Aukai está rodando?** (Windows com Docker Desktop/WSL2, VPS/Linux ou macOS)
- **De qual dispositivo ele pretende acessar?** (macOS, celular iOS/Android, Windows ou Linux)

### 3. Guiar a ativação do Sidecar no Host do Container

#### Passo A — Subir o sidecar Tailscale com o Aukai
Na raiz do repositório Aukai (no Windows/PowerShell, Linux/VPS ou macOS):

- **Opção recomendada (login via link interativo — sem colar chave no terminal):**
  ```bash
  docker compose -f docker-compose.yml -f docker-compose.tailscale.yml up -d tailscale
  docker compose -f docker-compose.yml -f docker-compose.tailscale.yml logs -f tailscale
  ```
  Abra o link `https://login.tailscale.com/...` exibido nos logs para autorizar o dispositivo `aukai`.

- **Opção automatizada (com Auth Key gerada no painel do Tailscale em Settings -> Keys):**
  ```bash
  TS_AUTHKEY="tskey-auth-..." docker compose -f docker-compose.yml -f docker-compose.tailscale.yml up -d tailscale
  ```
  *(No PowerShell do Windows: `$env:TS_AUTHKEY="tskey-auth-..."; docker compose -f docker-compose.yml -f docker-compose.tailscale.yml up -d tailscale`)*
  Lembre o usuário de **nunca** colar a `TS_AUTHKEY` no chat nem salvá-la em arquivos versionados.

> Caso o usuário utilize o binário standalone `docker-compose` (ex.: Homebrew no macOS),
> substituir `docker compose` por `docker-compose`.
> Para personalizar o nome do dispositivo na Tailnet, definir `AUKAI_TAILSCALE_HOSTNAME=<nome>`.

#### Passo B — Executar o assistente conectado à rede do sidecar
```bash
docker compose -f docker-compose.yml -f docker-compose.tailscale.yml run --rm aukai
```

### 4. Guiar a instalação no Dispositivo Cliente (Mac / Celular / Outro PC)
1. Instalar o aplicativo oficial do **Tailscale** no dispositivo cliente (macOS, iOS, Android,
   Windows ou Linux) em https://tailscale.com/download.
2. Entrar com a **mesma conta Tailscale** usada na autorização do sidecar.
3. Confirmar no app ou no painel web do Tailscale que o dispositivo `aukai` aparece como **Connected**.

### 5. Validar conectividade e próximos passos
- Verificar o status e o IP privado do sidecar no host:
  ```bash
  docker compose -f docker-compose.yml -f docker-compose.tailscale.yml exec tailscale tailscale status
  docker compose -f docker-compose.yml -f docker-compose.tailscale.yml exec tailscale tailscale ip -4
  ```
- Testar o alcance a partir do dispositivo cliente:
  ```bash
  tailscale ping aukai
  ```
- **Conexão com futuras interfaces próprias (ACP):** explique que, com o sidecar ativo, o
  container `aukai` e o sidecar compartilham `localhost` internamente; assim, futuras interfaces
  clientes (macOS, mobile ou web) poderão se conectar diretamente ao endereço privado `aukai`
  na Tailnet (inclusive com HTTPS/WSS automático via `tailscale serve`) sem expor portas públicas.

## Alternativa (Tailscale no Host)
Se o usuário preferir não usar o sidecar Docker (por exemplo, já possui o app Tailscale instalado
no Windows/VPS e só quer acessar a máquina via SSH), oriente que ele pode simplesmente instalar
o Tailscale direto no SO hospedeiro e acessar via `ssh <usuario>@<ip-tailscale>` para rodar
`docker compose -f docker-compose.yml run --rm aukai`.
