#!/usr/bin/env bash
# ============================================================
# install_in_live.sh — 在 YuchenOS live 环境内把系统装到目标裸盘
# ============================================================
# 在 live VM / live 系统里以 root 运行。live 内满足三条件：
#   root 可用 + rootfs 已挂载(/sysroot 或 /yuchen) + 目标裸盘空闲
#
# 默认 dry-run（只打印分步命令，不落盘）；加 --execute 才真写。
#
# 用法（live 内 root shell）：
#   bash install_in_live.sh                 # dry-run 预览
#   bash install_in_live.sh --execute        # 真写（需目标盘空闲）
# 选项：
#   --target <盘>     目标整盘（默认自动探测那块无挂载的裸盘）
#   --rootfs <路径>   rootfs 源（默认 /sysroot 或 /yuchen）
#   --boot uefi|bios  引导模式（默认 uefi）
#   --fs ext4|btrfs   根文件系统（默认 ext4）
#   --swap auto|0|NG  交换空间（默认 auto）
set -uo pipefail

EXEC=0; TARGET=""; ROOTFS=""; BOOT="uefi"; FS="ext4"; SWAP="auto"
while [ $# -gt 0 ]; do
  case "$1" in
    --execute) EXEC=1; shift ;;
    --target) TARGET="$2"; shift 2 ;;
    --rootfs) ROOTFS="$2"; shift 2 ;;
    --boot)   BOOT="$2"; shift 2 ;;
    --fs)     FS="$2"; shift 2 ;;
    --swap)   SWAP="$2"; shift 2 ;;
    *) shift ;;
  esac
done

# ---- 探测 rootfs 源（live 环境才是 /sysroot；宿主机的 /sysroot 是 ostree 路径，不算）----
if [ -z "$ROOTFS" ]; then
  for c in /sysroot /yuchen; do
    # 必须真的是挂载点才采信
    grep -qE "^/dev/.+$ $c " /proc/mounts 2>/dev/null || grep -qE "^tmpfs +$c " /proc/mounts 2>/dev/null || continue
    [ -n "$(ls -A "$c" 2>/dev/null)" ] && { ROOTFS="$c"; break; }
  done
fi

# 分区设备名拼接：nvme 是 pN，sd 是 N
part_name() { # $1=整盘设备名  $2=序号
  case "$1" in
    /dev/nvme*) echo "$1p$2" ;;
    *)          echo "$1$2" ;;
  esac
}

