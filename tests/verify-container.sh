#!/usr/bin/env sh
set -eu

SCRIPT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
REPO_ROOT=$(CDPATH='' cd -- "$SCRIPT_DIR/.." && pwd)
ENTRYPOINT="$REPO_ROOT/entrypoint.sh"
AUKAI_CORE_DIR="${AUKAI_CORE_DIR:-$REPO_ROOT/../aukai-core}"
INIT_SCRIPT="$AUKAI_CORE_DIR/scripts/init-assistant.sh"
DOCKERFILE="$REPO_ROOT/Dockerfile"
DOCKERIGNORE="$REPO_ROOT/.dockerignore"
COMPOSE_FILE="$REPO_ROOT/docker-compose.yml"
TAILSCALE_COMPOSE_FILE="$REPO_ROOT/docker-compose.tailscale.yml"
RUNTIME_SKILLS_DIR="$REPO_ROOT/skills"
TAILSCALE_SKILL="$RUNTIME_SKILLS_DIR/tailscale-setup/SKILL.md"

TMP_DIR=""
TEST_VOLUME=""
PASS_COUNT=0
FAIL_COUNT=0

cleanup() {
  if [ -n "$TMP_DIR" ] && [ -d "$TMP_DIR" ]; then
    chmod -R u+w "$TMP_DIR" 2>/dev/null || true
    rm -rf "$TMP_DIR"
  fi
  if [ -n "$TEST_VOLUME" ] && command -v docker >/dev/null 2>&1; then
    docker volume rm -f "$TEST_VOLUME" >/dev/null 2>&1 || true
  fi
}

trap cleanup EXIT INT TERM

pass() {
  PASS_COUNT=$((PASS_COUNT + 1))
  printf 'PASS: %s\n' "$1"
}

fail() {
  FAIL_COUNT=$((FAIL_COUNT + 1))
  printf 'FAIL: %s\n' "$1" >&2
}

assert_file() {
  if [ -f "$1" ]; then
    pass "$2"
  else
    fail "$2 (arquivo ausente: $1)"
  fi
}

assert_grep() {
  pattern="$1"
  file_path="$2"
  label="$3"

  if grep -Eq "$pattern" "$file_path"; then
    pass "$label"
  else
    fail "$label (padrao '$pattern' nao encontrado em $file_path)"
  fi
}

assert_not_grep() {
  pattern="$1"
  file_path="$2"
  label="$3"

  if grep -Eq "$pattern" "$file_path"; then
    fail "$label (padrao proibido '$pattern' encontrado em $file_path)"
  else
    pass "$label"
  fi
}

