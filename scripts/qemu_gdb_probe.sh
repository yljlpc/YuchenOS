#!/usr/bin/env bash
# ============================================================
# YuchenOS QEMU+GDB 早停点抓栈探针（可选能力）
#
# 职责：QEMU 挂 gdbstub（-gdb tcp::<port> -S），gdb 连接后放行内核，
#       内核 panic（ud2→#UD）trap 时自动 dump 寄存器 + 栈 + pc 周边反汇编，
#       再用 core.qemugdb.classify_dump 归类。
#
# 设计：
#   - 纯可选：gdb / QEMU 缺任一 → 明确报 unavailable，**不伪造**（同 trace-probe 纪律）。
#   - 无 vmlinux 时栈是裸地址 → 归类为 NO_SYMBOLS（诚实标注，不假装解出符号）。
#   - 退出码：0=抓到现场（CAPTURED/NO_SYMBOLS）  3=无现场（NO_DATA/超时）  2=工具不可用
#
# 用法:
#   ./qemu_gdb_probe.sh <iso> [--vmlinux=<path>] [--port=1234] [--timeout=30] [--mem=2048]
#
# 依赖：qemu-system-x86_64、gdb（batch 模式）、python3 + core.qemugdb
# ============================================================
set -uo pipefail

ISO_PATH=""
VMLINUX=""
PORT=1234
TIMEOUT_SEC=30
MEM_MB=2048

while [[ $# -gt 0 ]]; do
  case "$1" in
    --vmlinux=*) VMLINUX="${1#*=}" ;;
    --port=*)    PORT="${1#*=}" ;;
    --timeout=*) TIMEOUT_SEC="${1#*=}" ;;
    --mem=*)     MEM_MB="${1#*=}" ;;
    -h|--help)   sed -n '2,22p' "$0"; exit 0 ;;
    *)           ISO_PATH="$1" ;;
  esac
  shift
done

if [[ -z "$ISO_PATH" || ! -f "$ISO_PATH" ]]; then
  echo "Usage: $0 <iso> [--vmlinux=<path>] [--port=N] [--timeout=N] [--mem=N]" >&2
  exit 2
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(dirname "$SCRIPT_DIR")"
QEMU_BIN="${QEMU_BIN:-qemu-system-x86_64}"

# ---------- 工具可用性（缺则明确 unavailable，不伪造）----------
if ! command -v "$QEMU_BIN" >/dev/null 2>&1; then
  echo "[QEMUGDB-PROBE] unavailable: $QEMU_BIN 未安装" >&2
  exit 2
fi
if ! command -v gdb >/dev/null 2>&1; then
  echo "[QEMUGDB-PROBE] unavailable: gdb 未安装（无 gdb 则无法自动抓栈）" >&2
  exit 2
fi

WORKDIR="$(mktemp -d -t yuchen_gdb_XXXXXX)"
DUMP_FILE="$WORKDIR/crash.dump"
GDB_CMDS="$WORKDIR/gdb.cmds"
SERIAL_LOG="$WORKDIR/serial.log"

cleanup() {
  [[ -n "${QPID:-}" ]] && kill "$QPID" 2>/dev/null || true
  pkill -f "gdb.*-p $PORT" 2>/dev/null || true
}
trap cleanup EXIT

echo "[QEMUGDB-PROBE] 启动 QEMU（gdbstub 端口 $PORT，-S 首指令停）"
if [[ -e /dev/kvm ]]; then
  ACCEL="kvm"; ACCEL_NOTE="KVM (硬件加速)"
else
  ACCEL="tcg,thread=multi"; ACCEL_NOTE="TCG (无 KVM)"
fi
echo "[QEMUGDB-PROBE] 加速器: $ACCEL_NOTE"
QEMU_ARGS=("$QEMU_BIN" -accel "$ACCEL" -cdrom "$ISO_PATH" \
  -m "$MEM_MB" -nographic -display none \
  -serial "file:$SERIAL_LOG" \
  -gdb "tcp::${PORT}" -S)
"${QEMU_ARGS[@]}" &
QPID=$!

# 等 QEMU 起来（gdbstub 端口监听）
for i in $(seq 1 20); do
  if ! kill -0 "$QPID" 2>/dev/null; then
    echo "[QEMUGDB-PROBE] QEMU 过早退出，无法挂 gdb" >&2
    exit 3
  fi
  sleep 0.5
done

# 生成 gdb batch 命令
GDB_CMD_ARGS=(--gdb-cmds "$PORT")
[[ -n "$VMLINUX" ]] && GDB_CMD_ARGS+=(--vmlinux "$VMLINUX")
PYTHONPATH="$REPO_ROOT" python3 -m core.qemugdb "${GDB_CMD_ARGS[@]}" \
  > "$GDB_CMDS" 2>/dev/null || {
    echo "[QEMUGDB-PROBE] 生成 gdb 命令失败（core.qemugdb 不可用）" >&2
    exit 2
  }

echo "[QEMUGDB-PROBE] gdb 连接并放行内核，等 panic trap（超时 ${TIMEOUT_SEC}s）"
# gdb batch：连接 → continue 放内核 → trap 时 dump → 退出。
# 超时后外部 kill QEMU，gdb 会因连接断开退出。
timeout "$((TIMEOUT_SEC + 10))" gdb -batch -x "$GDB_CMDS" > "$DUMP_FILE" 2>&1 || true

kill "$QPID" 2>/dev/null || true
wait "$QPID" 2>/dev/null || true

echo "[QEMUGDB-PROBE] 归类崩溃现场（core.qemugdb.classify_dump）"
CLASSIFY_OUT="$(PYTHONPATH="$REPO_ROOT" python3 -m core.qemugdb --classify "$DUMP_FILE" 2>/dev/null)"
echo "$CLASSIFY_OUT"

VERDICT="$(echo "$CLASSIFY_OUT" | grep -oE 'verdict=[A-Z_]+' | head -1 | cut -d= -f2)"
case "$VERDICT" in
  CAPTURED)
    echo "[QEMUGDB-PROBE] CAPTURED —— 抓到崩溃现场（含符号）"
    exit 0 ;;
  NO_SYMBOLS)
    echo "[QEMUGDB-PROBE] NO_SYMBOLS —— 抓到现场但栈是裸地址（需同构建 vmlinux 解符号）"
    exit 0 ;;
  *)
    echo "[QEMUGDB-PROBE] 无崩溃现场（$VERDICT 或超时）—— 可能未 panic 或 gdb 未连上"
    exit 3 ;;
esac
