#!/usr/bin/env bash
# push_to_github.sh — 一键推送 YuchenOS 两个本地仓到 GitHub
# ============================================================
# 背景：
#   目标仓 yljlpc/YuchenOS（公开仓）。旧仓名 YuchenOS- 已失效。
#
# token 要求（实测踩坑）：
#   - Contents: read & write（fine-grained）或 repo（classic）—— 否则 push 403
#     ⚠️ 别信 REST API 的 permissions.push: True，那是账户级（owner 恒 true），
#        不代表 token 自身的细粒度 scope；git push 403 才是真相。
#   - 若要推 .github/workflows/ 下的文件，还需 workflow scope（classic）
#     或 Workflows: Read and write（fine-grained），否则 GitHub 拒推该路径。
#     当前 ci 仓的 workflow 因此暂存于 ci/workflows/，见该目录 README.md。
#
# 推送布局（两仓历史独立，避免互相污染）：
#   yuchenos-installer → main（远端为空仓，force 安全）
#   yuchenos-ci        → ci（新分支，无冲突）
#
# 用法（token 走参数或环境变量，**不硬编码进脚本**）：
#   GH_TOKEN="ghp_XXXX" ./push_to_github.sh
#   ./push_to_github.sh ghp_XXXX
set -euo pipefail

TOKEN="${1:-${GH_TOKEN:-}}"
REPO="yljlpc/YuchenOS"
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
  local out rc attempt
  echo
  echo "=== 推送 $label → $dst_branch${force:+ (force)} ==="
  # 代理（127.0.0.1:*) 对 github.com 偶发 502 / GnuTLS -110，需退避重试
  for attempt in $(seq 1 6); do
    if [ -n "$force" ]; then
      out="$(git -C "$src" push -f "$remote_url" "HEAD:$dst_branch" 2>&1)"; rc=$?
    else
      out="$(git -C "$src" push "$remote_url" "HEAD:$dst_branch" 2>&1)"; rc=$?
    fi
    [ $rc -eq 0 ] && break
    # 鉴权/权限类错误不重试，直接给可执行的修复指引
    if echo "$out" | grep -qE "workflow.*scope"; then
      echo "$out" | grep -oE "refusing to allow.*" | head -1 | sed 's/^/  ✗ /'
      echo "  → 令牌缺 workflow scope，写入 .github/workflows/ 被 GitHub 拒绝。"
      echo "    解法见 docs/Actions启用指南.md（网页新建 workflow，或换带 workflow scope 的令牌）"
      return 5
    fi
    if echo "$out" | grep -qE "Permission to .* denied|403"; then
      echo "$out" | head -3 | sed 's/^/  ✗ /'
      echo "  → 令牌无写权限。需 Contents: read & write（fine-grained）或 repo（classic）。"
      return 6
    fi
    echo "  [尝试 $attempt] 网络/代理错误，重试中..."
    echo "$out" | tail -1 | sed 's/^/    /'
    sleep $((attempt * 3))
  done
  if [ $rc -ne 0 ]; then
    echo "$out" | tail -5 | sed 's/^/  ✗ /'
    echo "  → 推送失败（rc=$rc）"
    return $rc
  fi
  echo "$out" | grep -E "HEAD ->|-> $dst_branch" | sed 's/^/  /' || true
  echo "  ✓ 已推送"
}

# 1) installer → main（远端为空仓，force 安全）
FAILED=0
if [ -d "$INSTALLER_DIR/.git" ]; then
  push_branch "$INSTALLER_DIR" main "1" "安装器（主交付物）" || FAILED=1
fi

# 2) ci → ci（新分支）
if [ -d "$CI_DIR/.git" ]; then
  push_branch "$CI_DIR" ci "" "CI 工程" || FAILED=1
fi

echo
if [ "$FAILED" -ne 0 ]; then
  echo "=== 推送部分失败 ==="
  echo "  已成功的分支不受影响；失败原因见上方提示。"
  exit 1
fi
echo "=== 全部推送完成 ==="
echo "  安装器: https://github.com/$REPO/tree/main"
echo "  CI 工程: https://github.com/$REPO/tree/ci"
echo "  （如 main 仍有分支保护，请去 Settings→Branches 放行，或开 PR）"