test_static_contract() {
  assert_file "$DOCKERFILE" "Dockerfile existe"
  assert_file "$DOCKERIGNORE" ".dockerignore existe"
  assert_file "$COMPOSE_FILE" "docker-compose.yml existe"
  assert_file "$ENTRYPOINT" "entrypoint.sh existe"

  if [ -x "$ENTRYPOINT" ]; then
    pass "entrypoint.sh possui permissao de execucao"
  else
    fail "entrypoint.sh nao possui permissao de execucao"
  fi

  if sh -n "$ENTRYPOINT"; then
    pass "entrypoint.sh valido sintaticamente (sh -n)"
  else
    fail "entrypoint.sh possui erro de sintaxe"
  fi

  assert_grep '^ARG AUKAI_CORE_REF=' "$DOCKERFILE" "Dockerfile parametriza versao do aukai-core via ARG AUKAI_CORE_REF"
  assert_grep '^USER aukai$' "$DOCKERFILE" "Dockerfile executa como usuario nao-root aukai"
  assert_grep '/usr/local/bin/agy' "$DOCKERFILE" "Dockerfile expoe agy em /usr/local/bin"
  assert_grep 'aukai-entrypoint\.sh' "$DOCKERFILE" "Dockerfile configura entrypoint do Aukai"
  assert_not_grep 'antigravity-sdk' "$DOCKERFILE" "Dockerfile nao utiliza Antigravity SDK"

  assert_grep '^name: aukai$' "$COMPOSE_FILE" "docker-compose.yml fixa nome do projeto como aukai"
  assert_not_grep '^[[:space:]]*ports:' "$COMPOSE_FILE" "docker-compose.yml nao expoe portas de rede"
  assert_grep 'aukai-data:/home/aukai' "$COMPOSE_FILE" "docker-compose.yml monta volume nomeado unico aukai-data"

  assert_file "$TAILSCALE_COMPOSE_FILE" "docker-compose.tailscale.yml existe"
  assert_grep 'tailscale/tailscale:stable' "$TAILSCALE_COMPOSE_FILE" "overlay Tailscale usa imagem oficial tailscale/tailscale:stable"
  assert_grep 'network_mode: service:tailscale' "$TAILSCALE_COMPOSE_FILE" "overlay Tailscale conecta aukai ao sidecar via network_mode"
  assert_grep 'aukai-tailscale-state:/var/lib/tailscale' "$TAILSCALE_COMPOSE_FILE" "overlay Tailscale persiste estado em volume dedicado"
  assert_not_grep '^[[:space:]]*ports:' "$TAILSCALE_COMPOSE_FILE" "overlay Tailscale nao expoe portas publicas"

  assert_file "$TAILSCALE_SKILL" "skills/tailscale-setup/SKILL.md existe"
  assert_grep '^name: tailscale-setup$' "$TAILSCALE_SKILL" "SKILL.md define frontmatter name: tailscale-setup"
  assert_grep '^description:' "$TAILSCALE_SKILL" "SKILL.md define frontmatter description para gatilho"
}

