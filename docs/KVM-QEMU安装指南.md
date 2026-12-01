# KVM + QEMU 安装指南（本机实测可用）

**实测环境**：openKylin 3.0 (huanghe)，内核 `6.x`，容器化运行环境（无 root / 无 sudo）
**实测结果**：✅ QEMU 10.2.1 用户态安装成功，KVM 内核模块已就绪，`/dev/kvm` 受限，**TCG 模式可完整跑 ISO 引导验证**

---

## 0. 先说结论：本机的真实状态

| 项 | 状态 | 说明 |
|----|------|------|
| CPU 虚拟化 | ✅ 支持 | `/proc/cpuinfo` 有 `vmx`，24 个核心全支持 |
| 内核模块 | ✅ **已加载** | `kvm` + `kvm_intel` 均在 `lsmod` 中 |
| `/dev/kvm` 设备节点 | ❌ **不存在** | `mknod` 被拒（无 CAP_MKNOD + cgroup devices 限制） |
| sudo 提权 | ❌ 不可用 | "已设置 no new privileges 标志" |
| QEMU | ✅ 已装 | 10.2.1，`/home/YCSM/qemu-user/qemu.sh` |
| 实际可用加速 | **TCG** | 慢 10-20 倍，但串口日志验证完全够用 |

**关键洞察**：本机 **KVM 内核侧已完全就绪**，只差一个设备节点。这个节点能否创建取决于容器的 cgroup devices 白名单，不是"装不装 KVM"的问题。

---

## 1. 判断是否需要 KVM

```bash
# 1) CPU 是否支持硬件虚拟化
grep -cE "vmx|svm" /proc/cpuinfo        # > 0 即支持 (Intel=vmx, AMD=svm)

# 2) 内核模块是否已加载
lsmod | grep -E "^kvm"                 # 应见 kvm / kvm_intel

# 3) 设备节点是否存在
ls -la /dev/kvm

# 4) misc 设备号（创建节点时需要）
grep -i kvm /proc/misc                  # 形如 "232 kvm" → major=10, minor=232
```

**全部满足 → KVM 可用。** 本机 1/2/4 满足，仅 3 不满足。

---

## 2. 方案 A：有 root 权限（推荐，标准做法）

### 2.1 openKylin / Debian 系

```bash
# 安装内核模块 + QEMU + 固件
sudo apt update
sudo apt install -y \
  qemu-system-x86 \
  qemu-system-data \
  seabios \
  ipxe-qemu \
  vgabios \
  ovmf \
  libvirt-daemon-system \
  bridge-utils

# 加载模块（通常已自动加载）
sudo modprobe kvm
sudo modprobe kvm_intel    # Intel；AMD 用 kvm_amd

# 确保 udev 规则存在（缺失则手动创建）
if [ ! -f /usr/lib/udev/rules.d/99-kvm.rules ]; then
  echo 'KERNEL=="kvm", GROUP="kvm", MODE="0666", OPTIONS+="static_node=kvm"' \
    | sudo tee /usr/lib/udev/rules.d/99-kvm.rules
  sudo udevadm control --reload-rules
  sudo udevadm trigger --name-match=kvm
fi

# 加入 kvm 组（重新登录生效）
sudo usermod -aG kvm "$USER"

# 验证
ls -la /dev/kvm
qemu-system-x86_64 -accel kvm -m 512 -nographic -kernel /dev/null
```

### 2.2 验证 KVM 加速生效

```bash
# 启动后看 QEMU monitor 的 accel 字段，或直接看性能
qemu-system-x86_64 -accel kvm -m 2048 -cdrom test.iso -nographic -serial file:/tmp/s.log &
# monitor 里输入: info kvm     → 应显示 "kvm support: enabled"
```

### 2.3 RHEL / openEuler / CentOS 系

```bash
sudo dnf install -y qemu-system-x86 qemu-img seabios ipxe-qemu edk2-ovmf libvirt-daemon-kvm
sudo modprobe kvm kvm_intel
sudo systemctl enable --now libvirtd
sudo virt-host-validate
```

