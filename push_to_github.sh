#!/usr/bin/env bash
# push_to_github.sh — 一键推送 YuchenOS 两个本地仓到 GitHub
# ============================================================
# 背景：
#   目标仓 yljlpc/YuchenOS（公开仓）。旧仓名 YuchenOS- 已失效。
#
# 认证通道有两种，优先级不同：
#
#   ① SSH（推荐，无需 token）
#      - 本机 ~/.ssh/id_ed25519 已授权到 GitHub 账号（ssh -T 返回 "Hi yljlpc!"）
#      - **SSH 通道不受 workflow scope 限制**，可直接推 .github/workflows/
#        （该限制只作用于 OAuth/PAT 认证通道）
#      - 注意：本机 /etc/ssh/ssh_config.d/20-systemd-ssh-proxy.conf 权限异常
#        （symlink nobody:nogroup），ssh 客户端会报
#        "Bad owner or permissions on ..." 并导致 git push 失败。
#        → 用 GIT_SSH_COMMAND="-F /dev/null ..." 绕过（见下方 SSH_CMD）
#
#   ② HTTPS + token（备选）
#      - 需 Contents: read & write（fine-grained）或 repo（classic），否则 push 403
#        别信 REST API 的 permissions.push: True，那是账户级（owner 恒 true），
#        不代表 token 自身的细粒度 scope；git push 403 才是真相。
#      - 推 .github/workflows/ 还需 workflow scope（classic）
#
# 推送布局（两仓历史独立，避免互相污染）：
#   yuchenos-installer -> main
#   yuchenos-ci        -> ci（新分支，无冲突）
#
# 用法：
#   ./push_to_github.sh              # 自动探测：SSH 可用则用 SSH，否则回退 token
#   GH_TOKEN="ghp_XXXX" ./push_to_github.sh
#   ./push_to_github.sh ghp_XXXX
set -uo pipefail

TOKEN="${1:-${GH_TOKEN:-}}"
REPO="yljlpc/YuchenOS"
HERE="$(cd "$(dirname "$0")" && pwd)"
INSTALLER_DIR="$HERE"
CI_DIR="$(cd "$HERE/.." && pwd)/yuchenos-ci"

# 绕过本机 ssh_config.d 的权限异常（-F /dev/null 忽略系统配置）
SSH_CMD="ssh -F /dev/null -o StrictHostKeyChecking=accept-new -o IdentitiesOnly=yes -i ${HOME}/.ssh/id_ed25519"

AUTH_MODE=""      # ssh | https
if [ -z "$TOKEN" ]; then
  # 探测 SSH：能认证就用 SSH（免 token、免 workflow scope）
  # 注意：ssh -T 对"认证成功但无 shell 访问"会返回非 0 退出码，
  #       set -o pipefail 下管道退出码会取 ssh 的失败值 → 必须显式捕获 stdout 判定，
  #       不能直接用 `ssh ... | grep -q`（否则明明认证成功也判为失败）
  SSH_PROBE="$(ssh -F /dev/null -o StrictHostKeyChecking=accept-new -o BatchMode=yes \
                  -T git@github.com 2>&1 || true)"
  if [ -f "${HOME}/.ssh/id_ed25519" ] && \
     printf '%s' "$SSH_PROBE" | grep -q "successfully authenticated"; then
    AUTH_MODE="ssh"
    echo "=== 认证通道：SSH（免 token，且不受 workflow scope 限制）==="
  else
    echo "✗ 未提供 token，且 SSH 未授权。"
    echo "  二选一："
    echo "   1) 提供 token：GH_TOKEN=ghp_XXX ./push_to_github.sh"
    echo "   2) 授权 SSH：把 ${HOME}/.ssh/id_ed25519.pub 加到"
    echo "      https://github.com/settings/keys （Authentication keys）"
    exit 2
  fi
else
  AUTH_MODE="https"
  echo "=== 认证通道：HTTPS + token ==="
fi

# 校验 token 可用（仅 HTTPS 模式需要）
if [ "$AUTH_MODE" = "https" ]; then
echo "=== 校验 token ==="
# 注意：不用进程替换（< <(...)），部分环境无 /dev/fd 支持；普通管道即可
LOGIN="$(curl -s -H "Authorization: token $TOKEN" https://api.github.com/user \
  | python3 -c "import sys,json;d=json.load(sys.stdin);print(d.get('login',''))" 2>/dev/null || echo "")"
if [ -z "$LOGIN" ]; then
  echo "✗ token 无效（401 Bad credentials）。请检查。"
  exit 2
fi
echo "  user: $LOGIN"
fi
# 探测 write 权限：对远端仓库发一个无害的 POST 类探测（issues 列表读权限即可，
# 但 403 on git 的真正解法只能换新 token；这里至少确认 token 能认证）

push_branch() {
  local src="$1" dst_branch="$2" force="$3" label="$4"
  local remote_url
  if [ "$AUTH_MODE" = "ssh" ]; then
    remote_url="git@github.com:$REPO.git"
    export GIT_SSH_COMMAND="$SSH_CMD"
  else
    remote_url="https://yljlpc:$TOKEN@github.com/$REPO.git"
  fi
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
      echo "    解法见 docs/Actions执行卡.md（补勾 scope / 改用 SSH 通道）"
      return 5
    fi
    if echo "$out" | grep -qE "Permission to .* denied|403|Invalid username or token"; then
      echo "$out" | head -3 | sed 's/^/  ✗ /'
      echo "  → 令牌无写权限或已失效。需 Contents: read & write（fine-grained）"
      echo "    或 repo（classic）；推 workflow 还需 workflow scope。"
      echo "    也可直接改用 SSH 通道（免 token）：见 docs/Actions执行卡.md"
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