# ---- 目标盘是否"脏"（任一挂载点含关键目录或任意活动挂载）----
disk_has_mount() { # $1=整盘设备名
  local base="${1#/dev/}"
  local pat="^(/dev/)?${base}([/0-9]*|p[0-9]*)?"
  awk -v p="$pat" '
    { gsub(/^\/dev\//,"",$1); dev=$1
      if (dev ~ ("^" p "([0-9]+)?[[:space:]]*$")) { print $2; found=1 } }
    END { exit !found }' /proc/mounts 2>/dev/null
}

# ---- 探测目标裸盘（无挂载、非 removable、非系统盘）----
# 注意：disk_has_mount 会把挂载点打到 stdout，探测时须丢弃（>/dev/null），
# 否则 $(pick_target) 会把诊断输出混进 TARGET。
pick_target() {
  for blk in /sys/block/*; do
    [ -d "$blk" ] || continue
    n="$(basename "$blk")"
    case "$n" in loop*|ram*|sr*|fd*|dm*) continue ;; esac
    [ -r "$blk/removable" ] && [ "$(cat "$blk/removable" 2>/dev/null)" = "1" ] && continue
    disk_has_mount "/dev/$n" >/dev/null 2>&1 && continue
    echo "/dev/$n"; return
  done
}
[ -z "$TARGET" ] && TARGET="$(pick_target || true)"

echo "=== install_in_live.sh ==="
echo "  模式      : $([ "$EXEC" = 1 ] && echo 'EXECUTE（真写！）' || echo 'DRY-RUN（预览）')"
echo "  rootfs 源 : ${ROOTFS:-<未找到>}"
echo "  目标盘    : ${TARGET:-<未探测到，用 --target 指定>}"
echo "  引导/文件系统/swap: $BOOT / $FS / $SWAP"
echo

# ---- 护栏 ----
err=""
[ -z "$ROOTFS" ] && err="${err}rootfs 源未找到（live 未挂载 /sysroot） "
[ -z "$TARGET" ] && err="${err}未探测到目标裸盘 "
# 目标盘若仍有挂载 → 拒绝（防误 wipe 系统/数据盘）
if [ -n "$TARGET" ]; then
  mp="$(disk_has_mount "$TARGET" || true)"
  [ -n "$mp" ] && err="${err}$TARGET 仍有挂载点（$mp） "
  # 目标盘若挂了 / 或 /boot 或 /sysroot → 系统盘，绝不写
  if disk_has_mount "$TARGET" | grep -qE "^(/|/boot|/sysroot|/home)$"; then
    err="${err}$TARGET 是系统盘 "
  fi
fi
if [ -n "$err" ]; then
  echo "⚠ $err"
  if [ "$EXEC" = 1 ]; then
    echo "✗ 预检失败，拒绝真写。"
    exit 2
  fi
  echo "（dry-run：仍打印将执行的命令序列，但请注意上述问题）"
fi

# ---- 生成命令序列（wipe 布局：EFI + root + swap）----
D="$TARGET"; R="$ROOTFS"
SWAP_G=$( [ "$SWAP" = "auto" ] && echo 4 || echo "${SWAP%G}" )
P1="$(part_name "$D" 1)"
P2="$(part_name "$D" 2)"
P3="$(part_name "$D" 3)"
cmds=(
  "parted -s $D mklabel gpt"
  "parted -s $D mkpart 'EFI System' efi 1 512M"
  "parted -s $D mkpart root 513M -${SWAP_G}G"
  "parted -s $D mkpart swap -${SWAP_G}G 100%"
  "mkfs.vfat -F 32 $P1"
  "mkfs.${FS} $P2"
  "mkswap $P3"
  "mkdir -p /mnt/yuchen-install/root /mnt/yuchen-install/efi"
  "mount $P2 /mnt/yuchen-install/root"
  "mount $P1 /mnt/yuchen-install/efi"
  "rsync -aHAX --exclude=proc/ --exclude=sys/ --exclude=dev/ --exclude=run/ \
     --exclude=media/ --exclude=mnt/ --exclude=yuchen/ --exclude=opt/ventoy/ ${R}/ /mnt/yuchen-install/root/"
)
if [ "$BOOT" = "uefi" ]; then
  cmds+=( "grub-install --bootloader-id=yuchenos --efi-directory=/mnt/yuchen-install/efi --target=x86_64-efi"
          "grub-mkconfig -o /mnt/yuchen-install/efi/EFI/yuchenos/grub.cfg" )
else
  cmds+=( "grub-install --target=i386-pc $P2 --boot-directory=${P2}/boot"
          "grub-mkconfig -o /mnt/yuchen-install/root/boot/grub/grub.cfg" )
fi
cmds+=( "ln -sf /lib/systemd/systemd /mnt/yuchen-install/root/sbin/init"
        "chroot /mnt/yuchen-install/root useradd -m -s /bin/bash yuchen"
        "chroot /mnt/yuchen-install/root systemctl set-default graphical.target"
        "swapon $P3" )

if [ "$EXEC" = 0 ]; then
  echo "=== DRY-RUN 将执行（未落盘）==="
  i=1; for c in "${cmds[@]}"; do printf "  %2d) %s\n" "$i" "$c"; i=$((i+1)); done
  echo
  echo "共 ${#cmds[@]} 条。真写：$0 --execute  （live 内，目标 $TARGET）"
  exit 0
fi

# ---- 真写 ----
echo "=== 高危：将 WIPE $TARGET 并写入 YuchenOS ==="
read -r -p "输入目标盘名 $(basename "$TARGET") 确认：> " ck
[ "$ck" = "$(basename "$TARGET")" ] || { echo "  盘名不符，取消。"; exit 3; }
read -r -p '输入 CONFIRM WIPE 最终确认：> ' cw
[ "$cw" = "CONFIRM WIPE" ] || { echo "  未确认，取消。"; exit 3; }
for c in "${cmds[@]}"; do
  echo "  \$ $c"; eval "$c"
  rc=$?
  if [ $rc -ne 0 ]; then echo "    ✗ 失败 rc=$rc，停止（勿强行继续）"; exit 4; fi
done
echo "✓ 全部完成。卸载 /mnt/yuchen-install，重启从 $TARGET 引导 YuchenOS。"
