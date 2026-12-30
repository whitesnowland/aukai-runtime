# Workspace File Reader Endpoint

- **Slug:** `workspace-file-reader`
- **Status:** `done`
- **Depends On:** `docs/specs/acp-runtime-server.md`
- **Date:** `2026-12-30`
- **Owner:** `whitesnowlandme@gmail.com`

---

## 1. Context and Objective

Para atender ao contrato de comportamento `internal-file-viewer` das interfaces clientes (como `aukai-windows` e futuramente `aukai-macos`), o cliente precisa carregar o conteúdo de arquivos internos citados pelo assistente na conversa (ex.: `soul.md`, `memory.md`, notas em `memory/` ou arquivos de código no workspace). Como o assistente roda isolado dentro do container do `aukai-runtime` — local ou remoto —, o cliente não pode abrir caminhos `file://` diretamente no sistema operacional do usuário.

Esta especificação define o endpoint HTTP **somente leitura** `GET /files` no servidor do `aukai-runtime`, garantindo confinamento estrito ao diretório autorizado do assistente (`assistant_dir`), proteção contra travessia de diretórios e symlinks externos, limite seguro de tamanho, rejeição de arquivos binários e resposta JSON padronizada sem dependências externas.

## 2. Scope

### In Scope
- Novo endpoint HTTP somente leitura `GET /files?path=<caminho>` no servidor `aukai-runtime` (`server/aukai_server.py`).
- Anúncio da capacidade em `GET /health` através do campo `"files_path": "/files"` mantendo 100% de retrocompatibilidade com clientes existentes.
- Normalização de caminhos recebidos em `path`:
  - caminhos relativos ao diretório do assistente (ex.: `soul.md`, `memory/notas.md`, `./memory/notas.md`);
  - caminhos absolutos dentro de `assistant_dir` (ex.: `/home/aukai/assistant/soul.md`) ou URIs `file:///home/aukai/assistant/soul.md` (descartando eventual fragmento `#L...`).
- Confinamento estrito ao `assistant_dir` (padrão `/home/aukai/assistant`) com resolução de `realpath` bloqueando travessias (`../`), caminhos externos (ex.: `/etc/passwd`, `/home/aukai/.gemini/...`) e symlinks que apontem para fora da raiz autorizada.
- Validação de tamanho máximo seguro (`1 MiB` = `1048576` bytes) antes da leitura completa em memória e rejeição de arquivos binários ou inválidos em UTF-8.
- Códigos HTTP e payload JSON consistentes para sucesso (`200`) e erros (`400`, `403`, `404`, `405`, `413`, `415`).
- Suíte automatizada de testes unitários/integração em `tests/test_server.py` cobrindo todos os cenários de leitura, segurança e limites.

### Out of Scope (Non-Goals)
- Escrita, criação, edição, renomeação ou exclusão de arquivos (`POST`, `PUT`, `PATCH`, `DELETE`).
- Listagem de diretórios ou navegador de árvore de arquivos (ex.: `GET /files/tree`).
- Entrega de arquivos binários ou mídia (imagens, áudio, vídeo, PDFs — serão tratados em especificação dedicada de *Media & Resources*).
- Implementação visual do visualizador nas interfaces clientes (`aukai-windows`, `aukai-macos`).
- Alteração no isolamento de rede do container (`127.0.0.1` localmente / rede privada Tailscale).

## 3. Business Rules and Edge Cases

- **`[BR-01]` Contrato do Endpoint Somente Leitura (`GET /files`):**
  - O servidor expõe `GET /files?path=<caminho>` (com decodificação correta de percent-encoding UTF-8 na query string) e anuncia `"files_path": "/files"` no payload de `GET /health`.
  - Qualquer método HTTP diferente de `GET` em `/files` retorna HTTP `405 Method Not Allowed` com `{ "error": "method_not_allowed", "message": "..." }`.
  - Parâmetro `path` ausente, vazio ou contendo caracteres de controle/byte nulo (`\x00`) retorna HTTP `400 Bad Request` com `{ "error": "invalid_path", "message": "..." }`.