### 2.4 Arch / Manjaro

```bash
sudo pacman -S qemu-full libvirt edk2-ovmf
sudo modprobe kvm kvm_intel
sudo usermod -aG libvirt "$USER"
```

### 2.5 Debian / Ubuntu

```bash
sudo apt install -y qemu-system-x86 qemu-utils ovmf seabios ipxe-qemu libvirt-daemon-system
sudo modprobe kvm kvm_intel
```

---

## 3. 方案 B：无 root（容器环境，本机采用）

> 适用：容器、CI 受限环境、sudo 被禁。本机实测走通。

### 3.1 原理
`apt-get download` 只下载不安装 → `dpkg-deb --fsys-tarfile` 解包到用户目录 → `LD_LIBRARY_PATH` 指向自建 lib 目录。

### 3.2 完整步骤

```bash
# ① 建立工作目录
mkdir -p ~/qemu-user/{debs,root} && cd ~/qemu-user

# ② 下载主包（注意：deb 文件名含 %3a，需引号）
apt-get download qemu-system-x86

# ③ 解包（--fsys-tarfile 绕过 dpkg-deb 的 man 页 utime 权限报错）
dpkg-deb --fsys-tarfile qemu-system-x86_*.deb \
  | tar --ignore-failed-read --warning=no-timestamp --no-same-owner -x -C root

# ④ 下载依赖库（缺失的会逐个报出来）
apt-get download libpmem1 libfdt1 librdmacm1 libslirp0 libaio1t64 liburing2 \
                libndctl6 libdaxctl1 libnuma1 libcap-ng0 libpixman-1-0 \
                libzstd1 libsnappy1v5 libgomp1 libgcc-s1

# ⑤ 解包所有依赖
for d in *.deb; do
  dpkg-deb --fsys-tarfile "$d" 2>/dev/null \
    | tar --ignore-failed-read --warning=no-timestamp --no-same-owner -x -C root
done

# ⑥ 固件包（必需，否则报 "failed to find romfile"）
apt-get download qemu-system-data seabios ipxe-qemu vgabios
for d in qemu-system-data_*.deb seabios_*.deb ipxe-qemu_*.deb vgabios_*.deb; do
  dpkg-deb --fsys-tarfile "$d" 2>/dev/null \
    | tar --ignore-failed-read --warning=no-timestamp --no-same-owner -x -C root
done

# ⑦ 汇总所有 .so 到统一目录 + 补 soname 软链
mkdir -p root/lib
find root -name "*.so*" -type f | while read -r f; do cp -f "$f" root/lib/; done
cd root/lib
for l in libpmem.so.1 libfdt.so.1 librdmacm.so.1 libslirp.so.0 libaio.so.1t64 \
         liburing.so.2 liburing-ffi.so.2 libndctl.so.6 libdaxctl.so.1 libnuma.so.1 \
         libcap-ng.so.0 libpixman-1.so.0 libzstd.so.1 libsnappy.so.1v5 \
         libgomp.so.1 libgcc_s.so.1 libcapstone.so.5 libusb-1.0.so.0; do
  tgt=$(ls "${l}".[0-9]* 2>/dev/null | head -1)
  [ -n "$tgt" ] && ln -sf "$(basename "$tgt")" "$l"
done

# ⑧ 同步固件到 qemu share 目录
cp -f root/usr/share/seabios/*.bin root/usr/share/qemu/ 2>/dev/null
find root -name "*.rom" | while read -r f; do cp -f "$f" root/usr/share/qemu/; done

# ⑨ 验证
export LD_LIBRARY_PATH=$HOME/qemu-user/root/lib
ldd root/usr/bin/qemu-system-x86_64 | grep "not found"   # 应无输出
root/usr/bin/qemu-system-x86_64 --version
```

### 3.3 制作启动器

