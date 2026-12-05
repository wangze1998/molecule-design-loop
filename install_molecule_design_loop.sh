#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALL_RESEARCH_LIT=0
READ_ONLY=0
TARGET="codex"

usage() {
  cat <<'USAGE'
Usage: install_molecule_design_loop.sh [--target codex|claude|agents|all] [--install-research-lit] [--read-only]

  --target TARGET         host skills directory: codex (default), claude, agents, or all
  --install-research-lit  also install the optional research-lit skill
  --read-only             remove write permission from the installed skill files,
                          so a design run cannot edit the rules it is judged by
                          (see references/run-integrity-protocol.md)
USAGE
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --target)
      [[ $# -ge 2 ]] || { printf 'Missing value for --target\n\n' >&2; usage >&2; exit 2; }
      TARGET="$2"
      shift 2
      ;;
    --target=*)
      TARGET="${1#--target=}"
      shift
      ;;
    --install-research-lit) INSTALL_RESEARCH_LIT=1; shift ;;
    --read-only) READ_ONLY=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) printf 'Unknown option: %s\n\n' "$1" >&2; usage >&2; exit 2; ;;
  esac
done

case "$TARGET" in
  codex) TARGETS=("codex") ;;
  claude) TARGETS=("claude") ;;
  agents) TARGETS=("agents") ;;
  all) TARGETS=("codex" "claude" "agents") ;;
  *) printf 'Unknown target: %s\n\n' "$TARGET" >&2; usage >&2; exit 2 ;;
esac

target_skills_dir() {
  case "$1" in
    codex) printf '%s/skills' "${CODEX_HOME:-$HOME/.codex}" ;;
    claude) printf '%s/skills' "${CLAUDE_HOME:-$HOME/.claude}" ;;
    agents) printf '%s/skills' "${AGENTS_HOME:-$HOME/.agents}" ;;
  esac
}

backup_if_exists() {
  local target="$1"
  if [[ -e "$target" && ! -L "$target" ]]; then
    local backup="${target}.backup.$(date +%Y%m%d-%H%M%S)"
    mv "$target" "$backup"
    printf 'Backed up %s -> %s\n' "$target" "$backup"
  elif [[ -L "$target" ]]; then
    rm "$target"
  fi
}

copy_skill() {
  local src="$1"
  local dest="$2"
  backup_if_exists "$dest"
  mkdir -p "$dest"
  rsync -a --delete --exclude '__pycache__/' "$src/" "$dest/"
  if [[ "$READ_ONLY" -eq 1 ]]; then
    chmod -R a-w "$dest"
    printf 'Installed %s (read-only)\n' "$dest"
  else
    printf 'Installed %s\n' "$dest"
  fi
}

for host in "${TARGETS[@]}"; do
  skills_dir="$(target_skills_dir "$host")"
  mkdir -p "$skills_dir"
  copy_skill "$SCRIPT_DIR/molecule-design-loop" "$skills_dir/molecule-design-loop"
  if [[ "$INSTALL_RESEARCH_LIT" -eq 1 ]]; then
    copy_skill "$SCRIPT_DIR/optional-skills/research-lit" "$skills_dir/research-lit"
  fi
  printf 'Main skill (%s): %s/molecule-design-loop\n' "$host" "$skills_dir"
  if [[ "$INSTALL_RESEARCH_LIT" -eq 1 ]]; then
    printf 'Optional skill (%s): %s/research-lit\n' "$host" "$skills_dir"
  fi
done

if [[ "$READ_ONLY" -eq 1 ]]; then
  cat <<'EOF'

The installed skill is read-only. Re-running this script replaces it and keeps the old
copy as a backup. To edit the installed copy in place: chmod -R u+w <installed folder>
EOF
fi

cat <<'EOF'

Done. Restart your agent host or open a new session to pick up the installed skill.
EOF
