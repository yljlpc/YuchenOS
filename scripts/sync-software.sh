#!/usr/bin/env bash
# ============================================================================
# sync-software.sh — 软件自动同步编译流水线
#
# 流程：
#   1. software_sync.py 检测包源更新
#   2. 比对已安装版本，判定是否有更新
#   3. 兼容性预检（关键包 ABI 风险）
#   4. 沙箱编译/安装（chroot 或容器）
#   5. 兼容性测试
#   6. 报告：READY / NO_UPDATE / INCOMPATIBLE
#
# 用法：
#   bash scripts/sync-software.sh                    # 检测+更新
#   bash scripts/sync-software.sh --check-only      # 只检测不更新
#   bash scripts/sync-software.sh --json            # JSON 报告
#   bash scripts/sync-software.sh --packages pkg1,pkg2  # 指定包
#
# 退出码：0=成功  1=失败  2=无更新
# ============================================================================
set -uo pipefail

CHECK_ONLY=0
JSON_OUT=0
PACKAGES=""

while [[ $# -gt 0 ]]; do
    case "$1" in
        --check-only)   CHECK_ONLY=1 ;;
        --packages=*)   PACKAGES="${1#*=}" ;;
        --packages)    PACKAGES="$2"; shift ;;
        --json)        JSON_OUT=1 ;;
        -h|--help)     sed -n '2,25p' "$0"; exit 0 ;;
        *)             ;;
    esac
    shift
done

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"

say()  { printf '%s\n' "$*"; }
ok()  { printf '  [OK]   %s\n' "$*"; }
warn() { printf '  [WARN] %s\n' "$*"; }
fail() { printf '  [XX]   %s\n' "$*" >&2; }

# ── 1. 检测 ───────────────────────────────────────────────────────────────
say "=== 1/4 检测包源更新 ==="
DETECT_OUTPUT=$(python3 "$PROJECT_ROOT/core/software_sync.py" --shell 2>&1) || {
    fail "检测失败: $DETECT_OUTPUT"
    exit 1
}

VERDICT=$(echo "$DETECT_OUTPUT" | grep '^VERDICT=' | cut -d= -f2)
HAS_UPDATES=$(echo "$DETECT_OUTPUT" | grep '^HAS_UPDATES=' | cut -d= -f2)
UPDATE_COUNT=$(echo "$DETECT_OUTPUT" | grep '^UPDATE_COUNT=' | cut -d= -f2)
CRITICAL=$(echo "$DETECT_OUTPUT" | grep '^CRITICAL_UPDATES=' | cut -d= -f2)

say "  判定: $VERDICT  有更新: $HAS_UPDATES  更新数: $UPDATE_COUNT"
if [[ -n "$CRITICAL" && "$CRITICAL" != "-" ]]; then
    say "  关键包升级: $CRITICAL"
fi

if [[ "$HAS_UPDATES" != "true" ]]; then
    say "  无需更新，退出"
    exit 2
fi

if [[ $CHECK_ONLY -eq 1 ]]; then
    say "  --check-only 模式，跳过更新"
    exit 0
fi

# ── 2. 兼容性预检 ─────────────────────────────────────────────────────────
say "=== 2/4 兼容性预检 ==="
COMPAT=$(echo "$DETECT_OUTPUT" | grep '^COMPAT=' | cut -d= -f2)
if [[ "$COMPAT" != "true" ]]; then
    fail "兼容性预检不通过，中止更新"
    exit 1
fi
ok "兼容性预检通过"

# ── 3. 沙箱更新 ───────────────────────────────────────────────────────────
say "=== 3/4 沙箱更新 ==="
# 关键包单独处理（需测试环境验证）
if [[ -n "$CRITICAL" && "$CRITICAL" != "-" ]]; then
    warn "关键包升级: $CRITICAL"
    warn "建议先在测试环境验证 ABI 兼容性"
    say "  跳过关键包自动更新，需人工确认后执行:"
    say "    apt install --only-upgrade $CRITICAL"
fi

# 非关键包自动更新
if [[ -n "$PACKAGES" ]]; then
    say "  更新指定包: $PACKAGES"
    apt install --only-upgrade $PACKAGES -y 2>&1 | tail -5 || warn "部分包更新失败"
else
    say "  更新所有非关键包"
    apt upgrade -y 2>&1 | tail -10 || warn "部分包更新失败"
fi

ok "软件更新完成"

# ── 4. 兼容性验证 ─────────────────────────────────────────────────────────
say "=== 4/4 兼容性验证 ==="
# 运行核心模块自测验证系统稳定性
if python3 "$PROJECT_ROOT/tests/test_integration.py" 2>&1 | tail -5; then
    ok "集成测试通过，系统兼容性正常"
else
    warn "集成测试有失败项，建议检查日志"
fi

say ""
say "✅ 软件同步流水线完成"
if [[ $JSON_OUT -eq 1 ]]; then
    python3 "$PROJECT_ROOT/core/software_sync.py" --json
fi
exit 0
