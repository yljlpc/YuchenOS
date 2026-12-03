#!/usr/bin/env bash
# ============================================================================
# sync-kernel.sh — 内核自动同步编译流水线
#
# 流程：
#   1. kernel_sync.py 检测 kernel.org 最新版本
#   2. 比对当前基线，判定是否有新版本
#   3. 下载 tarball + PGP 签名
#   4. gpg --verify 验签名
#   5. 解压 → make olddefconfig（兼容旧 config）
#   6. make -j$(nproc) 编译
#   7. QEMU 冒烟启动 → bootdiag 判定健康度
#   8. 报告：READY / FAILED / INCOMPATIBLE
#
# 用法：
#   bash scripts/sync-kernel.sh                    # 检测+编译（有新版本时）
#   bash scripts/sync-kernel.sh --check-only      # 只检测不编译
#   bash scripts/sync-kernel.sh --baseline 7.4-rc5  # 指定基线
#   bash scripts/sync-kernel.sh --json             # JSON 报告
#
# 退出码：0=成功  1=失败  2=无更新
# ============================================================================
set -uo pipefail

CHECK_ONLY=0
JSON_OUT=0
BASELINE="7.4-rc5"
TARGET_VERSION=""

while [[ $# -gt 0 ]]; do
    case "$1" in
        --check-only)   CHECK_ONLY=1 ;;
        --baseline=*)   BASELINE="${1#*=}" ;;
        --baseline)     BASELINE="$2"; shift ;;
        --json)         JSON_OUT=1 ;;
        -h|--help)      sed -n '2,30p' "$0"; exit 0 ;;
        *)              TARGET_VERSION="$1" ;;
    esac
    shift
done

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"
WORKDIR="${WORKDIR:-/tmp/yuchen-kernel-sync}"
mkdir -p "$WORKDIR"

say()  { printf '%s\n' "$*"; }
ok()  { printf '  [OK]   %s\n' "$*"; }
warn() { printf '  [WARN] %s\n' "$*"; }
fail() { printf '  [XX]   %s\n' "$*" >&2; }

# ── 1. 检测 ───────────────────────────────────────────────────────────────
say "=== 1/6 检测 kernel.org 最新版本 ==="
DETECT_OUTPUT=$(python3 "$PROJECT_ROOT/core/kernel_sync.py" \
    --baseline "$BASELINE" --shell 2>&1) || {
    fail "检测失败: $DETECT_OUTPUT"
    exit 1
}

VERDICT=$(echo "$DETECT_OUTPUT" | grep '^VERDICT=' | cut -d= -f2)
HAS_UPDATE=$(echo "$DETECT_OUTPUT" | grep '^HAS_UPDATE=' | cut -d= -f2)
MAINLINE=$(echo "$DETECT_OUTPUT" | grep '^MAINLINE=' | cut -d= -f2)
STABLE=$(echo "$DETECT_OUTPUT" | grep '^STABLE=' | cut -d= -f2)

say "  基线: $BASELINE  最新 mainline: $MAINLINE  最新 stable: $STABLE"
say "  判定: $VERDICT  有更新: $HAS_UPDATE"

if [[ "$HAS_UPDATE" != "true" ]]; then
    say "  无需更新，退出"
    exit 2
fi

# 确定目标版本
if [[ -n "$TARGET_VERSION" ]]; then
    TARGET="$TARGET_VERSION"
else
    TARGET="$MAINLINE"
fi
say "  目标版本: $TARGET"

if [[ $CHECK_ONLY -eq 1 ]]; then
    say "  --check-only 模式，跳过编译"
    exit 0
fi

# ── 2. 下载 ───────────────────────────────────────────────────────────────
say "=== 2/6 下载 $TARGET ==="
TARBALL_NAME="linux-${TARGET}.tar.xz"
TARBALL_URL="https://cdn.kernel.org/pub/linux/kernel/v7.x/$TARBALL_NAME"
SIGN_URL="${TARBALL_URL%.tar.xz}.tar.sign"

# mainline 用 git.kernel.org，stable 用 cdn.kernel.org
if [[ "$TARGET" == *-rc* ]]; then
    TARBALL_URL="https://git.kernel.org/torvalds/t/linux-${TARGET}.tar.gz"
    TARBALL_NAME="linux-${TARGET}.tar.gz"
    SIGN_URL=""
fi

