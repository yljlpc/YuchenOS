# YuchenOS 安装器 — Phase 2 环境准备指南

> **目标**：解除 GUI 冒烟测试与真实 ISO 回归的环境阻塞  
> **前置条件**：QEMU+KVM 可用、上游 Release 发布

---

## 一、当前阻塞状态

| 阻塞项 | 影响范围 | 解除方式 | 优先级 |
|--------|----------|----------|--------|
| KVM 设备节点缺失 | QEMU 加速、GUI 实测 | Docker-in-Docker 或宿主机启用 | P0 |
| QEMU 未安装 | 引导链实测 | `apt install qemu-system-x86` | P0 |
| 无真实 ISO | 端到端验证 | 等待上游 Release | P0（外部依赖） |
| 无 X11/Wayland 显示 | Tkinter GUI 渲染 | CI runner 配置 or VNC headless 模式 | P1 |

---

## 二、本地环境准备（推荐）

### 2.1 QEMU + KVM 安装

```bash
# Ubuntu/Debian
sudo apt-get update
sudo apt-get install -y qemu-system-x86 qemu-system-data seabios ipxe-qemu vgabios \
                        libvirt-daemon-system libvirt-clients bridge-utils

# 验证 KVM
ls -la /dev/kvm && echo "KVM OK" || echo "KVM 不可用，检查 BIOS 虚拟化设置"

# 加载内核模块（如需要）
sudo modprobe kvm_intel  # Intel
sudo modprobe kvm_amd    # AMD
```

### 2.2 Docker-in-Docker 方案（CI Runner 替代）

如果无法获取宿主 KVM，使用 DiD 隔离环境：

```dockerfile
# Dockerfile.qemu-kvm
FROM ubuntu:22.04
RUN apt-get update && apt-get install -y \
    qemu-system-x86 qemu-system-data seabios ipxe-qemu vgabios \
    genisoimage xorriso e2fsprogs cpio zstd util-linux
VOLUME [/dev/kvm]
ENTRYPOINT ["/bin/bash"]
```

```bash
# 运行容器（需要 --privileged 访问 KVM）
docker run -it --privileged \
  -v /dev/kvm:/dev/kvm \
  -v $(pwd):/workspace \
  yuchenos-regress:latest bash
```

---

## 三、GUI 真机冒烟测试

### 3.1 环境要求

- **X11**: 任意 Linux desktop + X server
- **Wayland**: GNOME/KDE Plasma（需设置 `WAYLAND_DISPLAY`）
- **Python**: 标准库 tkinter（通常预装）

### 3.2 手动测试流程

```bash
# 启动安装器 GUI
python3 gui/main.py

# 预期行为：
# 1. 窗口正常渲染，字体清晰
# 2. 键盘导航可用（Tab 切换按钮，Enter 确认）
# 3. 各阶段状态机可完整走完 WELCOME → DONE
# 4. 磁盘选择弹窗显示正确盘符
```

### 3.3 Headless 自动化验证（替代方案）

如果无显示环境，用合成测试覆盖核心逻辑：

```bash
# 已有 headless 测试覆盖状态机逻辑
python3 tests/test_headless.py
python3 tests/test_partitioning.py
python3 tests/test_install_preflight.py
```

---

## 四、真实 ISO 回归

### 4.1 获取上游 Release

```bash
# GitHub Releases 页面
curl -L -O https://github.com/yljlpc/YuchenOS/releases/latest/download/yuchenos-amd64.iso
sha256sum yuchenos-amd64.iso  # 校验 hash

# 或通过 Actions artifacts
gh run download --repo yljlpc/YuchenOS --name regress-logs-PASS-<run_id>
```

### 4.2 跑完整回归

```bash
# 静态校验（无需 QEMU）
bash scripts/regress_iso.sh yuchenos-amd64.iso --no-qemu

# 完整回归（含 QEMU 引导实测）
bash scripts/regress_iso.sh yuchenos-amd64.iso
# 超时默认 120s，可通过环境变量调整
TIMEOUT_SEC=180 bash scripts/regress_iso.sh yuchenos-amd64.iso
```

### 4.3 诊断输出解读

```
# Job Summary 字段说明：
| 健康度 | 含义 |
| HEALTHY     | 系统完全正常启动 |
| DEGRADED    | 走到 multi-user.target 但持续报错 |
| BROKEN      | 卡在某个阶段（kernel panic / init 失败） |
| UNHEALTHY   | 到达用户空间但有严重日志错误 |
| UNKNOWN     | 无法解析日志 |
```

---

## 五、性能基准测试

### 5.1 测试矩阵

| 场景 | rootfs 大小 | swap 策略 | 预期耗时 |
|------|------------|-----------|---------|
| 最小安装 | 2 GB | none | < 60s |
| 标准安装 | 8 GB | auto (RAM*0.5) | < 180s |
| 大容量 | 50 GB | 4G fixed | < 600s |

### 5.2 测量脚本

```bash
#!/bin/bash
# scripts/benchmark_install.sh
set -euo pipefail

SCENARIOS=("min" "std" "large")
for sc in "${SCENARIOS[@]}"; do
    echo "=== Benchmark: $sc ==="
    time bash scripts/regress_iso.sh "build/selftest/yuchenos-selftest.iso" --no-qemu
done
```

---

## 六、解锁 Check-list

在标记 Phase 2 完成前，确认以下项目全部 PASS：

- [ ] `/dev/kvm` 存在且当前用户有读写权限
- [ ] `qemu-system-x86_64 --version` 返回有效版本
- [ ] 至少一种显示服务器可用（`echo $XDG_SESSION_TYPE` 非 empty）
- [ ] 上游 ISO 下载地址可访问（HTTP 200）
- [ ] 自检 ISO 静态回归全绿（已有）
- [ ] 真实 ISO 引导实测 PASS（待上游 Release）
- [ ] GUI 键盘导航测试通过（需人工验证）

---

## 七、风险与回退

| 风险 | 缓解 |
|------|------|
| 上游 Release 无限期延迟 | 继续用 selftest ISO 做 CI 门禁，标记为 Blocked |
| KVM 权限问题 | 用 TCG 软模拟降级（慢 3-5x，但仍可测引导链） |
| GUI 兼容性差 | 优先修复头尾阶段的状态机逻辑，GUI 渲染延后 |

---

*最后更新：2026-12-02*
