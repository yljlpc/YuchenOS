#!/usr/bin/env bash
# ============================================================================
# auto-update.sh — 重启后自动更新 + 自动清理（systemd service / init.d）
#
# 流程：
#   1. auto_update.py 检测内核+软件更新
#   2. 有更新 → sync-kernel.sh / sync-software.sh 编译安装
#   3. 覆盖旧版本（保留 N 个回滚点）
#   4. 自动清理临时文件 + 过期内核 + 过期模块 + 缓存 + 旧日志
#   5. 报告
#
# 用法：
#   bash scripts/auto-update.sh                    # 执行自动更新+清理
#   bash scripts/auto-update.sh --check-only      # 只检测不执行
#   bash scripts/auto-update.sh --keep 3          # 保留 3 个旧版本回滚点
#   bash scripts/auto-update.sh --json            # JSON 报告
#
# 作为 systemd service 安装：
#   scripts/auto-update.sh --install-service     # 安装 systemd service
#   scripts/auto-update.sh --uninstall-service   # 卸载
#
# 退出码：0=成功  1=失败  2=无更新
# ============================================================================
set -uo pipefail

CHECK_ONLY=0
JSON_OUT=0
KEEP=3
INSTALL_SERVICE=0
UNINSTALL_SERVICE=0

while [[ $# -gt 0 ]]; do
    case "$1" in
        --check-only)       CHECK_ONLY=1 ;;
        --keep=*)           KEEP="${1#*=}" ;;
        --keep)             KEEP="$2"; shift ;;
        --json)             JSON_OUT=1 ;;
        --install-service)  INSTALL_SERVICE=1 ;;
        --uninstall-service) UNINSTALL_SERVICE=1 ;;
        -h|--help)          sed -n '2,35p' "$0"; exit 0 ;;
        *)                  ;;
    esac
    shift
done

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"

say()  { printf '%s\n' "$*"; }
ok()  { printf '  [OK]   %s\n' "$*"; }
warn() { printf '  [WARN] %s\n' "$*"; }
fail() { printf '  [XX]   %s\n' "$*" >&2; }

# ── systemd service 安装/卸载 ──────────────────────────────────────────────
if [[ $INSTALL_SERVICE -eq 1 ]]; then
    SERVICE_FILE="/etc/systemd/system/yuchenos-auto-update.service"
    say "安装 systemd service: $SERVICE_FILE"
    cat > "$SERVICE_FILE" <<EOF
[Unit]
Description=YuchenOS Auto Update + Cleanup
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=${PROJECT_ROOT}/scripts/auto-update.sh --keep ${KEEP}
# 重启后自动执行
RemainAfterExit=yes

[Install]
WantedBy=multi-user.target
EOF
    systemctl daemon-reload
    systemctl enable yuchenos-auto-update.service
    ok "systemd service 已安装并启用"
    exit 0
fi

if [[ $UNINSTALL_SERVICE -eq 1 ]]; then
    systemctl disable yuchenos-auto-update.service 2>/dev/null || true
    rm -f /etc/systemd/system/yuchenos-auto-update.service
    systemctl daemon-reload
    ok "systemd service 已卸载"
    exit 0
fi

# ── 1. 检测 + 更新 ─────────────────────────────────────────────────────────
say "=== 1/3 检测内核+软件更新 ==="
DETECT_OUTPUT=$(python3 "$PROJECT_ROOT/core/auto_update.py" \
    --baseline "7.4-rc5" --keep "$KEEP" --shell 2>&1) || {
    fail "检测失败: $DETECT_OUTPUT"
    exit 1
}

VERDICT=$(echo "$DETECT_OUTPUT" | grep '^VERDICT=' | cut -d= -f2)
CLEANUP_COUNT=$(echo "$DETECT_OUTPUT" | grep '^CLEANUP_ITEMS=' | cut -d= -f2)
CLEANED_MB=$(echo "$DETECT_OUTPUT" | grep '^CLEANED_MB=' | cut -d= -f2)
ERRORS=$(echo "$DETECT_OUTPUT" | grep '^ERRORS=' | cut -d= -f2)

say "  判定: $VERDICT  清理项: $CLEANUP_COUNT  释放: ${CLEANED_MB} MiB  错误: $ERRORS"

# 检查是否有内核更新
HAS_KERNEL_UPDATE=0
echo "$DETECT_OUTPUT" | grep '^ACTION=kernel:update:' && HAS_KERNEL_UPDATE=1

# 检查是否有软件更新
HAS_SW_UPDATE=0
echo "$DETECT_OUTPUT" | grep '^ACTION=software:update:' && HAS_SW_UPDATE=1

if [[ $CHECK_ONLY -eq 1 ]]; then
    say "  --check-only 模式，跳过执行"
    if [[ $JSON_OUT -eq 1 ]]; then
        python3 "$PROJECT_ROOT/core/auto_update.py" --json
    fi
    exit 0
fi

# ── 2. 执行更新 ───────────────────────────────────────────────────────────
if [[ $HAS_KERNEL_UPDATE -eq 1 ]]; then
    say "=== 2/3 内核更新 ==="
    if bash "$SCRIPT_DIR/sync-kernel.sh" 2>&1 | tail -10; then
        ok "内核更新完成"
    else
        fail "内核更新失败"
    fi
else
    ok "内核无需更新"
fi

if [[ $HAS_SW_UPDATE -eq 1 ]]; then
    say "=== 2/3 软件更新 ==="
    if bash "$SCRIPT_DIR/sync-software.sh" 2>&1 | tail -10; then
        ok "软件更新完成"
    else
        warn "软件更新有失败项"
    fi
else
    ok "软件无需更新"
fi

# ── 3. 自动清理 ───────────────────────────────────────────────────────────
say "=== 3/3 自动清理临时文件 + 过期版本 ==="
python3 "$PROJECT_ROOT/core/auto_update.py" --keep "$KEEP" --shell 2>&1 | while IFS= read -r line; do
    echo "  $line"
done

# 清理 apt 缓存
if command -v apt &>/dev/null; then
    apt-get clean 2>/dev/null || true
    ok "apt 缓存已清理"
fi

say ""
say "✅ 重启后自动更新+清理完成"
if [[ $JSON_OUT -eq 1 ]]; then
    python3 "$PROJECT_ROOT/core/auto_update.py" --json
fi
exit 0
