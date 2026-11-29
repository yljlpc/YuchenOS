#!/usr/bin/env bash
# ============================================================================
# kvm-node-setup.sh — KVM 设备节点 /dev/kvm 一键配置脚本（需 root 运行）
#
# 适用场景：
#   内核模块 kvm/kvm_intel(或 kvm_amd) 已加载，CPU 支持 vmx/svm，
#   但 /dev/kvm 设备节点缺失（容器内常见：mknod 被 cgroup devices 管控拦截）。
#
# 用法：
#   sudo bash kvm-node-setup.sh            # 自动诊断 + 修复
#   bash kvm-node-setup.sh --check-only    # 只诊断不修复（无需 root）
#   QEMU_SH=/path/to/qemu.sh sudo bash kvm-node-setup.sh   # 修复后顺带跑 QEMU 冒烟
#
# 退出码：
#   0 = KVM 可用（或已修复）
#   1 = 修复失败（给出原因与后续建议）
#   2 = 仅诊断模式
# ============================================================================
set -u

CHECK_ONLY=0
[[ "${1:-}" == "--check-only" ]] && CHECK_ONLY=1
QEMU_SH="${QEMU_SH:-$HOME/qemu-user/qemu.sh}"

say() { printf '%s\n' "$*"; }
ok()  { printf '  [OK]  %s\n' "$*"; }
warn(){ printf '  [!!]  %s\n' "$*"; }
fail(){ printf '  [XX]  %s\n' "$*"; }

# ---------- 1. CPU 硬件虚拟化 ----------
say "=== 1) CPU 硬件虚拟化 ==="
VIRT_FLAG=$(grep -m1 -oE 'vmx|svm' /proc/cpuinfo || true)
if [[ -n "$VIRT_FLAG" ]]; then
  ok "CPU 支持硬件虚拟化 ($VIRT_FLAG)"
else
  fail "CPU 不支持 vmx/svm — KVM 无意义，可跳过本脚本（用 TCG）"
  exit 2
fi

# ---------- 2. 内核模块 ----------
say "=== 2) 内核模块 ==="
MOD_OK=0
for m in kvm; do
  if lsmod 2>/dev/null | grep -q "^$m "; then ok "模块 $m 已加载"; MOD_OK=1; fi
done
if [[ $MOD_OK -eq 0 && $CHECK_ONLY -eq 0 ]]; then
  warn "kvm 模块未加载，尝试 modprobe ..."
  if modprobe kvm 2>/dev/null; then ok "modprobe kvm 成功"; MOD_OK=1; fi
fi
if [[ $MOD_OK -eq 1 ]]; then
  # 选厂商模块
  if [[ "$VIRT_FLAG" == "vmx" ]]; then VENDOR=kvm_intel; else VENDOR=kvm_amd; fi
  lsmod 2>/dev/null | grep -q "^$VENDOR " && ok "厂商模块 $VENDOR 已加载" \
    || warn "厂商模块 $VENDOR 未加载（kvm 已加载则通常仍可用）"
fi

# ---------- 3. 设备节点现状 ----------
say "=== 3) /dev/kvm 设备节点 ==="
KVM_MINOR=$(awk '$2=="kvm"{print $1}' /proc/misc)
if [[ -z "$KVM_MINOR" ]]; then
  fail "内核无 kvm misc 设备 — 模块未加载，无法创建节点"
  [[ $CHECK_ONLY -eq 1 ]] && exit 2
  exit 1
fi
ok "kvm misc 设备 minor=$KVM_MINOR (major=10)"

if [[ -e /dev/kvm ]]; then
  ok "/dev/kvm 已存在"
  if [[ $CHECK_ONLY -eq 1 ]]; then say "  --check-only 模式：/dev/kvm 已就绪，退出"; exit 2; fi
  # 功能冒烟
  if python3 - <<'PY'
import os, fcntl, sys
try:
    fd = os.open("/dev/kvm", os.O_RDWR)
    v = fcntl.ioctl(fd, 0xAE00, 0)          # KVM_GET_API_VERSION
    print(f"  [OK]  KVM API version = {v}（期望 >= 12）")
    os.close(fd)
    sys.exit(0 if v >= 12 else 1)
except Exception as e:
    print(f"  [XX]  打开 /dev/kvm 失败: {e}")
    sys.exit(1)
PY
  then
    ok "KVM 可用"
  else
    fail "KVM ioctl 验证失败（节点在但不可用，多半是 cgroup devices 拦截）"
    exit 1
  fi