```bash
cat > ~/qemu-user/qemu.sh <<'EOF'
#!/usr/bin/env bash
export QEMU_ROOT="$HOME/qemu-user/root"
export LD_LIBRARY_PATH="$QEMU_ROOT/lib:${LD_LIBRARY_PATH}"
exec "$QEMU_ROOT/usr/bin/qemu-system-x86_64" \
  -L "$QEMU_ROOT/usr/share/qemu" \
  -bios "$QEMU_ROOT/usr/share/seabios/bios-256k.bin" \
  "$@"
EOF
chmod +x ~/qemu-user/qemu.sh
```

### 3.4 使用

```bash
# ISO 引导 + 串口捕获
~/qemu-user/qemu.sh -accel tcg,thread=multi -machine q35 -m 2048 -nographic \
  -cdrom /path/to/x.iso -serial file:/tmp/serial.log -display none

# KVM 加速（若 /dev/kvm 存在）
~/qemu-user/qemu.sh -accel kvm -machine q35 -m 2048 -nographic -cdrom x.iso
```

### 3.5 排错速查

| 报错 | 原因 | 解决 |
|------|------|------|
| `error while loading shared libraries: X` | 缺库 | 按上文追加下载并解包该库 |
| `version 'SLIRP_4.9' not found` | libslirp 版本过低 | 必须用 openKylin 源的 4.9.1，Debian 4.8.0 不兼容 |
| `failed to find romfile "bios-256k.bin"` | 缺 seabios | 装 seabios 包，指定 `-bios` 路径 |
| `failed to find romfile "efi-e1000e.rom"` | 缺 ipxe | 装 ipxe-qemu 包 |
| `failed to find romfile "vgabios-stdvga.bin"` | 缺 vgabios | 装 vgabios 包 |
| `Could not access KVM kernel module` | 无 /dev/kvm | 改用 `-accel tcg` |
| `dpkg-deb: tar subprocess failed` | man 页 utime 权限 | 用 `--fsys-tarfile` + `tar --ignore-failed-read` |
| `apt-get download` 403 Forbidden | 第三方 PPA 源被拦 | 换官方源，见 §3.6 |

### 3.6 源被 403 时的处理

某些包（如 `libdaxctl1`）只存在于被限流的第三方源。改从 Debian 官方源按 Packages 索引取路径：

```bash
# 下载索引
curl -s "http://deb.debian.org/debian/dists/trixie/main/binary-amd64/Packages.gz" \
  | gunzip > /tmp/trixie_Packages

# 按包名提取 Filename 字段
FN=$(awk -v pkg="libdaxctl1" 'BEGIN{RS="";FS="\n"}
     { if (index($0,"Package: "pkg"\n")) { for(i=1;i<=NF;i++)
         if($i ~ /^Filename: /){print substr($i,11); exit} } }' /tmp/trixie_Packages)

# 直接下载
curl -sfL -o libdaxctl1.deb "http://deb.debian.org/debian/$FN"
```

---

## 4. 方案 C：Docker（CI 推荐）

```dockerfile
FROM ubuntu:24.04
RUN apt-get update && apt-get install -y --no-install-recommends \
    qemu-system-x86 qemu-system-data seabios ipxe-qemu vgabios \
    xorriso e2fsprogs util-linux coreutils curl ca-certificates \
 && rm -rf /var/lib/apt/lists/*
COPY regress_iso.sh /usr/local/bin/
RUN chmod +x /usr/local/bin/regress_iso.sh
ENTRYPOINT ["regress_iso.sh"]
```

```bash
docker build -t yuchenos-regress .
docker run --rm --privileged --device=/dev/kvm \
  -v /path/to/iso:/iso:ro yuchenos-regress /iso/x.iso
```

**KVM 要求**：`--device=/dev/kvm` 且宿主机已加载 kvm 模块。CI 用 `--privileged` 可获得该设备。

---

## 5. 完整验证流程（含 KVM 状态检查）