test_entrypoint_scenarios() {
  if [ ! -x "$INIT_SCRIPT" ]; then
    fail "Scenario 1-4 (local): init-assistant.sh nao encontrado em '$INIT_SCRIPT'. Clone whitesnowland/aukai-core como diretorio irmao (../aukai-core) ou exporte AUKAI_CORE_DIR=/caminho/para/aukai-core."
    return 0
  fi

  TMP_DIR=$(mktemp -d "${TMPDIR:-/tmp}/aukai-docker-verify.XXXXXX")
  data_dir="$TMP_DIR/assistant"

  # Scenario 1: volume vazio -> bootstrap automatico + skills de runtime
  AUKAI_DATA_DIR="$data_dir" AUKAI_INIT_SCRIPT="$INIT_SCRIPT" AUKAI_RUNTIME_SKILLS_DIR="$RUNTIME_SKILLS_DIR" "$ENTRYPOINT" true
  assert_file "$data_dir/AGENTS.md" "Scenario 1 (local): cria AGENTS.md em diretorio vazio"
  assert_file "$data_dir/soul.md" "Scenario 1 (local): cria soul.md em diretorio vazio"
  assert_file "$data_dir/memory.md" "Scenario 1 (local): cria memory.md em diretorio vazio"
  assert_file "$data_dir/.agents/skills/tailscale-setup/SKILL.md" "Scenario 1 (local): provisiona skill tailscale-setup em .agents/skills/"
  assert_grep '^status: skeleton$' "$data_dir/soul.md" "Scenario 1 (local): soul.md inicia em status: skeleton"
  assert_grep '^status: skeleton$' "$data_dir/memory.md" "Scenario 1 (local): memory.md inicia em status: skeleton"

  # Scenario 2 & 3: persistencia + atualizacao automatica de AGENTS.md e runtime skills
  printf '%s\n' '---' 'status: initialized' 'name: "Kael"' '---' > "$data_dir/soul.md"
  printf '%s\n' '---' 'status: initialized' '---' '| Projetos | memory/projetos.md |' > "$data_dir/memory.md"
  printf '%s\n' '# Projetos' '- Aukai Docker' > "$data_dir/memory/projetos.md"
  printf '%s\n' '# old-agents-marker' > "$data_dir/AGENTS.md"
  printf '%s\n' '# old-skill-marker' > "$data_dir/.agents/skills/tailscale-setup/SKILL.md"
  mkdir -p "$data_dir/.agents/skills/minha-skill"
  printf '%s\n' '---' 'name: minha-skill' '---' '# Custom User Skill' > "$data_dir/.agents/skills/minha-skill/SKILL.md"

  AUKAI_DATA_DIR="$data_dir" AUKAI_INIT_SCRIPT="$INIT_SCRIPT" AUKAI_RUNTIME_SKILLS_DIR="$RUNTIME_SKILLS_DIR" "$ENTRYPOINT" true
  assert_grep 'name: "Kael"' "$data_dir/soul.md" "Scenario 2 (local): preserva soul.md personalizado"
  assert_grep 'memory/projetos\.md' "$data_dir/memory.md" "Scenario 2 (local): preserva memory.md personalizado"
  assert_grep 'Aukai Docker' "$data_dir/memory/projetos.md" "Scenario 2 (local): preserva memory/projetos.md"
  assert_grep 'Custom User Skill' "$data_dir/.agents/skills/minha-skill/SKILL.md" "Scenario 2 (local): preserva skill customizada do usuario"
  assert_not_grep 'old-agents-marker' "$data_dir/AGENTS.md" "Scenario 3 (local): atualiza AGENTS.md automaticamente"
  assert_not_grep 'old-skill-marker' "$data_dir/.agents/skills/tailscale-setup/SKILL.md" "Scenario 3 (local): atualiza skill de runtime automaticamente"

  # Scenario 4a: conflito estrutural (memory como arquivo)
  conflict_dir="$TMP_DIR/conflict"
  mkdir -p "$conflict_dir"
  printf 'not-a-dir\n' > "$conflict_dir/memory"
  if AUKAI_DATA_DIR="$conflict_dir" AUKAI_INIT_SCRIPT="$INIT_SCRIPT" "$ENTRYPOINT" true 2>/dev/null; then
    fail "Scenario 4 (local): deveria falhar quando memory e um arquivo"
  else
    pass "Scenario 4 (local): falha explicitamente quando memory e um arquivo"
  fi

  # Scenario 4b: diretorio somente leitura
  ro_dir="$TMP_DIR/readonly"
  mkdir -p "$ro_dir"
  chmod 555 "$ro_dir"
  if AUKAI_DATA_DIR="$ro_dir" AUKAI_INIT_SCRIPT="$INIT_SCRIPT" "$ENTRYPOINT" true 2>/dev/null; then
    fail "Scenario 4 (local): deveria falhar em diretorio somente leitura"
  else
    pass "Scenario 4 (local): falha explicitamente em diretorio somente leitura"
  fi
  chmod 755 "$ro_dir"
}