else
  say "  --- 诊断 mknod 可行性 ---"
  # 容器 cgroup devices 白名单检查（v1）
  DEV_LIST=""
  if [[ -r /sys/fs/cgroup/devices/devices.list ]]; then
    DEV_LIST="/sys/fs/cgroup/devices/devices.list"
  elif ls /sys/fs/cgroup/dev.list.* >/dev/null 2>&1; then
    DEV_LIST=$(ls /sys/fs/cgroup/dev.list.* 2>/dev/null | head -1)
  fi
  if [[ -n "$DEV_LIST" ]]; then
    if grep -qE '^c 10 '"$KVM_MINOR"' ' "$DEV_LIST" 2>/dev/null \
       || grep -qE '^c 10 \*' "$DEV_LIST" 2>/dev/null \
       || grep -qE '^c \* \*' "$DEV_LIST" 2>/dev/null; then
      ok "cgroup devices 白名单允许创建 c 10:$KVM_MINOR"
    else
      warn "cgroup devices 白名单未放行 c 10:$KVM_MINOR — 容器需 --device=/dev/kvm 或 --privileged 启动"
      warn "（即使 mknod 成功，open 仍可能失败）"
    fi
  fi
  if mount | grep -q 'cgroup2 on /sys/fs/cgroup'; then
    say "  cgroup v2 环境（无 devices 白名单，mknod 取决于 CAP_MKNOD + 容器 --device）"
  fi

  if [[ $CHECK_ONLY -eq 1 ]]; then
    fail "--check-only 模式：/dev/kvm 缺失，未执行修复"
    exit 2
  fi

  # ---------- 4. 实际修复 ----------
  say "=== 4) 创建 /dev/kvm（需 root）==="
  if [[ $EUID -ne 0 ]]; then
    fail "创建节点需要 root。请用:  sudo bash $0"
    exit 1
  fi
  if mknod /dev/kvm c 10 "$KVM_MINOR" 2>/dev/null; then
    chmod 660 /dev/kvm
    if getent group kvm >/dev/null 2>&1; then
      chown root:kvm /dev/kvm
    else
      chown root:root /dev/kvm
      warn "无 kvm 组，节点属主设为 root:root（普通用户需 root 运行 QEMU，或 chmod 666）"
    fi
    ok "mknod /dev/kvm c 10 $KVM_MINOR 成功"
  else
    fail "mknod 失败 — 容器 cgroup 管控或 CAP_MKNOD 缺失"
    say "  后续建议："
    say "  a) 宿主机侧：docker run 加 --device=/dev/kvm 或 --privileged"
    say "  b) 宿主机确认: ls -la /dev/kvm （宿主机有则挂载进容器即可）"
    say "  c) 无法放行设备则回退 TCG：QEMU_ACCEL=tcg,thread=multi"
    exit 1
  fi

  # ---------- 5. 持久化 ----------
  say "=== 5) 持久化 udev 规则（可选）==="
  if command -v udevadm >/dev/null 2>&1; then
    cat > /usr/lib/udev/rules.d/99-kvm-node.rules <<'RULES'
KERNEL=="kvm", GROUP="kvm", MODE="0660", OPTIONS+="static_node=kvm"
RULES
    udevadm control --reload-rules 2>/dev/null || true
    ok "udev 规则已写入 /usr/lib/udev/rules.d/99-kvm-node.rules"
  else
    warn "无 udevadm（容器内常见），跳过持久化 — 每次容器重建需重跑本脚本"
  fi

  # ---------- 6. 功能冒烟 ----------
  say "=== 6) 功能冒烟 ==="
  if python3 - <<'PY'
import os, fcntl, sys
try:
    fd = os.open("/dev/kvm", os.O_RDWR)
    v = fcntl.ioctl(fd, 0xAE00, 0)
    print(f"  [OK]  KVM API version = {v}（期望 >= 12）")
    os.close(fd)
    sys.exit(0 if v >= 12 else 1)
except Exception as e:
    print(f"  [XX]  打开 /dev/kvm 失败: {e}")
    sys.exit(1)
PY
  then
    ok "KVM 可用"
    if [[ -x "$QEMU_SH" ]]; then
      say "=== 7) QEMU -accel kvm 冒烟 ==="
      if "$QEMU_SH" -accel kvm -machine q35 -m 512 -nographic -kernel /dev/null 2>/dev/null; then
        ok "QEMU KVM 加速启动成功"
      else
        warn "QEMU -accel kvm 失败，请回退: -accel tcg,thread=multi"
      fi
    fi
    exit 0
  else
    fail "KVM ioctl 验证失败 — 节点已建但不可用（多半是 cgroup devices 拦截）"
    exit 1
  fi
fi