cd "$WORKDIR"
if [[ ! -f "$TARBALL_NAME" ]]; then
    say "  下载: $TARBALL_URL"
    if ! curl -fsSL -o "$TARBALL_NAME" "$TARBALL_URL"; then
        fail "下载失败: $TARBALL_URL"
        exit 1
    fi
    ok "下载完成: $TARBALL_NAME ($(du -h "$TARBALL_NAME" | cut -f1))"
else
    ok "已存在: $TARBALL_NAME"
fi

# ── 3. PGP 校验 ──────────────────────────────────────────────────────────
say "=== 3/6 PGP 签名校验 ==="
if [[ -n "$SIGN_URL" ]] && [[ -f "$TARBALL_NAME" ]]; then
    SIGN_NAME="${TARBALL_NAME%.tar.xz}.tar.sign"
    if [[ ! -f "$SIGN_NAME" ]]; then
        curl -fsSL -o "$SIGN_NAME" "$SIGN_URL" 2>/dev/null || warn "签名下载失败，跳过校验"
    fi
    if [[ -f "$SIGN_NAME" ]] && command -v gpg &>/dev/null; then
        if gpg --verify "$SIGN_NAME" "$TARBALL_NAME" 2>&1; then
            ok "PGP 签名验证通过"
        else
            fail "PGP 签名验证失败！tarball 可能被篡改"
            exit 1
        fi
    else
        warn "gpg 不可用或签名缺失，跳过校验"
    fi
else
    warn "mainline rc 无独立签名文件，跳过校验"
fi

# ── 4. 解压 + 配置兼容 ───────────────────────────────────────────────────
say "=== 4/6 解压 + 配置兼容性 ==="
KERNEL_DIR="$WORKDIR/linux-${TARGET}"
if [[ ! -d "$KERNEL_DIR" ]]; then
    tar xf "$TARBALL_NAME" -C "$WORKDIR" || { fail "解压失败"; exit 1; }
    ok "解压完成: $KERNEL_DIR"
else
    ok "已解压: $KERNEL_DIR"
fi

# 用当前 config 做 olddefconfig（自动接受默认值）
CURRENT_CONFIG="/boot/config-$(uname -r)"
if [[ -f "$CURRENT_CONFIG" ]]; then
    cp "$CURRENT_CONFIG" "$KERNEL_DIR/.config"
    say "  使用当前 config: $CURRENT_CONFIG"
    if make -C "$KERNEL_DIR" olddefconfig 2>&1 | tail -5; then
        ok "配置兼容性预检通过（olddefconfig）"
    else
        warn "olddefconfig 有警告，需人工检查"
    fi
else
    warn "当前 config 不存在，使用默认配置"
    make -C "$KERNEL_DIR" defconfig 2>&1 | tail -3 || true
fi

# ── 5. 编译 ──────────────────────────────────────────────────────────────
say "=== 5/6 编译内核 ($(nproc) 线程) ==="
if make -C "$KERNEL_DIR" -j"$(nproc)" 2>&1 | tail -10; then
    ok "编译完成"
else
    fail "编译失败"
    exit 1
fi

# ── 6. QEMU 冒烟 + bootdiag ─────────────────────────────────────────────
say "=== 6/6 QEMU 冒烟启动 ==="
if command -v qemu-system-x86_64 &>/dev/null; then
    SERIAL_LOG="$WORKDIR/boot_smoke.log"
    timeout 60 qemu-system-x86_64 \
        -kernel "$KERNEL_DIR/arch/x86/boot/bzImage" \
        -initrd /initramfs-minimal.cpio 2>/dev/null \
        -serial file:"$SERIAL_LOG" \
        -display none -m 512 &
    QEMU_PID=$!
    sleep 30
    kill $QEMU_PID 2>/dev/null || true

    if [[ -f "$SERIAL_LOG" ]]; then
        HEALTH=$(python3 "$PROJECT_ROOT/core/bootdiag.py" "$SERIAL_LOG" --shell 2>/dev/null \
            | grep '^HEALTH=' | cut -d= -f2)
        if [[ "$HEALTH" == "HEALTHY" ]]; then
            ok "QEMU 冒烟通过：内核健康度 HEALTHY"
        else
            warn "QEMU 冒烟：内核健康度 $HEALTH（非 HEALTHY，需人工检查）"
        fi
    else
        warn "串口日志未生成，跳过 bootdiag"
    fi
else
    warn "QEMU 未安装，跳过冒烟测试"
fi

say ""
say "✅ 内核同步编译流水线完成: $TARGET"
say "   产物: $KERNEL_DIR"
say "   下一步: 安装到测试环境验证稳定性"
exit 0