- **`[BR-02]` Normalização de Referências e Confinamento Estrito em `assistant_dir`:**
  - Referências com prefixo `file://` (ex.: `file:///home/aukai/assistant/soul.md#L1-L5`), barras invertidas (`\`), prefixo `./` ou caminho absoluto iniciando em `assistant_dir` são normalizadas para um caminho relativo dentro de `assistant_dir` (descartando eventual fragmento `#...`).
  - O servidor resolve o caminho real (`realpath`) da raiz `assistant_dir` e do alvo (incluindo symlinks) e garante estritamente que o alvo reside dentro de `assistant_dir` (`commonpath == root_real` e `target_real != root_real`).
  - Qualquer tentativa de acessar caminhos fora de `assistant_dir` — incluindo `../`, caminhos absolutos externos (como `/etc/passwd` ou `/home/aukai/.gemini/...`) ou symlinks apontando para fora da raiz — retorna HTTP `403 Forbidden` com `{ "error": "forbidden", "message": "..." }` **sem vazar** caminhos reais do sistema operacional na resposta.
- **`[BR-03]` Arquivo Inexistente ou Diretório:**
  - Se o caminho confinado não existir ou apontar para um diretório (e não um arquivo regular), o servidor retorna HTTP `404 Not Found` com `{ "error": "not_found", "message": "..." }`.
- **`[BR-04]` Limite Seguro de Tamanho (`1 MiB`) e Rejeição de Binários:**
  - Antes de carregar o conteúdo completo, o servidor verifica o tamanho do arquivo (e aplica leitura limitada a `max_bytes + 1`). Se o arquivo exceder `1048576` bytes (`1 MiB`), retorna HTTP `413 Payload Too Large` com `{ "error": "file_too_large", "max_bytes": 1048576, "message": "..." }`.
  - Se o arquivo contiver byte nulo (`\x00`) ou não for texto UTF-8 válido, o servidor retorna HTTP `415 Unsupported Media Type` com `{ "error": "binary_not_supported", "message": "..." }`.
- **`[BR-05]` Payload Estruturado de Sucesso (`200 OK`):**
  - Para arquivos textuais válidos dentro do limite, retorna HTTP `200 OK` com `Content-Type: application/json; charset=utf-8`, `Cache-Control: no-store` e corpo:
    ```json
    {
      "path": "memory/notas.md",
      "name": "notas.md",
      "extension": ".md",
      "size_bytes": 1234,
      "encoding": "utf-8",
      "content": "..."
    }
    ```
  - O campo `path` sempre usa separador `/` relativo a `assistant_dir`, nunca expondo o prefixo absoluto do container (`/home/aukai/assistant/`).
- **`[BR-06]` Não Interferência e Retrocompatibilidade:**
  - O endpoint `/files` opera sem interromper conexões WebSocket `/acp` ativas, sem alterar arquivos no volume `aukai_aukai-data` e mantendo 100% de retrocompatibilidade com `/health`, `/auth/login/*`, `/acp` e o modo terminal.

## 4. Non-Functional Requirements and Constraints

- **Zero Dependências Externas:** implementado integralmente com Python 3 stdlib (mantendo leveza da imagem Docker).
- **Segurança e Privacidade:** execução como usuário não-root `aukai` (`uid=1000`); isolamento estrito fora de `/home/aukai/.gemini` e de diretórios do sistema; zero escrita em disco; zero vazamento de caminhos do host/container em mensagens de erro.
- **Baixa Latência:** resposta direta sem invocar subprocessos externos (como `agy login --status`), respeitando o isolamento de rede já garantido pelo runtime (`127.0.0.1` / rede privada).

## 5. Acceptance Criteria (BDD / Gherkin)

- **Scenario 1 (Read Relative and `file://` Workspace File):**
  - **Given** o servidor `aukai-runtime` rodando com `soul.md` e `memory/notas.md` dentro de `assistant_dir`
  - **When** o cliente solicita `GET /files?path=soul.md` ou `GET /files?path=file%3A%2F%2F%2Fhome%2Faukai%2Fassistant%2Fmemory%2Fnotas.md%23L1-L5`
  - **Then** o servidor responde HTTP `200` com `path` relativo normalizado, `name`, `extension`, `size_bytes`, `encoding: "utf-8"` e o `content` completo do arquivo
- **Scenario 2 (Health Announces File Reader Capability):**
  - **Given** o servidor `aukai-runtime` ativo
  - **When** o cliente consulta `GET /health`
  - **Then** o JSON mantém todos os campos existentes e inclui `"files_path": "/files"`
- **Scenario 3 (Block Path Traversal, External Paths and External Symlinks):**
  - **Given** o servidor `aukai-runtime` ativo com um symlink dentro de `assistant_dir` apontando para um arquivo fora da raiz
  - **When** o cliente solicita `../etc/passwd`, `/etc/passwd`, `/home/aukai/.gemini/config` ou o symlink externo via `GET /files`
  - **Then** todas as requisições retornam HTTP `403` com `error: "forbidden"` sem vazar conteúdo nem caminhos reais do sistema
- **Scenario 4 (Missing File, Directory and Invalid Path):**
  - **Given** o servidor `aukai-runtime` ativo
  - **When** o cliente solicita um arquivo inexistente, o nome de uma subpasta (`memory`) ou chama `GET /files` sem parâmetro `path`
  - **Then** arquivo inexistente e diretório retornam HTTP `404` (`error: "not_found"`) e `path` ausente/inválido retorna HTTP `400` (`error: "invalid_path"`)
- **Scenario 5 (Reject Oversized and Binary Files):**
  - **Given** o workspace contém um arquivo textual maior que `1 MiB` e um arquivo binário com bytes nulos/não-UTF-8
  - **When** o cliente solicita cada um via `GET /files`
  - **Then** o arquivo acima do limite retorna HTTP `413` (`error: "file_too_large"`) e o binário retorna HTTP `415` (`error: "binary_not_supported"`)
- **Scenario 6 (Read-Only Method Enforcement):**
  - **Given** o servidor `aukai-runtime` ativo
  - **When** um cliente envia `POST /files?path=soul.md` ou `DELETE /files?path=soul.md`
  - **Then** o servidor retorna HTTP `405` (`error: "method_not_allowed"`) e nenhum arquivo é criado ou modificado

## 6. Decisions and References

- **HTTP dedicado em vez de ACP:** o protocolo ACP não possui método de leitura sob demanda do servidor pelo cliente; HTTP em `GET /files` reaproveita o mesmo servidor `127.0.0.1:47821` e funciona igualmente local ou remotamente.
- **Resposta JSON padronizada:** entrega metadados (`path`, `name`, `extension`, `size_bytes`) junto ao conteúdo UTF-8 e erros uniformes sem risco de MIME sniffing.
- **Sem invocação de `agy login --status` por clique:** preserva resposta imediata no visualizador, apoiando-se no isolamento de rede já exigido pelo `aukai-runtime` e no confinamento estrito a `assistant_dir`.
- **Referências:**
  - Servidor ACP do runtime: [`docs/specs/acp-runtime-server.md`](acp-runtime-server.md)
  - Contrato de comportamento na interface Windows: `aukai-windows/docs/specs/internal-file-viewer.md`
