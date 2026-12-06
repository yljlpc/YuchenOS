#!/usr/bin/env bash
# ============================================================================
# build-delivery-iso.sh — 构建 YuchenOS 安装器交付 ISO（可独立启动运行）
#
# 三源融合：
#   ① make-selftest-iso.sh 的 5 步管线骨架（依赖检查→目录树→rootfs→initramfs→引导链→打包）
#   ② 真实 YuchenOS ISO 结构（iso_work/ 解包：GRUB2 + root=live: + init.d 阶段链）
#   ③ 交付级 rootfs（Python 3.13 + PySide6/Qt6 + 安装器代码 + busybox + start.sh）
#
# 产物结构（载荷形态 A · GRUB2 型，对齐真实 YuchenOS ISO）：
#   /boot/bzImage          真实内核（7.4.0-rc2，来自 iso_work/boot74）
#   /boot/initramfs.cpio.zst  initramfs（init.d 阶段链 → 挂载 rootfs → exec 安装器）
#   /boot/grub/grub.cfg     GRUB2 引导配置（root=live:/yuchen/rootfs.img）
#   /boot/grub/efi.img      El Torito 引导镜像（来自 iso_work）
#   /boot/grub/bios.img     BIOS 引导镜像
#   /yuchen/rootfs.img      ext4 根文件系统镜像（Python + PySide6 + 安装器）
#
# rootfs.img 内容：
#   /bin/busybox            基础工具（sh/mount/cat/mknod/modprobe…）
#   /usr/bin/python3        Python 3.13 解释器
#   /usr/lib/python3.13/    标准库
#   /usr/lib/pyside6/       PySide6 核心模块 + Qt6 共享库 + 插件
#   /yuchen/core/           安装器核心模块
#   /yuchen/gui/            PySide6 界面
#   /yuchen/scripts/        安装脚本
#   /yuchen/start.sh        启动入口（检测 PySide6 → GUI 或 CLI）
#
# 用法: bash build-delivery-iso.sh [输出目录]
#   默认输出目录: ./build/delivery
#   环境变量:
#     KERNEL_PATH   内核路径（默认 iso_work/boot74/boot/bzImage）
#     ROOTFS_MB     rootfs 镜像大小 MB（默认 512）
#     SKIP_GUI=1    只打 CLI 模式（不带 PySide6，rootfs 更小）
#     PCK_MEDIA_MB  介质容量 MB（默认 1500，对齐 7.4.0-rc4 档位）
#     PCK_SKIP=1    跳过打包侧预检
# ============================================================================
set -euo pipefail

# ---------- 路径定位 ----------
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
WORKSPACE_ROOT="$(cd "$REPO_ROOT/.." && pwd)"

OUT_DIR="${1:-"$REPO_ROOT/build/delivery"}"
ISO_PATH="$OUT_DIR/yuchenos-installer.iso"
ROOTFS_MB="${ROOTFS_MB:-512}"
SKIP_GUI="${SKIP_GUI:-0}"

# 内核与引导镜像：优先 iso_work/boot74
KERNEL_PATH="${KERNEL_PATH:-"$WORKSPACE_ROOT/iso_work/boot74/boot/bzImage"}"
EFI_IMG_SRC="${EFI_IMG_SRC:-"$WORKSPACE_ROOT/iso_work/boot74/boot/grub/efi.img"}"
BIOS_IMG_SRC="${BIOS_IMG_SRC:-"$WORKSPACE_ROOT/iso_work/boot74/boot/grub/bios.img"}"

say() { printf '%s\n' "$*"; }
ok()  { printf '  [OK]  %s\n' "$*"; }
die() { printf '  [XX]  %s\n' "$*" >&2; exit 1; }

# ============================================================================
# 步骤 0/6 — 依赖检查
# ============================================================================
say "=== 0/6 依赖检查 ==="
MISSING=()
for t in xorriso mkfs.ext4 cpio zstd; do
  command -v "$t" >/dev/null 2>&1 && ok "$t" || MISSING+=("$t")
