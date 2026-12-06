#!/usr/bin/env bash
# ============================================================================
# make-uefi-usb.sh — 将 YuchenOS ISO 写入 U 盘（UEFI 引导兼容）
#
# dd 方式对很多主板 UEFI 不识别（它找 FAT32 EFI 分区，不是 ISO9660）。
# 本脚本改为：
#   1. GPT 分区表
#   2. FAT32 EFI 分区（type EF00）含 /EFI/BOOT/BOOTX64.EFI + grub.cfg
#   3. ISO 内容放在第二分区（ext4）
#
# 用法: sudo bash make-uefi-usb.sh /dev/sdX
#   ⚠ 替换 /dev/sdX 为你的 U 盘设备名（lsblk 确认）
# ============================================================================

USB="${1:-}"
ISO="${ISO_PATH:-build/delivery/yuchenos-installer.iso}"

if [[ -z "$USB" ]]; then
    echo "用法: sudo bash $0 /dev/sdX"
    echo "  先用 lsblk 确认设备名和容量"
    exit 1
fi

if [[ ! -f "$ISO" ]]; then
    echo "ISO 不存在: $ISO"
    echo "先构建: bash scripts/build-delivery-iso.sh build/delivery"
    exit 1
fi

if [[ "$USB" != /dev/* ]]; then
    echo "设备名必须是 /dev/ 开头，如 /dev/sdb"
    exit 1
fi

echo "=== YuchenOS UEFI U 盘准备 ==="
echo "设备: $USB"
echo "ISO:  $ISO"
echo ""

# 确认是 U 盘
if [[ "$USB" == "/dev/sda" || "$USB" == "/dev/nvme0n1" ]]; then
    echo "⚠️  警告: $USB 可能是系统盘！"
    read -p "确认继续？(yes/no): " confirm
    confirm="${confirm,,}"
    [[ "$confirm" != "yes" && "$confirm" != "y" ]] && exit 1
fi

# 检查必需工具（sgdisk 可选，parted 兜底）
MISSING=""
for t in parted mkfs.vfat mkfs.ext4; do
    if ! command -v "$t" >/dev/null 2>&1; then
        MISSING="$MISSING $t"
    fi
done
if [[ -n "$MISSING" ]]; then
    echo "缺少工具:$MISSING"
    echo "安装: sudo apt-get install -y parted dosfstools e2fsprogs"
    exit 1
fi

HAS_SGDISK=false
command -v sgdisk >/dev/null 2>&1 && HAS_SGDISK=true
if [[ "$HAS_SGDISK" == "false" ]]; then
    echo "⚠ sgdisk 未安装，使用 parted 模式（功能等价）"
    echo "  如需 sgdisk: sudo apt-get install -y gdisk"
fi

# 分区辅助：优先 sgdisk，失败自动回退 parted
gpt_zap() {
    if $HAS_SGDISK; then
        sudo sgdisk --zap-all "$USB" 2>&1
    fi
    sudo parted -s "$USB" mklabel gpt 2>&1
}

gpt_efi_part() {
    if $HAS_SGDISK; then
        sudo sgdisk -n 1:0:+100M -t 1:EF00 -c 1:"EFI" "$USB" 2>&1
    fi
    sudo parted -s "$USB" mkpart EFI fat32 1MiB 101MiB 2>&1
}

gpt_data_part() {
    if $HAS_SGDISK; then
        sudo sgdisk -n 2:0:0 -t 2:8300 -c 2:"YUCHEN" "$USB" 2>&1
    fi
    sudo parted -s "$USB" mkpart YUCHEN ext4 101MiB 100% 2>&1
}

# 卸载所有挂载点（含桌面环境 udisks2 自动挂载的 /run/media 路径）
echo "卸载挂载点..."
for part in ${USB}1 ${USB}2 ${USB}3; do
    sudo umount "$part" 2>/dev/null || true
done
# udisks2 自动挂载路径（桌面环境会抢挂新分区）
for mp in /run/media/*/* /run/media/*; do
    [[ -d "$mp" ]] && sudo umount "$mp" 2>/dev/null || true
done

# 创建 GPT 分区表
echo "创建 GPT 分区表..."
gpt_zap
# 验证分区表是否写入
GPT_CHECK=$(sudo parted -s "$USB" print 2>&1)
if echo "$GPT_CHECK" | grep -qi "error\|unrecognised\|unrecognized"; then
    echo "  ✗ parted 报告错误:"
    echo "$GPT_CHECK" | head -5
    exit 1
fi
echo "  ✓ GPT 分区表已创建"

# EFI 分区（100MB FAT32, type EF00）
echo "创建 EFI 分区 (100MB FAT32)..."
gpt_efi_part
# 数据分区（剩余空间 ext4）
echo "创建数据分区 (ext4)..."
gpt_data_part
# 验证分区是否写入
PART_CHECK=$(sudo parted -s "$USB" print 2>&1)
echo "  分区表内容:"
echo "$PART_CHECK" | grep -E "Number|sda1|sda2|EFI|YUCHEN" || echo "  (无法解析分区表)"
# parted 设置 EFI boot flag（等价 sgdisk -t 1:EF00）
sudo parted -s "$USB" set 1 boot on 2>/dev/null || true

# 刷新内核分区表（parted 创建后内核可能没感知到新分区，必须在 mkfs 之前）
echo "刷新内核分区表..."
PART_NODE1="${USB}1"
PART_NODE2="${USB}2"
for i in 1 2 3; do
    sudo partprobe "$USB" 2>/dev/null
    sudo blockdev --rereadpt "$USB" 2>/dev/null
    sudo hdparm -z "$USB" 2>/dev/null || true
    sleep 1
    if [[ -b "$PART_NODE1" ]] && [[ -b "$PART_NODE2" ]]; then
        break
    fi
    echo "  重试 $i/3..."
done

# partprobe 失败时用 kpartx 兜底（通过 device-mapper 创建设备节点）
if [[ ! -b "$PART_NODE1" ]] || [[ ! -b "$PART_NODE2" ]]; then
    echo "  partprobe 未生效，尝试 kpartx..."
    if command -v kpartx >/dev/null 2>&1; then
        sudo kpartx -a "$USB" 2>/dev/null
        sleep 1
        # kpartx 创建的是 /dev/mapper/sdX1 /dev/mapper/sdX2
        PART_NODE1="/dev/mapper/$(basename ${USB})1"
        PART_NODE2="/dev/mapper/$(basename ${USB})2"
        if [[ -b "$PART_NODE1" ]] && [[ -b "$PART_NODE2" ]]; then
            echo "  ✓ kpartx 创建设备节点成功"
        else
            # 尝试 sysfs rescan
            echo "  kpartx 也未生效，尝试 sysfs rescan..."
            sudo bash -c "echo 1 > /sys/class/block/$(basename $USB)/device/rescan" 2>/dev/null || true
            sleep 2
            PART_NODE1="${USB}1"
            PART_NODE2="${USB}2"
        fi
    else
        sudo bash -c "echo 1 > /sys/class/block/$(basename $USB)/device/rescan" 2>/dev/null || true
        sleep 2
    fi
fi

# 最终确认
if [[ ! -b "$PART_NODE1" ]] || [[ ! -b "$PART_NODE2" ]]; then
    # mknod 兜底：内核已注册分区但 udev 未创建设备节点时手动创建
    echo "  尝试 mknod 手动创建设备节点..."
    if [[ -b "$USB" ]]; then
        MAJOR_HEX=$(stat -c %t "$USB" 2>/dev/null)
        MINOR_HEX=$(stat -c %T "$USB" 2>/dev/null)
        if [[ -n "$MAJOR_HEX" ]] && [[ -n "$MINOR_HEX" ]]; then
            MAJOR_DEC=$(printf "%d" "0x$MAJOR_HEX")
            MINOR_DEC=$(printf "%d" "0x$MINOR_HEX")
            sudo mknod "${USB}1" b "$MAJOR_DEC" $((MINOR_DEC + 1)) 2>/dev/null
            sudo mknod "${USB}2" b "$MAJOR_DEC" $((MINOR_DEC + 2)) 2>/dev/null
            sleep 1
            PART_NODE1="${USB}1"
            PART_NODE2="${USB}2"
            if [[ -b "$PART_NODE1" ]] && [[ -b "$PART_NODE2" ]]; then
                echo "  ✓ mknod 创建设备节点成功"
            fi
        fi
    fi
fi

if [[ ! -b "$PART_NODE1" ]] || [[ ! -b "$PART_NODE2" ]]; then
    echo "  ✗ 分区设备节点未出现: ${USB}1 ${USB}2"
    echo "  ⚠ 如果 $USB 是系统盘（有挂载分区），内核会拒绝重读分区表"
    echo "  请用 lsblk 确认 U 盘设备名（可能不是 /dev/sda）"
    echo "  手动执行以下命令后重试:"
    echo "    sudo partprobe $USB"
    echo "    sudo blockdev --rereadpt $USB"
    echo "    sudo kpartx -a $USB"
    echo "    lsblk $USB"
    exit 1
fi
echo "  ✓ 分区表已刷新，设备节点已就绪"
echo "  EFI 分区节点: $PART_NODE1"
echo "  数据分区节点: $PART_NODE2"

# parted 设置 EFI boot flag（等价 sgdisk -t 1:EF00）
sudo parted -s "$USB" set 1 boot on 2>/dev/null || true
sudo mkfs.vfat -F 32 -n "YUCHEN EFI" "$PART_NODE1"
echo "  ✓ EFI 分区已格式化"

sudo mkfs.ext4 -L "YUCHEN" "$PART_NODE2"
echo "  ✓ 数据分区已格式化"

# 挂载 EFI 分区
EFI_MNT="/tmp/yuchen_efi"
sudo mkdir -p "$EFI_MNT"
if ! sudo mount "$PART_NODE1" "$EFI_MNT" 2>/dev/null; then
    echo "  ✗ EFI 分区挂载失败"
    echo "  检查: lsblk $PART_NODE1 确认分区存在"
    echo "  手动: sudo mount $PART_NODE1 $EFI_MNT"
    exit 1
fi
echo "  ✓ EFI 分区已挂载"

# 写入 EFI 引导器
sudo mkdir -p "$EFI_MNT/EFI/BOOT" "$EFI_MNT/EFI/YUCHENOS"
GRUB_EFI="$(ls /usr/lib/grub/x86_64-efi/monolithic/grubx64.efi 2>/dev/null || true)"
if [[ -n "$GRUB_EFI" && -f "$GRUB_EFI" ]]; then
    sudo cp "$GRUB_EFI" "$EFI_MNT/EFI/BOOT/BOOTX64.EFI"
    sudo cp "$GRUB_EFI" "$EFI_MNT/EFI/YUCHENOS/grubx64.efi"
    echo "  ✓ EFI 引导器已写入 (grubx64.efi)"
    # 复制 GRUB 模块到 grubx64.efi 编译时查找路径（/EFI/openkylin/x86_64-efi/）
    # 否则 GRUB 启动后 insmod 找不到 .mod 文件，停在 grub> 提示符
    GRUB_MOD_SRC="/usr/lib/grub/x86_64-efi"
    if [[ -d "$GRUB_MOD_SRC" ]]; then
        sudo mkdir -p "$EFI_MNT/EFI/openkylin"
        sudo cp -r "$GRUB_MOD_SRC" "$EFI_MNT/EFI/openkylin/"
        echo "  ✓ GRUB 模块已复制到 /EFI/openkylin/x86_64-efi/"
    fi
else
    echo "  ⚠ grubx64.efi 未找到，从 ISO 提取..."
    sudo xorriso -osirrox on -indev "$ISO" -extract /boot/grub/efi.img /tmp/yuchen_iso_efi.img 2>/dev/null
    if [[ -f /tmp/yuchen_iso_efi.img ]]; then
        sudo dd if=/tmp/yuchen_iso_efi.img of="$PART_NODE1" bs=4M conv=fsync 2>/dev/null
        echo "  ✓ efi.img 已写入 EFI 分区"
    fi
fi

# 写入 GRUB 配置
# 注意：GRUB 的 ext2 驱动兼容 ext4（系统 GRUB 无 ext4.mod，用 ext2）
# 同时写三处：/grub/（GRUB 默认查找）、根目录、/EFI/BOOT/（部分固件）
GRUB_CFG='set default=0
set timeout=10
insmod gzio
insmod iso9660
insmod part_gpt
insmod ext2
insmod search

search --file --set=root /boot/bzImage

menuentry "YuchenOS 安装器 (Live)" {
    linux /boot/bzImage console=tty0 console=ttyS0,115200n8 earlyprintk=serial,ttyS0,vga panic=0 rdinit=/init root=live:/yuchen/rootfs.img debug
    initrd /boot/initramfs.cpio.zst
}

menuentry "YuchenOS 救援模式 (rescue shell)" {
    linux /boot/bzImage console=tty0 console=ttyS0,115200n8 rdinit=/bin/sh root=live:/yuchen/rootfs.img
    initrd /boot/initramfs.cpio.zst
}'
sudo mkdir -p "$EFI_MNT/grub" "$EFI_MNT/EFI/BOOT" "$EFI_MNT/EFI/openkylin"
echo "$GRUB_CFG" | sudo tee "$EFI_MNT/grub/grub.cfg" > /dev/null
echo "$GRUB_CFG" | sudo tee "$EFI_MNT/grub.cfg" > /dev/null
echo "$GRUB_CFG" | sudo tee "$EFI_MNT/EFI/BOOT/grub.cfg" > /dev/null
echo "$GRUB_CFG" | sudo tee "$EFI_MNT/EFI/openkylin/grub.cfg" > /dev/null
echo "  ✓ GRUB 配置已写入 (/grub/ + 根目录 + /EFI/BOOT/ + /EFI/openkylin/)"

sudo umount "$EFI_MNT"

# 挂载数据分区，复制 ISO 内容
DATA_MNT="/tmp/yuchen_data"
sudo mkdir -p "$DATA_MNT"
if ! sudo mount "$PART_NODE2" "$DATA_MNT" 2>/dev/null; then
    echo "  ✗ 数据分区挂载失败"
    echo "  检查: lsblk $PART_NODE2 确认分区存在"
    sudo umount "$EFI_MNT" 2>/dev/null || true
    exit 1
fi
echo "  ✓ 数据分区已挂载"

echo "复制 ISO 内容到数据分区..."
sudo xorriso -osirrox on -indev "$ISO" -extract / "$DATA_MNT/" 2>/dev/null
if [[ $? -ne 0 ]]; then
    echo "  xorriso 提取失败，用 isoinfo..."
    sudo mkdir -p "$DATA_MNT/boot/grub" "$DATA_MNT/yuchen"
    sudo isoinfo -i "$ISO" -x /boot/bzImage > "$DATA_MNT/boot/bzImage" 2>/dev/null
    sudo isoinfo -i "$ISO" -x /boot/initramfs.cpio.zst > "$DATA_MNT/boot/initramfs.cpio.zst" 2>/dev/null
    sudo isoinfo -i "$ISO" -x /yuchen/rootfs.img > "$DATA_MNT/yuchen/rootfs.img" 2>/dev/null
fi
echo "  ✓ ISO 内容已复制"

sudo umount "$DATA_MNT"

sync

echo ""
echo "================================================"
echo "  YuchenOS UEFI U 盘准备完成"
echo "================================================"
echo "  设备: $USB"
echo "  EFI 分区: ${USB}1 (FAT32, 含 BOOTX64.EFI + grub.cfg)"
echo "  数据分区: ${USB}2 (ext4, 含 bzImage + initramfs + rootfs.img)"
echo ""
echo "  重启后从 UEFI 菜单选 $USB 引导"
echo "================================================"
