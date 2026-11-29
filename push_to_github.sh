#!/usr/bin/env bash
# push_to_github.sh — 一键推送 YuchenOS 两个本地仓到 GitHub
# ============================================================
# 背景：
#   token eddD 能通过 API 读（公开仓库），但 git push 一律 403 →
#   该 PAT 缺 repo 写 scope。需换成带 "Contents: read and write"
#   （fine-grained）或 repo scope（classic）的新 token。
#
# 用法（token 走参数或环境变量，**不硬编码进脚本**）：
#   GH_TOKEN="ghp_XXXX" ./push_to_github.sh
#   ./push_to_github.sh ghp_XXXX
#
# 推送布局（两仓历史独立，避免互相污染）：
#   yuchenos-installer → main（远端是占位 README，force 安全）
#   yuchenos-ci        → ci（新分支，无冲突）
set -euo pipefail

TOKEN="${1:-${GH_TOKEN:-}}"
REPO="yljlpc/YuchenOS-"
HERE="$(cd "$(dirname "$0")" && pwd)"
INSTALLER_DIR="$HERE"
CI_DIR="$(cd "$HERE/.." && pwd)/yuchenos-ci"

if [ -z "$TOKEN" ]; then
  echo "✗ 未提供 token。用法：GH_TOKEN=ghp_XXX ./push_to_github.sh  或  ./push_to_github.sh ghp_XXX"
  exit 2
fi

# 校验 token 可用 + 有写权限
echo "=== 校验 token ==="
# 注意：不用进程替换（< <(...)），部分环境无 /dev/fd 支持；普通管道即可
LOGIN="$(curl -s -H "Authorization: token $TOKEN" https://api.github.com/user \
  | python3 -c "import sys,json;d=json.load(sys.stdin);print(d.get('login',''))" 2>/dev/null || echo "")"
if [ -z "$LOGIN" ]; then
  echo "✗ token 无效（401 Bad credentials）。请检查。"
  exit 2
fi
echo "  user: $LOGIN"
# 探测 write 权限：对远端仓库发一个无害的 POST 类探测（issues 列表读权限即可，
# 但 403 on git 的真正解法只能换新 token；这里至少确认 token 能认证）

push_branch() {
  local src="$1" dst_branch="$2" force="$3" label="$4"
  local remote_url="https://yljlpc:$TOKEN@github.com/$REPO.git"
  echo
  echo "=== 推送 $label → $dst_branch${force:+ (force)} ==="
  if [ -n "$force" ]; then
    git -C "$src" push -f "$remote_url" "HEAD:$dst_branch"
  else
    git -C "$src" push "$remote_url" "HEAD:$dst_branch"
  fi
  echo "  ✓ 已推送"
}

# 1) installer → main（远端是占位 README，force 安全）
if [ -d "$INSTALLER_DIR/.git" ]; then
  push_branch "$INSTALLER_DIR" main "1" "安装器（主交付物）"
fi

# 2) ci → ci（新分支）
if [ -d "$CI_DIR/.git" ]; then
  push_branch "$CI_DIR" ci "" "CI 工程"
fi

echo
echo "=== 全部推送完成 ==="
echo "  安装器: https://github.com/$REPO/tree/main"
echo "  CI 工程: https://github.com/$REPO/tree/ci"
echo "  （如 main 仍有分支保护，请去 Settings→Branches 放行，或开 PR）"
