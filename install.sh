#!/usr/bin/env bash
set -euo pipefail

SKILL_NAME="scislop-scan"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
WITH_AGENT=0
SKIPPED=0

for arg in "$@"; do
  case "$arg" in
    --with-agent) WITH_AGENT=1 ;;
    -h|--help)
      echo "用法: ./install.sh [--with-agent]"
      echo "将 $SKILL_NAME 全局软链到 ~/.agents/skills、~/.claude/skills 与 ~/.config/opencode/skills"
      echo "传入 --with-agent 时同时软链 agents/*.md 全部子代理到 ~/.claude/agents/"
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
    if [ "$dst" -ef "$src" ]; then
      echo "[OK] 当前目录已在目标位置（无需自软链）: $dst"
      return 0
    fi
    echo "[SKIP] 目标路径已存在非软链文件或目录: $dst (请手动检查后再安装)" >&2
    SKIPPED=1
    return 0
  fi
  ln -s "$src" "$dst"
  echo "[LINKED] $dst -> $src"
}

link_target "$SCRIPT_DIR" "$HOME/.agents/skills/$SKILL_NAME"
link_target "$SCRIPT_DIR" "$HOME/.claude/skills/$SKILL_NAME"
link_target "$SCRIPT_DIR" "$HOME/.config/opencode/skills/$SKILL_NAME"

if [ "$WITH_AGENT" -eq 1 ]; then
  for agent_file in "$SCRIPT_DIR"/agents/*.md; do
    [ -e "$agent_file" ] || continue
    link_target "$agent_file" "$HOME/.claude/agents/$(basename "$agent_file")"
  done
fi

echo ""
echo "安装完成！当前以下工具均可直接调用 ${SKILL_NAME}："
echo "  - ~/.agents/skills/$SKILL_NAME (Antigravity / Codex / Skills CLI)"
echo "  - ~/.claude/skills/$SKILL_NAME (Claude Code)"
echo "  - ~/.config/opencode/skills/$SKILL_NAME (OpenCode)"
if [ "$SKIPPED" -eq 1 ]; then
  echo ""
  echo "[WARN] 部分目标因存在已有非软链目录被跳过，请按上方提示检查后再执行。" >&2
fi
