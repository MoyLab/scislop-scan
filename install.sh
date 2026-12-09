#!/usr/bin/env bash
set -euo pipefail

SKILL_NAME="scislop-scan"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WITH_AGENT=0

for arg in "$@"; do
  case "$arg" in
    --with-agent) WITH_AGENT=1 ;;
    -h|--help)
      echo "用法: ./install.sh [--with-agent]"
      echo "将 $SKILL_NAME 全局软链到 ~/.agents/skills、~/.claude/skills 与 ~/.config/opencode/skills"
      echo "传入 --with-agent 时同时软链 agents/scislop-auditor.md 到 ~/.claude/agents/"
      exit 0
      ;;
  esac
done

link_target() {
  local src="$1"
  local dst="$2"
  local parent
  parent="$(dirname "$dst")"
  mkdir -p "$parent"
  if [ -L "$dst" ]; then
    local cur
    cur="$(readlink "$dst")"
    if [ "$cur" = "$src" ]; then
      echo "[OK] 已存在软链: $dst -> $src"
      return 0
    fi
    rm -f "$dst"
  elif [ -e "$dst" ]; then
    echo "[SKIP] 目标路径已存在非软链文件或目录: $dst (请手动检查后再安装)" >&2
    return 1
  fi
  ln -s "$src" "$dst"
  echo "[LINKED] $dst -> $src"
}

link_target "$SCRIPT_DIR" "$HOME/.agents/skills/$SKILL_NAME"
link_target "$SCRIPT_DIR" "$HOME/.claude/skills/$SKILL_NAME"
link_target "$SCRIPT_DIR" "$HOME/.config/opencode/skills/$SKILL_NAME"

if [ "$WITH_AGENT" -eq 1 ]; then
  link_target "$SCRIPT_DIR/agents/scislop-auditor.md" "$HOME/.claude/agents/scislop-auditor.md"
fi

echo ""
echo "安装完成！当前以下工具均可直接调用 ${SKILL_NAME}："
echo "  - ~/.agents/skills/$SKILL_NAME (Antigravity / Codex / Skills CLI)"
echo "  - ~/.claude/skills/$SKILL_NAME (Claude Code)"
echo "  - ~/.config/opencode/skills/$SKILL_NAME (OpenCode)"