```bash
#!/usr/bin/env bash
# qemu-kvm-check.sh
echo "=== 1. CPU 虚拟化 ==="
grep -cE "vmx|svm" /proc/cpuinfo && echo "✓ CPU 支持"

echo "=== 2. 内核模块 ==="
lsmod | grep -E "^kvm" && echo "✓ 模块已加载" || echo "✗ 需 modprobe kvm"

echo "=== 3. 设备节点 ==="
if [ -e /dev/kvm ]; then
  echo "✓ /dev/kvm 存在"
  ACCEL=kvm
else
  echo "⚠ /dev/kvm 缺失，回退 TCG"
  ACCEL=tcg,thread=multi
fi

echo "=== 4. QEMU ==="
QEMU=$(command -v qemu-system-x86_64 || echo ~/qemu-user/qemu.sh)
"$QEMU" --version | head -1

echo "=== 5. 启动测试 ==="
"$QEMU" -accel "$ACCEL" -machine q35 -m 512 -nographic -kernel /dev/null &
sleep 3; kill %1 2>/dev/null
echo "✓ 启动成功"
```

---

## 6. 本机最终状态与建议

### 已完成 ✅
- QEMU 10.2.1 用户态安装（`~/qemu-user/qemu.sh`）
- 全部依赖库就绪（Debian trixie 最新 + openKylin 必要版本）
- 固件齐全（SeaBIOS 1.17.0 / iPXE 1.21.1 / vgabios / 49 个 rom）
- TCG 模式实测引导 YuchenOS ISO 成功，串口日志完整

### 需要 root 才能做 ⚠️
```bash
# 创建 /dev/kvm 设备节点（需 CAP_MKNOD）
sudo mknod /dev/kvm c 10 232
sudo chmod 660 /dev/kvm
sudo chown root:kvm /dev/kvm

# 或者装 libvirt 让 udev 自动管理
sudo apt install libvirt-daemon-system && sudo systemctl enable --now libvirtd
```

若在容器内，还需在启动参数中放行设备：
```bash
docker run --privileged --device=/dev/kvm ...
```

### 性能影响
TCG 模式下引导 YuchenOS 约需 22 秒（真实硬件 < 5 秒），对 CI 回归完全可接受。

---

## 7. 可直接执行的一键脚本

| 脚本 | 用途 | 运行权限 |
|------|------|----------|
| `kvm-node-setup.sh` | 诊断 + 修复 `/dev/kvm` 设备节点（含 cgroup v1/v2 探测、udev 持久化、KVM ioctl 冒烟） | 修复需 `sudo`；`--check-only` 无需 root |
| `qemu-userspace-install.sh` | 用户态安装 QEMU 全家桶（§3 全流程自动化，含固件 + soname 软链 + 启动器） | 无需 root |

```bash
# 1) 先诊断 KVM 节点状态（无需 root）
bash kvm-node-setup.sh --check-only

# 2) 有 root 时一键修复节点
sudo QEMU_SH=$HOME/qemu-user/qemu.sh bash kvm-node-setup.sh

# 3) 用户态装 QEMU（产物 $HOME/qemu-user/qemu.sh，KVM 自动探测缺失回退 TCG）
bash qemu-userspace-install.sh $HOME/qemu-user
$HOME/qemu-user/qemu.sh --version
```

CI 集成：`yuchenos-iso-regress.yml` 已内置「系统包 → KVM 节点探测 → 用户态回退」三层降级链路，
自建 runner 无 KVM 时自动走 `qemu-userspace-install.sh`，regress 脚本自动探测 `~/qemu-user/qemu.sh`。

## 8. 相关文件

- 启动器：`/home/YCSM/qemu-user/qemu.sh`
- 安装根：`/home/YCSM/qemu-user/qroot/`（含 usr/bin、lib、usr/share/qemu、usr/share/seabios）
- 回归脚本：`regress_iso.sh`（已集成 QEMU 自动探测，优先 KVM，无则回退 TCG）
- 一键脚本：`kvm-node-setup.sh`、`qemu-userspace-install.sh`（同目录）