test_container_runtime() {
  if ! command -v docker >/dev/null 2>&1; then
    printf 'INFO: docker nao encontrado no PATH; testes reais de container ignorados.\n'
    return 0
  fi

  if (cd "$REPO_ROOT" && docker compose -f "$COMPOSE_FILE" config --quiet 2>/dev/null); then
    pass "docker compose -f docker-compose.yml config valido"
  elif command -v docker-compose >/dev/null 2>&1 && (cd "$REPO_ROOT" && docker-compose -f "$COMPOSE_FILE" config --quiet 2>/dev/null); then
    pass "docker-compose -f docker-compose.yml config valido"
  else
    fail "docker compose / docker-compose config falhou"
    return 0
  fi

  if (cd "$REPO_ROOT" && docker compose -f "$COMPOSE_FILE" -f "$TAILSCALE_COMPOSE_FILE" config --quiet 2>/dev/null); then
    pass "docker compose overlay Tailscale valido"
  elif command -v docker-compose >/dev/null 2>&1 && (cd "$REPO_ROOT" && docker-compose -f "$COMPOSE_FILE" -f "$TAILSCALE_COMPOSE_FILE" config --quiet 2>/dev/null); then
    pass "docker-compose overlay Tailscale valido"
  else
    fail "docker compose / docker-compose overlay Tailscale falhou"
    return 0
  fi

  if ! docker image inspect aukai:latest >/dev/null 2>&1; then
    printf 'INFO: imagem aukai:latest nao encontrada; execute "docker compose build" para testes de container.\n'
    return 0
  fi

  TEST_VOLUME="aukai-verify-vol-$$"
  docker volume create "$TEST_VOLUME" >/dev/null

  # Container Scenario 1: volume nomeado vazio + usuario nao-root + agy funcional + skill de runtime
  uid_out=$(docker run --rm -v "$TEST_VOLUME:/home/aukai" aukai:latest sh -c 'id -u && agy --version >/dev/null && test -f AGENTS.md && test -f soul.md && test -f memory.md && test -d memory && test -f .agents/skills/tailscale-setup/SKILL.md')
  if [ "$uid_out" = "1000" ]; then
    pass "Scenario 1 (container): volume vazio provisionado, skill tailscale-setup presente, agy funcional e uid=1000"
  else
    fail "Scenario 1 (container): falha na inicializacao ou UID inesperado ($uid_out)"
  fi

  # Container Scenario 2 & 3: personaliza dados + skill custom + simula AGENTS.md/skill antigos -> recria container
  docker run --rm -v "$TEST_VOLUME:/home/aukai" aukai:latest sh -c '
    printf "%s\n" "---" "status: initialized" "name: \"Kael\"" "---" > soul.md
    printf "%s\n" "---" "status: initialized" "---" "| Projetos | memory/projetos.md |" > memory.md
    printf "%s\n" "# Projetos" "- Persistencia Real" > memory/projetos.md
    printf "%s\n" "# old-container-agents" > AGENTS.md
    printf "%s\n" "# old-container-skill" > .agents/skills/tailscale-setup/SKILL.md
    mkdir -p .agents/skills/minha-skill
    printf "%s\n" "---" "name: minha-skill" "---" "# Custom Container Skill" > .agents/skills/minha-skill/SKILL.md
  '

  if docker run --rm -v "$TEST_VOLUME:/home/aukai" aukai:latest sh -c '
    grep -q "name: \"Kael\"" soul.md &&
    grep -q "memory/projetos.md" memory.md &&
    grep -q "Persistencia Real" memory/projetos.md &&
    grep -q "Custom Container Skill" .agents/skills/minha-skill/SKILL.md &&
    ! grep -q "old-container-agents" AGENTS.md &&
    ! grep -q "old-container-skill" .agents/skills/tailscale-setup/SKILL.md
  '; then
    pass "Scenario 2 e 3 (container): recriacao preserva soul.md/memory/skill custom e atualiza AGENTS.md e runtime skills"
  else
    fail "Scenario 2 e 3 (container): persistencia ou atualizacao automatica de AGENTS.md/runtime skills falhou"
  fi

  # Container Scenario 4: volume montado somente leitura falha explicitamente
  if docker run --rm -v "$TEST_VOLUME:/home/aukai:ro" aukai:latest true 2>/dev/null; then
    fail "Scenario 4 (container): deveria falhar quando volume esta somente leitura"
  else
    pass "Scenario 4 (container): falha explicitamente em volume somente leitura"
  fi
}

main() {
  test_static_contract
  test_entrypoint_scenarios
  test_container_runtime

  printf '\nResultado: %d passou, %d falhou.\n' "$PASS_COUNT" "$FAIL_COUNT"
  if [ "$FAIL_COUNT" -ne 0 ]; then
    exit 1
  fi
}

main "$@"
