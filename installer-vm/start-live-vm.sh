#!/usr/bin/env bash
# ============================================================
# start-live-vm.sh — 引导 YuchenOS live VM + 挂 16G 空目标盘
# ============================================================
# 用途：在 live 环境里做复制安装。live 内满足三条件（root +
#       /yuchen rootfs 已挂载 + 空闲目标盘），是安装器唯一可落地的
#       "在 live 里装" 形态。
#
# 参数：
#   ISO      第 1 个位置参数（默认用回收站里现成的 YUCHENOS.ISO）
#   TARGET   目标虚拟盘（默认 ./target_disk.img）
#   ACCEL    第 2 个参数 auto|kvm|tcg（默认 auto：有 /dev/kvm 用 KVM）
#   MEM      第 3 个参数（默认 2048 MB）
#   末尾加 -vnc 则开 VNC 显示（可看桌面；无 VNC 客户端时 headless 跑）
#
# 示例：
#   ./start-live-vm.sh <ISO路径> target_disk.img auto 2048
#   ./start-live-vm.sh <ISO路径> target_disk.img kvm 2048 -vnc
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ISO="${1:-/home/YCSM/.local/share/Trash/files/full100/YUCHENOS.ISO}"
TARGET="${2:-$HERE/target_disk.img}"
ACCEL="${3:-auto}"
MEM="${4:-2048}"
VNC=""
[ "${5:-}" = "-vnc" ] && VNC="-vnc :1"

QEMU_SH="/home/YCSM/qemu-user/qemu.sh"
[ -x "$QEMU_SH" ] || QEMU_SH="qemu-system-x86_64"

[ -f "$ISO" ]   || { echo "✗ ISO 不存在：$ISO"; exit 2; }
[ -f "$TARGET" ] || dd if=/dev/zero of="$TARGET" bs=1 count=0 seek=16G

# 加速器选择
if [ "$ACCEL" = "auto" ]; then
  [ -e /dev/kvm ] && ACCEL=kvm || ACCEL=tcg
fi
if [ "$ACCEL" = "kvm" ] && [ ! -e /dev/kvm ]; then
  echo "⚠ /dev/kvm 不存在，回退 TCG（慢，live 桌面可能起不完）"
  ACCEL=tcg
fi
ACCEL_OPT="-accel $ACCEL"
[ "$ACCEL" = "tcg" ] && ACCEL_OPT="-accel tcg,thread=multi"

SERIAL="$HERE/boot-$ACCEL.serial.log"

echo "=== 启动 YuchenOS live VM ==="
echo "  ISO     : $ISO"
echo "  目标盘  : $TARGET  (VM 内为 /dev/sdb，安装器目标)"
echo "  加速器  : $ACCEL"
echo "  串口日志: $SERIAL"
echo
echo "live 起来后（root shell）执行： bash install_in_live.sh"
echo "  → 自动把 YuchenOS 装到 /dev/sdb；默认 dry-run，加 --execute 才落盘"
echo

# -cdrom ISO(引导介质, sda) + 空目标盘(独立磁盘, sdb)
exec "$QEMU_SH" $ACCEL_OPT -m "$MEM" -smp 2 -nographic \
  $VNC \
  -cdrom "$ISO" \
  -drive "file=$TARGET,format=raw,if=virtio" \
  -serial file:"$SERIAL" 2>&1 | grep -avE "^$"
