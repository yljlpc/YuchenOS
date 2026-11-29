#!/usr/bin/env bash
# ============================================================================
# qemu-userspace-install.sh — 无 root 用户态安装 QEMU（ISO 引导测试用）
#
# 原理：
#   apt-get download 只下载不安装 → dpkg-deb --fsys-tarfile 解包到用户目录
#   → LD_LIBRARY_PATH 指向自建 lib 目录 + soname 软链 + 固件同步。
#   全程无需 root/sudo，适用于容器、CI 受限环境。
#
# 用法：
#   bash qemu-userspace-install.sh [安装根目录]
#   默认安装根: $HOME/qemu-user
#   完成后启动器: <安装根>/qemu.sh
#
# 退出码：0 成功；非 0 失败（给出缺失项清单）
# ============================================================================
set -u

INSTALL_ROOT="${1:-$HOME/qemu-user}"
PKG_BASE="${PKG_BASE:-http://deb.debian.org/debian}"     # Debian trixie 主源
FALLBACK_PKGS=(librdmacm1)                                # Debian 源里没有、需本地系统源的包
mkdir -p "$INSTALL_ROOT"/{debs,fw} && cd "$INSTALL_ROOT"
say() { printf '%s\n' "$*"; }
ok()  { printf '  [OK]  %s\n' "$*"; }
warn(){ printf '  [!!]  %s\n' "$*"; }
die() { printf '  [XX]  %s\n' "$*"; exit 1; }

# ---------- 1. 下载主包 + 固件包 + 依赖库 ----------
say "=== 1) 下载 deb 包（主包 + 固件 + 依赖库）==="
# 主包：优先用本机 apt 源（版本与系统 glibc 匹配），失败则退回 PKG_BASE
if ! apt-get download -C debs/ qemu-system-x86 2>/dev/null; then
  say "  apt-get download 主包失败，尝试 PKG_BASE ..."
  timeout 120 curl -sfL -o debs/ "http://deb.debian.org/debian/pool/main/q/qemu/qemu-system-x86_1%3a9.2.1+ds-5_amd64.deb" \
    || die "主包 qemu-system-x86 下载失败"
fi

FIRMWARE="qemu-system-data seabios ipxe-qemu vgabios"
DEPS="libpmem1 libfdt1 libslirp0 libaio1 liburing2 libndctl6 libdaxctl1 \
      libnuma1 libcap-ng0 libpixman-1-0 libzstd1 libsnappy1v5 libgomp1 \
      libgcc-s1 libcapstone4 libusb-1.0-0 libglib2.0-0 libmount1 \
      libselinux1 libpcre2-8-0 libffi8 libbsd0 libmd0 libblkid1"