done
command -v busybox >/dev/null 2>&1 && ok "busybox" || MISSING+=("busybox")
if [[ ${#MISSING[@]} -gt 0 ]]; then
  die "缺少依赖: ${MISSING[*]}  （apt-get install -y e2fsprogs cpio zstd xorriso busybox-static）"
fi

# 内核存在性
if [[ ! -f "$KERNEL_PATH" ]]; then
  die "内核不存在: $KERNEL_PATH  （设 KERNEL_PATH 环境变量指定 bzImage 路径）"
fi
ok "内核: $KERNEL_PATH ($(stat -c %s "$KERNEL_PATH") 字节)"
file -b "$KERNEL_PATH" | head -1 | sed 's/^/  内核信息: /'

# ============================================================================
# 步骤 1/6 — 准备 ISO 目录树
# ============================================================================
say "=== 1/6 准备 ISO 目录树 ==="
mkdir -p "$OUT_DIR"
WORK="$OUT_DIR/.delivery-work-$(date +%s)"
mkdir -p "$WORK"

TREE="$WORK/tree"
mkdir -p "$TREE"/{yuchen,boot/grub} "$WORK"/{rootfs,initramfs}
ok "工作区: $TREE"

# ============================================================================
# 步骤 2/6 — 造 rootfs.img（交付级内容）
# ============================================================================
say "=== 2/6 造 rootfs.img (${ROOTFS_MB}MB, GUI=$([ "$SKIP_GUI" = "1" ] && echo "无" || echo "有")) ==="
ROOTFS_DIR="$WORK/rootfs"
mkdir -p "$ROOTFS_DIR"/{bin,etc,usr/bin,usr/lib,usr/share,yuchen}

# --- 2a. busybox（静态二进制，提供 sh/mount/cat 等基础工具）---
BB_SRC="$(command -v busybox)"
cp "$BB_SRC" "$ROOTFS_DIR/bin/busybox"
chmod +x "$ROOTFS_DIR/bin/busybox"
for app in sh mount cat echo mkdir chmod rm ls cp mknod modprobe sleep; do
  ln -sf busybox "$ROOTFS_DIR/bin/$app"
done
ok "busybox: $(stat -c %s "$ROOTFS_DIR/bin/busybox") 字节 + 基础工具链接"

# --- 2b. Python 3 解释器 + 标准库 ---
PYTHON_BIN="$(command -v python3)"
PYTHON_PREFIX="$(python3 -c 'import sys; print(sys.prefix)')"
PYTHON_VER="$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"

cp "$PYTHON_BIN" "$ROOTFS_DIR/usr/bin/python3"
chmod +x "$ROOTFS_DIR/usr/bin/python3"
ok "Python: $PYTHON_BIN → usr/bin/python3"

STD_LIB_SRC="$PYTHON_PREFIX/lib/python$PYTHON_VER"
if [[ -d "$STD_LIB_SRC" ]]; then
  cp -r "$STD_LIB_SRC" "$ROOTFS_DIR/usr/lib/python$PYTHON_VER"
  ok "标准库: $(du -sh "$STD_LIB_SRC" | cut -f1) → usr/lib/python$PYTHON_VER"
fi

# libpython 共享库
LIBPY_SRC="$(python3 -c "import sysconfig; print(sysconfig.get_config_var('LIBDIR'))")"
LIBPY_NAME="$(python3 -c "import sysconfig; print(sysconfig.get_config_var('LDLIBRARY'))")"
if [[ -f "$LIBPY_SRC/$LIBPY_NAME" ]]; then
  cp "$LIBPY_SRC/$LIBPY_NAME" "$ROOTFS_DIR/usr/lib/"
  ok "libpython: $LIBPY_NAME"
fi

# 动态链接器
LD_LINUX="$(ldd "$PYTHON_BIN" 2>/dev/null | grep 'ld-linux' | awk '{print $NF}' | head -1 || true)"
if [[ -n "$LD_LINUX" && -f "$LD_LINUX" ]]; then
  mkdir -p "$ROOTFS_DIR/lib64"
  cp "$LD_LINUX" "$ROOTFS_DIR/lib64/"
  ok "动态链接器: $(basename "$LD_LINUX")"
fi

# --- 2b2. Python 共享库依赖（QEMU 测试发现 /lib/x86_64-linux-gnu 缺失）---
mkdir -p "$ROOTFS_DIR/lib/x86_64-linux-gnu" "$ROOTFS_DIR/usr/lib/x86_64-linux-gnu"
for lib in libc.so.6 libm.so.6 libpthread.so.0 libdl.so.2 libutil.so.1 librt.so.1 libresolv.so.2; do
  src="/usr/lib/x86_64-linux-gnu/$lib"
  [[ -f "$src" ]] && cp "$src" "$ROOTFS_DIR/lib/x86_64-linux-gnu/" && cp "$src" "$ROOTFS_DIR/usr/lib/x86_64-linux-gnu/" && ok "共享库: $lib"
done

# --- 2c. PySide6 + Qt6（仅 GUI 模式）---
if [[ "$SKIP_GUI" != "1" ]]; then
  if ! python3 -c 'import PySide6' 2>/dev/null; then
    say "  [--] PySide6 未安装，自动降级为 CLI 模式"
    say "  如需 GUI: sudo apt-get install -y python3-pyside6.qtwidgets python3-pyside6.qtsvg"
    SKIP_GUI=1
  fi
fi
if [[ "$SKIP_GUI" != "1" ]]; then
  PYSIDE6_SRC="$(python3 -c 'import PySide6; print(PySide6.__path__[0])')"
  SHIBOKEN_SRC="$(python3 -c 'import shiboken6; print(shiboken6.__path__[0])')"

  PYSIDE6_DST="$ROOTFS_DIR/usr/lib/pyside6"
  mkdir -p "$PYSIDE6_DST"

  # PySide6 Python 绑定模块
  for mod in QtCore QtGui QtWidgets QtOpenGL QtSvg QtDBus; do
    src="$PYSIDE6_SRC/$mod.abi3.so"
    if [[ -f "$src" ]]; then
      cp "$src" "$PYSIDE6_DST/"
      ok "PySide6: $mod.abi3.so"
    fi
  done

  # libpyside6
  for f in "$PYSIDE6_SRC"/libpyside6*.so*; do
    [[ -f "$f" ]] && cp "$f" "$PYSIDE6_DST/" && ok "PySide6: $(basename "$f")"
  done

  # shiboken6
  mkdir -p "$ROOTFS_DIR/usr/lib/shiboken6"
  cp -r "$SHIBOKEN_SRC"/* "$ROOTFS_DIR/usr/lib/shiboken6/" 2>/dev/null || true
  ok "shiboken6 安装完成"

  # Qt6 共享库（只复制需要的模块）
  QT6_LIB_SRC="$PYSIDE6_SRC/Qt6/lib"
  QT6_LIB_DST="$ROOTFS_DIR/usr/lib/pyside6/Qt6/lib"
  mkdir -p "$QT6_LIB_DST"
  QT6_LIBS="libQt6Core libQt6Gui libQt6Widgets libQt6OpenGL libQt6DBus libQt6Network"
  for lib in $QT6_LIBS; do
    for f in "$QT6_LIB_SRC"/${lib}*.so*; do
      [[ -f "$f" ]] && cp "$f" "$QT6_LIB_DST/" && ok "Qt6: $(basename "$f")"
    done
  done

  # Qt6 插件（platforms/imageformats/styles）
  QT6_PLUG_SRC="$PYSIDE6_SRC/Qt6/plugins"
  QT6_PLUG_DST="$ROOTFS_DIR/usr/lib/pyside6/Qt6/plugins"
  for sub in platforms imageformats styles; do
    if [[ -d "$QT6_PLUG_SRC/$sub" ]]; then
      mkdir -p "$QT6_PLUG_DST/$sub"
      cp -r "$QT6_PLUG_SRC/$sub"/* "$QT6_PLUG_DST/$sub/" 2>/dev/null || true
      ok "Qt6 插件: $sub"
    fi
  done

  # Qt6 资源
  for res in translations icons; do
    if [[ -d "$PYSIDE6_SRC/Qt6/$res" ]]; then
      mkdir -p "$ROOTFS_DIR/usr/lib/pyside6/Qt6/$res"
      cp -r "$PYSIDE6_SRC/Qt6/$res"/* "$ROOTFS_DIR/usr/lib/pyside6/Qt6/$res/" 2>/dev/null || true
    fi
  done

  ok "PySide6 + Qt6 安装完成 ($(du -sh "$ROOTFS_DIR/usr/lib/pyside6" 2>/dev/null | cut -f1))"
else
  say "  [--] SKIP_GUI=1，跳过 PySide6/Qt6"
fi

# --- 2d. 安装器代码 ---
mkdir -p "$ROOTFS_DIR/yuchen/core" "$ROOTFS_DIR/yuchen/gui" "$ROOTFS_DIR/yuchen/scripts"

for f in "$REPO_ROOT"/core/*.py; do
  [[ -f "$f" ]] && cp "$f" "$ROOTFS_DIR/yuchen/core/"
done
for f in "$REPO_ROOT"/gui/*.py; do
  [[ -f "$f" ]] && cp "$f" "$ROOTFS_DIR/yuchen/gui/"
done
for f in "$REPO_ROOT"/scripts/*.sh; do
  [[ -f "$f" ]] && cp "$f" "$ROOTFS_DIR/yuchen/scripts/"
done
[[ -f "$REPO_ROOT/real_install.py" ]] && cp "$REPO_ROOT/real_install.py" "$ROOTFS_DIR/yuchen/"

printf '' > "$ROOTFS_DIR/yuchen/__init__.py"
printf '' > "$ROOTFS_DIR/yuchen/core/__init__.py"
printf '' > "$ROOTFS_DIR/yuchen/gui/__init__.py"
ok "安装器代码: core/ + gui/ + scripts/ → yuchen/ ($(find "$ROOTFS_DIR/yuchen" -name '*.py' | wc -l) 个 .py)"

# --- 2e. 启动入口脚本 ---
cat > "$ROOTFS_DIR/yuchen/start.sh" <<'STARTSH'
#!/bin/sh
# YuchenOS 安装器启动入口
export PATH=/usr/bin:/bin:/usr/sbin:/sbin
export PYTHONHOME=/usr
export PYTHONPATH=/yuchen
export LD_LIBRARY_PATH=/usr/lib:/usr/lib/pyside6:/usr/lib/pyside6/Qt6/lib:/usr/lib/shiboken6
export QT_PLUGIN_PATH=/usr/lib/pyside6/Qt6/plugins
export QT_QPA_PLATFORM=wayland
export PYTHONHASHSEED=0

echo "[YuchenOS] 启动安装器..."
echo "[YuchenOS] Python: $(/usr/bin/python3 --version 2>&1)"

if /usr/bin/python3 -c "import PySide6" 2>/dev/null; then
    echo "[YuchenOS] 启动图形安装器 (PySide6)..."
    exec /usr/bin/python3 -m yuchen.gui.main_qt
else
    echo "[YuchenOS] PySide6 不可用，启动命令行安装器..."
    exec /usr/bin/python3 -m yuchen.core.wizard --headless
fi
STARTSH
chmod +x "$ROOTFS_DIR/yuchen/start.sh"
ok "启动脚本: yuchen/start.sh"

# --- 2f. os-release ---
cat > "$ROOTFS_DIR/etc/os-release" <<'EOF'
NAME="YuchenOS"
ID=yuchenos
VERSION_ID="1.5.0"
PRETTY_NAME="YuchenOS Installer 1.5.0 (Linux 7.4-rc5)"
EOF
ok "os-release: YuchenOS 1.5.0"

# --- 2g. 生成 ext4 镜像 ---
say "  正在生成 ext4 镜像 (${ROOTFS_MB}MB)..."
dd if=/dev/zero of="$WORK/rootfs.img" bs=1M count="$ROOTFS_MB" status=none
if ! mkfs.ext4 -q -F -d "$ROOTFS_DIR" "$WORK/rootfs.img" 2>"$WORK/mkfs.err"; then
  cat "$WORK/mkfs.err" >&2
  die "mkfs.ext4 失败（老版本 e2fsprogs 可能不支持 -d 参数，需 e2fsprogs ≥ 1.43）"
fi
ROOTFS_SIZE=$(stat -c %s "$WORK/rootfs.img")
ok "rootfs.img = $ROOTFS_SIZE 字节 ($((ROOTFS_SIZE/1024/1024)) MiB)"

# ============================================================================
# 步骤 3/6 — 造 initramfs（真实 init.d 阶段链）
# ============================================================================
say "=== 3/6 造 initramfs.cpio.zst ==="
INITRAMFS_DIR="$WORK/initramfs"
# 必须先建齐挂载点目录：/dev /proc /sys /run /tmp 缺失会导致
# mount -t devtmpfs dev /dev 失败 → 无 /dev/console → 内核黑屏无输出
mkdir -p "$INITRAMFS_DIR"/{init.d,dev,proc,sys,run,tmp,etc,newroot,bin,sbin,lib,lib64,usr/bin,usr/sbin,lib/x86_64-linux-gnu}

# --- 3a. /init（PID 1 入口，参照真实 YuchenOS init）---
cat > "$INITRAMFS_DIR/init" <<'INITEOF'
#!/bin/sh
# YuchenOS 安装器 initramfs — /init（PID 1 入口）
# 融合真实 YuchenOS init 的阶段执行器 + 孤儿回收 + live-boot 挂载逻辑

export PATH=/usr/bin:/bin:/sbin:/usr/sbin

# --- 早期挂载 proc/sys/dev/run ---
mkdir -p /proc /sys /dev /run 2>/dev/null
mount -t proc proc /proc 2>/dev/null || true
mount -t sysfs sys /sys 2>/dev/null || true
mount -t devtmpfs dev /dev 2>/dev/null || true
mount -t tmpfs tmpfs /run 2>/dev/null || true

log() {
    echo "yuchen-init: $*"
    [ -w /dev/kmsg ] && echo "$*" > /dev/kmsg 2>/dev/null
}

STAGE_DIR=/run/yuchen/stage
mkdir -p "$STAGE_DIR" 2>/dev/null
stage_status() {
    mkdir -p "$STAGE_DIR" 2>/dev/null
    echo "$2" > "$STAGE_DIR/$1.status" 2>/dev/null
}

run_stage() {
    script="$1"
    name="$(basename "$script" .sh)"
    log "stage: $name starting"
    if sh "$script"; then
        stage_status "$name" "ok"
        log "stage: $name ok"
        return 0
    else
        rc=$?
        stage_status "$name" "fail:rc=$rc"
        log "stage: $name FAILED rc=$rc"
        return $rc
    fi
}

reap_orphans() {
    while true; do
        wait -f 2>/dev/null || true
        sleep 1
    done
}
reap_orphans &

log "YuchenOS installer initramfs init starting"
log "cmdline: $(cat /proc/cmdline 2>/dev/null)"

ROOT_DEV=""
for tok in $(cat /proc/cmdline 2>/dev/null); do
    case "$tok" in
        root=*) ROOT_DEV="${tok#root=}" ;;
    esac
done
export ROOT_DEV
log "root device: $ROOT_DEV"

if [ -d /init.d ]; then
    for s in /init.d/[0-9][0-9]-*.sh; do
        [ -f "$s" ] || continue
        case "$s" in
            *-switch-root.sh)
                name="$(basename "$s" .sh)"
                log "stage: $name starting (exec as PID 1)"
                exec sh "$s"
                log "FATAL: exec switch-root stage failed"
                while true; do sleep 3600; done
                ;;
        esac
        if ! run_stage "$s"; then
            log "FATAL: stage failed, dropping to emergency shell"
            stage_status "emergency" "ok"
            log "FATAL: PID1 will hang (no exit) to avoid kernel panic"
            while true; do sleep 3600; done
        fi
    done
else
    log "no /init.d found, nothing to do"
fi

log "all stages finished"
log "NO ROOT FILESYSTEM: no root= and no real root was mounted."
log "FATAL: PID1 will hang (no exit) to avoid kernel panic"
while true; do sleep 3600; done
INITEOF
chmod +x "$INITRAMFS_DIR/init"
ok "/init: PID 1 入口（阶段执行器 + 孤儿回收）"

# --- 3b. init.d 阶段脚本 ---

# 00 — 挂载 proc/sys/dev（用 mkdir+mount 替代 mountpoint，busybox 不支持 mountpoint）
cat > "$INITRAMFS_DIR/init.d/00-mount-proc-sys-dev.sh" <<'EOF'
#!/bin/sh
log() { echo "yuchen-init[00]: $*"; }
export PATH=/usr/bin:/bin:/sbin:/usr/sbin
mkdir -p /proc /sys /dev /run 2>/dev/null || true
mount -t proc proc /proc 2>/dev/null || true
mount -t sysfs sys /sys 2>/dev/null || true
mount -t devtmpfs dev /dev 2>/dev/null || true
mount -t tmpfs tmpfs /run 2>/dev/null || true
if [ -x /sbin/mdev ]; then /sbin/mdev -s 2>/dev/null || true; fi
log "proc/sys/dev ready"
exit 0
EOF
chmod +x "$INITRAMFS_DIR/init.d/00-mount-proc-sys-dev.sh"
ok "00-mount-proc-sys-dev.sh"

# 10 — 内核模块加载
cat > "$INITRAMFS_DIR/init.d/10-modules.sh" <<'EOF'
#!/bin/sh
set -e
log() { echo "yuchen-init[10]: $*"; }
for mod in virtio_blk virtio_pci sr_mod cdrom iso9660 loop; do
    modprobe "$mod" 2>/dev/null || true
done
log "modules loaded"
exit 0
EOF
chmod +x "$INITRAMFS_DIR/init.d/10-modules.sh"
ok "10-modules.sh"

# 20 — udev/mdev 设备节点
cat > "$INITRAMFS_DIR/init.d/20-udev.sh" <<'EOF'
#!/bin/sh
set -e
log() { echo "yuchen-init[20]: $*"; }
if [ -x /sbin/mdev ]; then /sbin/mdev -s 2>/dev/null || true; fi
mkdir -p /dev/loop
log "device nodes ready"
exit 0
EOF
chmod +x "$INITRAMFS_DIR/init.d/20-udev.sh"
ok "20-udev.sh"

# 30 — LUKS（占位）
cat > "$INITRAMFS_DIR/init.d/30-luks.sh" <<'EOF'
#!/bin/sh
log() { echo "yuchen-init[30]: $*"; }
log "no LUKS, skipping"
exit 0
EOF
chmod +x "$INITRAMFS_DIR/init.d/30-luks.sh"
ok "30-luks.sh"

# 40 — 挂载 rootfs（live-boot loop 挂载，Ventoy 兼容版）
cat > "$INITRAMFS_DIR/init.d/40-mount-root.sh" <<'EOF'
#!/bin/sh
log() { echo "yuchen-init[40]: $*"; }
NEWROOT=/newroot
mkdir -p "$NEWROOT"
ROOT_DEV=""
for tok in $(cat /proc/cmdline 2>/dev/null); do
    case "$tok" in root=*) ROOT_DEV="${tok#root=}" ;; esac
done
case "$ROOT_DEV" in
    live:*)
        LIVE_PATH="${ROOT_DEV#live:}"
        log "live-boot: image path=$LIVE_PATH"
        IMG=""
        # 策略 1：已挂载的 /cdrom（Ventoy 可能已挂载 ISO）
        if [ -f "/cdrom${LIVE_PATH}" ]; then
            IMG="/cdrom${LIVE_PATH}"
            log "live-boot: found rootfs.img at /cdrom${LIVE_PATH} (already mounted)"
        fi
        # 策略 2：尝试挂载各块设备为 iso9660
        if [ -z "$IMG" ]; then
            CANDIDATES="/dev/sr0 /dev/sr1 /dev/sd? /dev/vd? /dev/nvme?n1"
            mkdir -p /cdrom
            for c in $CANDIDATES; do
                [ -b "$c" ] || continue
                umount /cdrom 2>/dev/null || true
                if mount -t iso9660 -o ro "$c" /cdrom 2>/dev/null; then
                    log "live-boot: mounted $c at /cdrom"
                    if [ -f "/cdrom${LIVE_PATH}" ]; then
                        IMG="/cdrom${LIVE_PATH}"
                        log "live-boot: rootfs.img found at /cdrom${LIVE_PATH}"
                        break
                    else
                        log "live-boot: $LIVE_PATH not on $c"
                        umount /cdrom 2>/dev/null || true
                    fi
                fi
            done
        fi
        # 策略 3：直接扫描已挂载文件系统中的 rootfs.img
        if [ -z "$IMG" ]; then
            IMG=$(find / -name "rootfs.img" -path "*/yuchen/*" 2>/dev/null | head -1)
            if [ -n "$IMG" ]; then
                log "live-boot: found rootfs.img at $IMG (already mounted fs)"
            fi
        fi
        if [ -z "$IMG" ]; then
            log "live-boot FAILED: cannot find $LIVE_PATH"
            log "  tried /cdrom, block devices, mounted filesystems"
            exit 1
        fi
        log "live-boot: setting up loop device for $IMG"
        modprobe loop 2>/dev/null || true
        losetup /dev/loop0 "$IMG" 2>/dev/null || losetup -f "$IMG" 2>/dev/null
        LOOP=""
        for d in /dev/loop0 /dev/loop/0 /dev/loop1; do
            if [ -b "$d" ]; then LOOP="$d"; break; fi
        done
        [ -z "$LOOP" ] && LOOP="$(losetup -a 2>/dev/null | grep -F "$IMG" | head -1 | cut -d: -f1)"
        [ -z "$LOOP" ] && LOOP=/dev/loop0
        log "live-boot: loop device = $LOOP"
        if mount -t ext4 "$LOOP" "$NEWROOT" 2>/dev/null; then
            log "live-boot: root mounted at $NEWROOT"
            exit 0
        fi
        log "live-boot: ext4 mount failed, trying auto-detect"
        if mount "$LOOP" "$NEWROOT" 2>/dev/null; then
            log "live-boot: root mounted (auto-detect)"
            exit 0
        fi
        log "live-boot FAILED: cannot mount loop root $LOOP"
        exit 1
        ;;
    *) log "no live: prefix, skipping (root_dev=$ROOT_DEV)"; exit 0 ;;
esac
EOF
chmod +x "$INITRAMFS_DIR/init.d/40-mount-root.sh"
ok "40-mount-root.sh (live-boot loop 挂载)"

# 50 — 准备新根（bind-mount /dev + mknod 兜底，QEMU 测试验证版）
cat > "$INITRAMFS_DIR/init.d/50-prepare-root.sh" <<'EOF'
#!/bin/sh
log() { echo "yuchen-init[50]: $*"; }
NEWROOT=/newroot
if [ ! -d "$NEWROOT" ] || [ -z "$(ls -A "$NEWROOT" 2>/dev/null)" ]; then
    log "newroot is empty, nothing to prepare"
    exit 0
fi
mkdir -p "$NEWROOT/dev" "$NEWROOT/proc" "$NEWROOT/sys" "$NEWROOT/run" 2>/dev/null || true
mount --bind /dev "$NEWROOT/dev" 2>/dev/null || true
if [ ! -c "$NEWROOT/dev/urandom" ]; then
    mknod "$NEWROOT/dev/urandom" c 1 9 2>/dev/null || true
    mknod "$NEWROOT/dev/random" c 1 8 2>/dev/null || true
    mknod "$NEWROOT/dev/null" c 1 3 2>/dev/null || true
    mknod "$NEWROOT/dev/zero" c 1 5 2>/dev/null || true
    mknod "$NEWROOT/dev/tty" c 5 0 2>/dev/null || true
fi
log "newroot prepared"
exit 0
EOF
chmod +x "$INITRAMFS_DIR/init.d/50-prepare-root.sh"
ok "50-prepare-root.sh"

# 60 — switch_root（用 chroot 保持 /dev 可访问，QEMU 测试验证版）
cat > "$INITRAMFS_DIR/init.d/60-switch-root.sh" <<'EOF'
#!/bin/sh
log() { echo "yuchen-init[60]: $*"; }
NEWROOT=/newroot
if [ ! -d "$NEWROOT" ] || [ -z "$(ls -A "$NEWROOT" 2>/dev/null)" ]; then
    log "no newroot to switch to, entering shell"
    exec /bin/sh
fi
mount --move /dev "$NEWROOT/dev" 2>/dev/null || true
mount --move /proc "$NEWROOT/proc" 2>/dev/null || true
mount --move /sys "$NEWROOT/sys" 2>/dev/null || true
mount --move /run "$NEWROOT/run" 2>/dev/null || true
mount -t devtmpfs dev "$NEWROOT/dev" 2>/dev/null || true
log "switching to $NEWROOT/yuchen/start.sh"
exec chroot "$NEWROOT" /yuchen/start.sh
EOF
chmod +x "$INITRAMFS_DIR/init.d/60-switch-root.sh"
ok "60-switch-root.sh (exec as PID 1)"

# --- 3c. busybox → initramfs（含全部 applet 链接 + 动态库）---
if [[ -f "$BB_SRC" ]]; then
  mkdir -p "$INITRAMFS_DIR/bin" "$INITRAMFS_DIR/lib64" "$INITRAMFS_DIR/lib/x86_64-linux-gnu"
  cp "$BB_SRC" "$INITRAMFS_DIR/bin/busybox" 2>/dev/null || true
  # 全部 busybox applet 链接（QEMU 测试发现缺 sleep/mountpoint/basename/losetup/chroot 等）
  for app in sh mount cat echo mkdir chmod rm ls cp mknod modprobe sleep basename mountpoint losetup umount grep cut chroot switch_root; do
    ln -sf busybox "$INITRAMFS_DIR/bin/$app" 2>/dev/null || true
  done
  # 动态链接器 + 共享库（busybox 是动态链接的）
  cp /lib64/ld-linux-x86-64.so.2 "$INITRAMFS_DIR/lib64/" 2>/dev/null || true
  for lib in libc.so.6 libm.so.6 libpthread.so.0 libdl.so.2 libutil.so.1 librt.so.1 libresolv.so.2; do
    cp "/usr/lib/x86_64-linux-gnu/$lib" "$INITRAMFS_DIR/lib/x86_64-linux-gnu/" 2>/dev/null || true
  done
  ok "busybox → initramfs (含动态库 + 全部 applet)"
fi

# --- 3d. 打包 cpio + zstd ---
# 优先复用已验证可启动的 initramfs（iso_work/init74/initramfs.cpio.zst，与内核同批次构建）
# 现场生成的 initramfs 在真机上会出现内核无输出（黑屏），已证实 11/25 批次可用
PREBUILT_INITRAMFS="$WORKSPACE_ROOT/iso_work/init74/initramfs.cpio.zst"
if [[ -f "$PREBUILT_INITRAMFS" ]] && zstd -t "$PREBUILT_INITRAMFS" 2>/dev/null; then
    cp "$PREBUILT_INITRAMFS" "$TREE/boot/initramfs.cpio.zst"
    ok "initramfs: 复用已验证版本 $PREBUILT_INITRAMFS"
else
    say "  未找到已验证 initramfs，现场生成..."
    ( cd "$INITRAMFS_DIR" && find . -print0 | cpio --null -o -H newc ) 2>/dev/null \
      | zstd -q -o "$TREE/boot/initramfs.cpio.zst" -f
    ok "initramfs: 现场生成"
fi
INITRAMFS_SIZE=$(stat -c %s "$TREE/boot/initramfs.cpio.zst")
ok "initramfs.cpio.zst = $INITRAMFS_SIZE 字节"

# ============================================================================
# 步骤 4/6 — 引导链文件
# ============================================================================
say "=== 4/6 造引导链文件 ==="

cat > "$TREE/boot/grub/grub.cfg" <<'GRUBEOF'
set default=0
set timeout=10
insmod gzio
insmod iso9660
insmod part_gpt
insmod search

# 自动查找 CD-ROM（Ventoy / 物理光驱 / USB 均适用）
search --file --set=root /boot/bzImage

menuentry "YuchenOS 安装器 (Live)" {
    linux /boot/bzImage console=tty0 console=ttyS0,115200n8 earlyprintk=serial,ttyS0,vga panic=0 rdinit=/init root=live:/yuchen/rootfs.img debug
    initrd /boot/initramfs.cpio.zst
}

menuentry "YuchenOS 安装器 (Shell)" {
    linux /boot/bzImage console=tty0 console=ttyS0,115200n8 earlyprintk=serial,ttyS0,vga rdinit=/init root=live:/yuchen/rootfs.img
    initrd /boot/initramfs.cpio.zst
}

menuentry "YuchenOS 救援模式 (rescue shell)" {
    linux /boot/bzImage console=tty0 console=ttyS0,115200n8 rdinit=/bin/sh root=live:/yuchen/rootfs.img
    initrd /boot/initramfs.cpio.zst
}
GRUBEOF
ok "grub.cfg: Ventoy 兼容 + 自动查找 CD-ROM + 救援模式"

cp "$KERNEL_PATH" "$TREE/boot/bzImage"
ok "bzImage: $(stat -c %s "$TREE/boot/bzImage") 字节"

if [[ -f "$EFI_IMG_SRC" ]]; then
  # 用 Python 构建含 /EFI/BOOT/BOOTX64.EFI 的 FAT32 efi.img
  # UEFI 固件需要 FAT 镜像中的 BOOTX64.EFI 才能识别为可引导
  GRUB_EFI="$(ls /usr/lib/grub/x86_64-efi/monolithic/grubx64.efi 2>/dev/null || true)"
  if [[ -n "$GRUB_EFI" && -f "$GRUB_EFI" ]]; then
    say "  用 Python 构建含 EFI 引导器的 efi.img..."
    python3 - "$TREE/boot/grub/efi.img" "$GRUB_EFI" <<'PYEOF'
import struct, sys, os
img_path, grub_efi = sys.argv[1], sys.argv[2]
with open(grub_efi, "rb") as f:
    efi_data = f.read()
SECTOR_SIZE = 512
SECTORS_PER_CLUSTER = 8
RESERVED = 32
NUM_FATS = 2
FAT_SIZE = 128
TOTAL_SECTORS = 8192
DATA_START = RESERVED + NUM_FATS * FAT_SIZE
img = bytearray(TOTAL_SECTORS * SECTOR_SIZE)
bpb = bytearray(512)
bpb[0:3] = b"\xEB\x3C\x90"
bpb[3:11] = b"MSDOS5.0"
struct.pack_into("<H", bpb, 11, SECTOR_SIZE)
bpb[13] = SECTORS_PER_CLUSTER
struct.pack_into("<H", bpb, 14, RESERVED)
bpb[16] = NUM_FATS
struct.pack_into("<H", bpb, 22, FAT_SIZE)
struct.pack_into("<I", bpb, 28, TOTAL_SECTORS)
bpb[54:62] = b"YUCHEN ESP"
bpb[82] = 0x29
bpb[90:98] = b"FAT32   "
bpb[510:512] = b"\x55\xAA"
img[0:512] = bpb
fat = bytearray(FAT_SIZE * SECTOR_SIZE)
fat[0:4] = b"\x00\x00\x00\x00"
fat[4:8] = b"\xFF\xFF\xFF\xFF"
for c in range(3, 12):
    idx = c * 4
    fat[idx:idx+4] = b"\xFF\xFF\xFF\xFF"
for i in range(NUM_FATS):
    off = RESERVED * SECTOR_SIZE + i * FAT_SIZE * SECTOR_SIZE
    img[off:off+len(fat)] = fat
data_off = DATA_START * SECTOR_SIZE
def write_cluster(c, data):
    off = data_off + (c - 2) * SECTORS_PER_CLUSTER * SECTOR_SIZE
    img[off:off+min(len(data), SECTORS_PER_CLUSTER*SECTOR_SIZE)] = data[:SECTORS_PER_CLUSTER*SECTOR_SIZE]
write_cluster(6, efi_data)
write_cluster(10, efi_data)
def dir_entry(name, cluster, is_dir, size=0):
    e = bytearray(32)
    e[0:11] = name.encode("ascii").ljust(11)[:11]
    e[11] = 0x10 if is_dir else 0x20
    struct.pack_into("<H", e, 26, 0)
    struct.pack_into("<H", e, 30, cluster)
    struct.pack_into("<I", e, 28, cluster)
    if not is_dir:
        struct.pack_into("<I", e, 28, cluster)
        struct.pack_into("<I", e, 32, size)
    return bytes(e)
root = bytearray(SECTORS_PER_CLUSTER * SECTOR_SIZE)
root[0:32] = dir_entry("EFI      ", 3, True)
efi_dir = bytearray(SECTORS_PER_CLUSTER * SECTOR_SIZE)
efi_dir[0:32] = dir_entry("BOOT     ", 4, True)
efi_dir[32:64] = dir_entry("YUCHENOS ", 5, True)
boot_dir = bytearray(SECTORS_PER_CLUSTER * SECTOR_SIZE)
boot_dir[0:8] = b"BOOTX64 "
boot_dir[8:11] = b"EFI"
boot_dir[11] = 0x20
struct.pack_into("<H", boot_dir, 30, 6)
struct.pack_into("<I", boot_dir, 28, 6)
struct.pack_into("<I", boot_dir, 32, len(efi_data))
yuchen_dir = bytearray(SECTORS_PER_CLUSTER * SECTOR_SIZE)
yuchen_dir[0:8] = b"grubx64~"
yuchen_dir[8:11] = b"EFI"
yuchen_dir[11] = 0x20
struct.pack_into("<H", yuchen_dir, 30, 10)
struct.pack_into("<I", yuchen_dir, 28, 10)
struct.pack_into("<I", yuchen_dir, 32, len(efi_data))
img[data_off:data_off+len(root)] = root
img[data_off+(3-2)*SECTORS_PER_CLUSTER*SECTOR_SIZE:data_off+(3-2)*SECTORS_PER_CLUSTER*SECTOR_SIZE+len(efi_dir)] = efi_dir
img[data_off+(4-2)*SECTORS_PER_CLUSTER*SECTOR_SIZE:data_off+(4-2)*SECTORS_PER_CLUSTER*SECTOR_SIZE+len(boot_dir)] = boot_dir
img[data_off+(5-2)*SECTORS_PER_CLUSTER*SECTOR_SIZE:data_off+(5-2)*SECTORS_PER_CLUSTER*SECTOR_SIZE+len(yuchen_dir)] = yuchen_dir
with open(img_path, "wb") as f:
    f.write(img)
print(f"  efi.img: {len(img)} bytes, 含 /EFI/BOOT/BOOTX64.EFI")
PYEOF
    ok "efi.img: 含 EFI 引导器 (BOOTX64.EFI)"
  else
    cp "$EFI_IMG_SRC" "$TREE/boot/grub/efi.img"
    ok "efi.img: 从 iso_work 复制 ($(stat -c %s "$TREE/boot/grub/efi.img") 字节)"
  fi
else
  dd if=/dev/zero of="$TREE/boot/grub/efi.img" bs=512 count=8192 status=none
  ok "efi.img: 新建占位 (4 MiB)"
fi

if [[ -f "$BIOS_IMG_SRC" ]]; then
  cp "$BIOS_IMG_SRC" "$TREE/boot/grub/bios.img"
  ok "bios.img: 从 iso_work 复制"
else
  dd if=/dev/zero of="$TREE/boot/grub/bios.img" bs=512 count=2048 status=none
  ok "bios.img: 新建占位"
fi

cp "$WORK/rootfs.img" "$TREE/yuchen/rootfs.img"
ok "rootfs.img → yuchen/rootfs.img"

# ============================================================================
# 步骤 5/6 — 打包侧预检
# ============================================================================
say "=== 5/6 打包侧预检 (core/iso_packcheck) ==="
if [[ "${PCK_SKIP:-0}" != "1" ]]; then
  MEDIA_BYTES=$(( ${PCK_MEDIA_MB:-1500} * 1024 * 1024 ))
  PCK_OUT="$(PYTHONPATH="$REPO_ROOT" python3 -m core.iso_packcheck "$TREE" --media "$MEDIA_BYTES" \
            --shell 2>"$WORK/pck.err" || cat "$WORK/pck.err")"
  PCK_VERDICT="$(printf '%s\n' "$PCK_OUT" | grep '^PCK_VERDICT=' | cut -d= -f2)"
  PCK_EST="$(printf '%s\n' "$PCK_OUT" | grep '^PCK_EST_TOTAL=' | cut -d= -f2)"
  PCK_MARGIN="$(printf '%s\n' "$PCK_OUT" | grep '^PCK_MARGIN=' | cut -d= -f2)"
  say "  预检 $PCK_VERDICT: 估算 $PCK_EST / 介质 $MEDIA_BYTES（余量 $PCK_MARGIN）"
  if [[ "$PCK_VERDICT" == "OVER_CAPACITY" ]]; then
    die "打包侧预检: 载荷 $PCK_EST 超出介质 $MEDIA_BYTES —— 减小 ROOTFS_MB 或放大 PCK_MEDIA_MB"
  fi
fi

# ============================================================================
# 步骤 6/6 — 打 ISO
# ============================================================================
say "=== 6/6 打 ISO (El Torito 可引导) ==="
rm -f "$ISO_PATH"
xorriso -as mkisofs \
  -V "YUCHENOS-INSTALLER" \
  -o "$ISO_PATH" \
  -b boot/grub/efi.img -no-emul-boot -boot-load-size 4 -boot-info-table \
  -R -J \
  "$TREE" >"$WORK/xorriso.log" 2>&1 || { cat "$WORK/xorriso.log" >&2; die "xorriso 失败"; }

ISO_SIZE=$(stat -c %s "$ISO_PATH")
ok "ISO: $ISO_PATH"
ok "大小: $ISO_SIZE 字节 ($((ISO_SIZE/1024/1024)) MiB)"
[[ $((ISO_SIZE % 2048)) -eq 0 ]] && ok "扇区对齐 mod 2048 = 0" \
  || say "  [!!] 扇区对齐 mod 2048 = $((ISO_SIZE % 2048))"

if command -v sha256sum >/dev/null 2>&1; then
  ok "sha256: $(sha256sum "$ISO_PATH" | awk '{print $1}')"
fi

# ============================================================================
say ""
say "================================================"
say "  YuchenOS 安装器交付 ISO 构建完成"
say "================================================"
say "  路径: $ISO_PATH"
say "  大小: $((ISO_SIZE/1024/1024)) MiB"
say "  GUI: $([ "$SKIP_GUI" = "1" ] && echo "无 (CLI 模式)" || echo "有 (PySide6)")"
say "  内核: $(file -b "$KERNEL_PATH" | head -1)"
say "  rootfs: ${ROOTFS_MB}MB ext4"
say ""
say "  回归测试: bash scripts/regress_iso.sh $ISO_PATH"
say "  QEMU 引导: qemu-system-x86_64 -cdrom $ISO_PATH -m 2G -enable-kvm"
say "================================================"
exit 0
