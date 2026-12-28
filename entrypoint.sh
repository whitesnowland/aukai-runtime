#!/usr/bin/env sh
set -eu

AUKAI_DATA_DIR="${AUKAI_DATA_DIR:-/home/aukai/assistant}"
AUKAI_INIT_SCRIPT="${AUKAI_INIT_SCRIPT:-/opt/aukai/scripts/init-assistant.sh}"
AUKAI_RUNTIME_SKILLS_DIR="${AUKAI_RUNTIME_SKILLS_DIR:-/opt/aukai/runtime-skills}"

fail() {
  printf 'Erro (aukai-entrypoint): %s\n' "$1" >&2
  exit 1
}

validate_environment() {
  if [ ! -x "$AUKAI_INIT_SCRIPT" ]; then
    fail "script de inicializacao nao encontrado ou sem permissao de execucao: $AUKAI_INIT_SCRIPT"
  fi

  if [ -e "$AUKAI_DATA_DIR" ] && [ ! -d "$AUKAI_DATA_DIR" ]; then
    fail "caminho do volume nao e um diretorio: $AUKAI_DATA_DIR"
  fi

  if ! mkdir -p "$AUKAI_DATA_DIR" 2>/dev/null; then
    fail "nao foi possivel criar o diretorio do assistente (verifique permissoes do volume): $AUKAI_DATA_DIR"
  fi

  probe_file="$AUKAI_DATA_DIR/.aukai-write-check.$$"
  if ! (: > "$probe_file") 2>/dev/null; then
    fail "diretorio do volume nao possui permissao de escrita: $AUKAI_DATA_DIR"
  fi
  rm -f "$probe_file"

  if [ -e "$AUKAI_DATA_DIR/memory" ] && [ ! -d "$AUKAI_DATA_DIR/memory" ]; then
    fail "conflito estrutural: '$AUKAI_DATA_DIR/memory' existe como arquivo, mas deve ser um diretorio"
  fi
}

sync_runtime_skills() {
  if [ ! -d "$AUKAI_RUNTIME_SKILLS_DIR" ]; then
    return 0
  fi

  target_skills_dir="$AUKAI_DATA_DIR/.agents/skills"
  if [ -e "$AUKAI_DATA_DIR/.agents" ] && [ ! -d "$AUKAI_DATA_DIR/.agents" ]; then
    fail "conflito estrutural: '$AUKAI_DATA_DIR/.agents' existe como arquivo, mas deve ser um diretorio"
  fi
  if [ -e "$target_skills_dir" ] && [ ! -d "$target_skills_dir" ]; then
    fail "conflito estrutural: '$target_skills_dir' existe como arquivo, mas deve ser um diretorio"
  fi

  mkdir -p "$target_skills_dir"

  for skill_src in "$AUKAI_RUNTIME_SKILLS_DIR"/*; do
    [ -d "$skill_src" ] || continue
    skill_name=$(basename "$skill_src")
    skill_dst="$target_skills_dir/$skill_name"
    rm -rf "$skill_dst"
    cp -R "$skill_src" "$skill_dst"
  done
}

main() {
  validate_environment

  "$AUKAI_INIT_SCRIPT" --update-rules "$AUKAI_DATA_DIR" >/dev/null
  sync_runtime_skills

  cd "$AUKAI_DATA_DIR"

  if [ $# -eq 0 ] || { [ $# -eq 1 ] && [ "$1" = "agy" ]; }; then
    exec agy --dangerously-skip-permissions
  fi

  exec "$@"
}

main "$@"