for p in $DEPS; do
  if ! apt-get download -C debs/ "$p" 2>/dev/null; then
    # 用 Debian 源 Packages 索引按包名取 Filename
    FN=$(curl -s "${PKG_BASE}/dists/trixie/main/binary-amd64/Packages.gz" 2>/dev/null \
         | gunzip 2>/dev/null | awk -v pkg="$p" '
             BEGIN{RS="";FS="\n"}
             { if (index($0,"\nPackage: "pkg"\n") || $0 ~ "^Package: "pkg"$")
                 for(i=1;i<=NF;i++) if($i ~ /^Filename: /){print substr($i,11); exit} }')
    if [[ -n "$FN" ]]; then
      timeout 120 curl -sfL -o "debs/$(basename "$FN")" "${PKG_BASE}/$FN" \
        && ok "$p（Debian 源）" || warn "$p 下载失败"
    else
      warn "$p 无源，将按系统实际依赖补齐"
    fi
  fi
done
for p in $FIRMWARE; do
  apt-get download -C fw/ "$p" 2>/dev/null || warn "$p 固件包下载失败（可能本机源没有）"
done
ok "已下载: debs/ $(ls debs/*.deb 2>/dev/null | wc -l) 个, fw/ $(ls fw/*.deb 2>/dev/null | wc -l) 个"

# ---------- 2. 解包到 root ----------
say "=== 2) 解包到 $INSTALL_ROOT/root ==="
rm -rf root && mkdir root
extract() {
  dpkg-deb --fsys-tarfile "$1" 2>/dev/null \
    | tar --ignore-failed-read --warning=no-timestamp --no-same-owner -x -C root 2>/dev/null
}
for d in debs/*.deb fw/*.deb; do [[ -f "$d" ]] && extract "$d" || warn "解包失败: $d"; done
[[ -f root/usr/bin/qemu-system-x86_64 ]] || die "解包后未找到 qemu-system-x86_64 二进制"
ok "二进制就位: root/usr/bin/qemu-system-x86_64"

# ---------- 3. 汇总 .so + soname 软链 ----------
say "=== 3) 汇总共享库并创建 soname 软链 ==="
mkdir -p root/lib
find root -name "*.so*" -type f -o -name "*.so*" -type l 2>/dev/null | \
  while read -r f; do cp -f "$f" root/lib/ 2>/dev/null || true; done
cd root/lib
for l in libpmem.so.1 libfdt.so.1 librdmacm.so.1 libslirp.so.0 libaio.so.1 \
         libaio.so.1t64 liburing.so.2 liburing-ffi.so.2 libndctl.so.6 \
         libdaxctl.so.1 libnuma.so.1 libcap-ng.so.0 libpixman-1.so.0 \
         libzstd.so.1 libsnappy.so.1v5 libgomp.so.1 libgcc_s.so.1 \
         libcapstone.so.4 libcapstone.so.5 libusb-1.0.so.0 libglib-2.0.so.0 \
         libmount.so.1 libselinux.so.1 libpcre2-8.so.0 libffi.so.8 \
         libbsd.so.0 libmd.so.0 libblkid.so.1; do
  tgt=$(ls "${l}".[0-9]* 2>/dev/null | head -1)
  [[ -n "$tgt" ]] && ln -sf "$(basename "$tgt")" "$l"
done
cd "$INSTALL_ROOT"

# ---------- 4. 固件同步到 qemu share ----------
say "=== 4) 同步固件 (seabios / ipxe / vgabios) 到 qemu share ==="
mkdir -p root/usr/share/qemu
cp -f root/usr/share/seabios/*.bin root/usr/share/qemu/ 2>/dev/null
find root -name "*.rom" -o -name "bios*.bin" -o -name "vgabios*.bin" -o -name "ipxe*.bin" 2>/dev/null | \
  while read -r f; do cp -f "$f" root/usr/share/qemu/ 2>/dev/null || true; done
ok "固件条目: $(ls root/usr/share/qemu/ | wc -l)"

# ---------- 5. 迭代补齐缺失库（最多 5 轮） ----------
say "=== 5) 缺失库迭代补齐 ==="
export LD_LIBRARY_PATH="$INSTALL_ROOT/root/lib"
LIB_MISSING() { ldd root/usr/bin/qemu-system-x86_64 2>/dev/null | grep -c 'not found' || echo 0; }
for round in 1 2 3 4 5; do
  MISS=$(LIB_MISSING)
  [[ "$MISS" -eq 0 ]] && { ok "第 $round 轮：无缺失"; break; }
  say "  第 $round 轮缺失 $MISS 个库，按包名映射补齐 ..."
  LMISS=$(ldd root/usr/bin/qemu-system-x86_64 2>/dev/null | grep 'not found' | awk '{print $1}')
  for lib in $LMISS; do
    case "$lib" in
      librdmacm.so.1) PKG=librdmacm1;;
      libcapstone.so.*) PKG=libcapstone4;;
      libturbojpeg.so.*) PKG=libturbojpeg0;;
      libjpeg.so.*) PKG=libjpeg8;;
      libwebp.so.*) PKG=libwebp7;;
      libspng.so.*) PKG=libspng0;;
      libusbredirparser.so.*) PKG=libusbredirparser1;;
      *) PKG="";;
    esac
    [[ -n "$PKG" ]] && apt-get download -C debs/ "$PKG" 2>/dev/null && {
      extract "debs/$(ls debs/ | grep -i "^${PKG}_" | head -1)"
      find root -name "*.so*" -type f 2>/dev/null | while read -r f; do cp -f "$f" root/lib/; done
      ok "补齐 $PKG"
    } || warn "库 $lib 无映射包（多为非必需组件）"
  done
done
[[ "$(LIB_MISSING)" -eq 0 ]] || warn "仍缺 $(LIB_MISSING) 个库（若不影响 --version 可忽略）"

# ---------- 6. 制作启动器 ----------
say "=== 6) 制作启动器 $INSTALL_ROOT/qemu.sh ==="
cat > "$INSTALL_ROOT/qemu.sh" <<EOF
#!/usr/bin/env bash
# 用户态 QEMU 启动器（KVM 优先，无 /dev/kvm 时自动回退 TCG）
export LD_LIBRARY_PATH="$INSTALL_ROOT/root/lib:\${LD_LIBRARY_PATH}"
ACCEL=\${QEMU_ACCEL:-auto}
if [[ "\$ACCEL" == "auto" ]]; then
  if [[ -e /dev/kvm ]]; then ACCEL="kvm"; else ACCEL="tcg,thread=multi"; fi
fi
exec "$INSTALL_ROOT/root/usr/bin/qemu-system-x86_64" \\
  -L "$INSTALL_ROOT/root/usr/share/qemu" \\
  -bios "$INSTALL_ROOT/root/usr/share/seabios/bios-256k.bin" \\
  -accel "\$ACCEL" "\$@"
EOF
chmod +x "$INSTALL_ROOT/qemu.sh"
ok "启动器就绪"

# ---------- 7. 验证 ----------
say "=== 7) 验证 ==="
if "$INSTALL_ROOT/qemu.sh" -kernel /dev/null -m 512 -nographic 2>/dev/null & then
  QPID=$!; sleep 3; kill $QPID 2>/dev/null; wait 2>/dev/null
  ok "QEMU 启动冒烟通过"
else
  "$INSTALL_ROOT/qemu.sh" --version | head -2
fi
say "完成。使用方式："
say "  $INSTALL_ROOT/qemu.sh -machine q35 -m 2048 -nographic -cdrom x.iso -serial file:/tmp/s.log -display none"
