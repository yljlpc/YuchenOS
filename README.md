# YuchenOS 安装器与诊断工具集

参照 openKylin YuchenOS 图形安装器（[源仓](https://github.com/yljlpc/YuchenOS)），实现完整 10 阶段状态机
`WELCOME→LANGUAGE→KEYMAP→DISK→MIRROR→USER→ADVANCED→PERIPHERAL→INSTALL→DONE`，并在核心安装路径之外沉淀了一整套**零依赖的故障诊断器**——
全部只用 Python 标准库（os/re/struct/fnmatch/json/argparse/dataclasses/shutil），安装介质常年缺包也能跑。

仓库分两大块：
- **安装器本体**：`core/`、`gui/main.py`、`real_install.py`、`installer.py`
- **诊断工具集**：`core/bootdiag.py` / `irqdiag.py` / `payloadcheck.py` / `shirudo.py` / `modaliascheck.py` / `lsmcheck.py` / `colddata.py` / `qemugdb.py` / `hardware.py`（VFS 三层护栏）+ 配套合成自测

## 快速开始

```bash
# 本地自测（无头，不依赖真实硬件）
python3 tests/test_headless.py                # 全链路 headless 冒烟
python3 tests/test_iso_packcheck.py           # ISO 打包侧预检（7.4.0-rc4 根因验证）
python3 tests/test_shirudo.py                 # Shirudo eBPF 就绪度检查器
python3 -m core.payloadcheck <rootfs.img> <声明大小> --shell

# 打自检 ISO（CI 模式用，不入库二进制）
bash scripts/make-selftest-iso.sh build/selftest

# 跑回归（静态校验为主；--no-qemu 跳过 QEMU 实测）
bash scripts/regress_iso.sh build/selftest/yuchenos-selftest.iso --no-qeu

# 通过 Makefile（见 Makefile.help）
make syntax      # 校验所有脚本与 YAML 语法
make clean       # 清理回归临时日志
```

详见 [`docs/ARCHITECTURE.md`](./docs/ARCHITECTURE.md)。

## 目录结构

```
yuchenos-installer/
├── core/                        # 核心模块（全部零依赖）
│   ├── hardware.py              # 磁盘探测 + VFS 三层护栏（系统盘/Ventoy/活动挂载/fd持有）
│   ├── partitioning.py          # 分区计划生成（GPT/EFI、ext4/btrfs、auto-swap）
│   ├── install.py               # 安装计划 + LSM preflight 安全降级检查
│   ├── wizard.py                # 10 阶段状态机
│   ├── peripheral.py            # 外设四级风险体检（读 /sys，不调 pyusb）
│   ├── modaliascheck.py         # 驱动自动加载链路（USB/PCI/platform MODALIAS 构造 + 通配命中）
│   ├── bootdiag.py              # 启动阶段诊断器（健康度五档，DEGRADED 专治「看起来绿其实烂」）
│   ├── irqdiag.py               # 中断系统诊断（/proc/interrupts 两次快照 delta）
│   ├── payloadcheck.py          # ISO 载荷截断校验（ext4 superblock struct 解析 + 四坐标）
│   ├── qemugdb.py               # QEMU+GDB 早停抓栈辅助（gdbstub 参数 / dump 归类）
│   ├── lsmcheck.py              # LSM 安全配置检查（EXCLUSIVE/NON_MUTABLE）
│   ├── colddata.py              # rootfs 冷数据探测（agedu 风格，只读不删）
│   └── shirudo.py               # Shirudo eBPF 就绪度检查器（形态A，诚实能力边界）
├── gui/main.py                  # Tkinter 图形界面
├── installer.py                 # CLI / 无头驱动（--peripherals --shirudo --iso-packcheck …）
├── real_install.py              # 真写执行器（默认 dry-run，有设备节点确认才落盘）
├── scripts/
│   ├── regress_iso.sh           # ISO 回归主脚本（载荷 + 引导链 + ext4 + 可选 QEMU 实测）
│   └── make-selftest-iso.sh     # 现场生成自检 ISO（CI 用，不入库二进制）
├── tests/test_*.py              # 各模块合成自测（直接 python3 跑，非 pytest）
├── docs/                        # 架构 / 评估 / 迁移指南 / 诊断手册
├── .github/workflows/           # GitHub Actions：ISO 回归测试（含 18 项自检）
├── LICENSE                      # MIT License
├── Makefile                     # 本地快捷入口
└── Jenkinsfile                  # Jenkins Declarative Pipeline（同逻辑，另起一套触发体系）
```

## 多平台 CI 物料（来自 ci 分支收敛）

以下文件由 ci 分支捞回并纳入 `main`，与 GitHub Actions 等价落地为不同触发体系：

| 平台 | 配置文件 | 说明 |
|------|---------|------|
| GitHub Actions | `.github/workflows/yuchenos-iso-regress.yml` | 已启用，push 命中 paths 自动触发 |
| GitLab CI | `.gitlab-ci.yml` | 需手动接入，触发方式见内联注释 |
| Jenkins | `Jenkinsfile` | 参数化 pipeline，需 Jenkins server |
| Docker | `Dockerfile.regress` | `docker run --privileged --device=/dev/kvm` 一键回归 |
| Makefile | `Makefile` | 本地 `syntax/check-kvm/install-qemu/regress` 快捷入口 |

详细集成方式见 [`docs/CI_CD集成指南.md`](./docs/CI_CD集成指南.md)。

## CI 使用

**GitHub Actions**：push 到 `main`/`ci`，当路径命中 `scripts/** core/** gui/** tests/** .github/workflows/**` 时自动触发。
- 无 `iso_url` → 现场生成自检 ISO（18 项合成自测全过即 PASS）
- 有 `iso_url` → 下载 + SHA256 校验 → 跑 `regress_iso.sh` → 带 QEMU 引导实测
- Job Summary 汇总健康度 / 失败分类 / 调度分析；FAIL 自动标红

**推送约束**（MEMORY 约定）：推 `.github/workflows/` 走 SSH（本机 `/etc/ssh` 权限异常），详见 [`docs/推送卡.md`](./docs/推送卡.md)。

## 关键设计纪律

1. **全模块零依赖** —— 安装介质常年缺 pyusb/debugfs/genisoimage 等包，禁止 import 非标准库或调外部工具；DIY 解析 /sys / /proc / struct 字段即可覆盖大部分场景。
2. **引导完成 ≠ 系统健康** —— `bootdiag.py` 的五档健康度专门识别「走到 multi-user.target 但持续报错」的坏 ISO。
3. **自检覆盖 == 测试文件数量** —— 18 个 `tests/test_*.py` 全部在 CI 自检步跑齐，每新增文件必须同步补 CI step。
4. **ci 分支已收敛** —— 原 ci 分支包含 12 个 main 缺失的工程物料（README / LICENSE / Makefile / CI CD 文档 / 诊断报告等），已全部捞回 main 并删除 `origin/ci` 远端引用。详情见 [`docs/Actions启用指南.md`](./docs/Actions启用指南.md)。

## 待办 & 下一步

- [ ] 真实 YuchenOS ISO 产物出来后跑「真实模式」回归（含 QEMU 实测引导）
- [ ] 安装器 GUI 真机冒烟（目前只做 headless，未走过键盘导航）
- [ ] `docs/workflows/README.md` 归档为历史记录（原描述 workflow 不在 `.github/` 的原因已失效）
- [ ] aarch64/L4T 变体：在 `STAGE_RULES["l4t"]` 基础上补实测标记

## 生产部署

### 环境要求

| 组件 | 最低版本 | 说明 |
|------|---------|------|
| Python | 3.8+ | 仅标准库，零外部依赖 |
| Linux 内核 | 4.4+ | 需要 /sys/block、/proc/mounts、/proc/interrupts |
| parted | 任意 | 分区操作需要（安装介质通常预装） |
| rsync | 任意 | 根文件系统复制（同上） |
| grub-install | 任意 | EFI/BIOS 引导写入 |

### 已知限制

1. **GUI 仅支持 X11/Wayland** —— 无头服务器需先用 `tests/test_headless.py` headless 模式验证。
2. **QEMU 实测需要 KVM** —— GitHub Actions ubuntu-latest 默认有，自建 runner 可能缺失；已提供 userspace fallback。
3. **aarch64/L4T 变体尚未完成** —— `STAGE_RULES["l4t"]` 定义了 Jetson 启动规则，但缺少实测验证。
4. **Shirudo eBPF 就绪度检查** —— 需要打补丁内核 + TPM 2.0 + 签名密钥链，安装介质上无法自证全部条件。

### 阻塞项追踪

当前生产化 Roadmap 的完整风险缓解与成功指标见 [`docs/ROADMAP.md`](./docs/ROADMAP.md)。主要阻塞项：

- **QEMU/KVM 环境**：需要外部基础设施审批或 Docker-in-Docker 方案
- **上游 Release**：等待官方 YuchenOS ISO 产物发布
- **GUI 真机冒烟**：需要 X11/Wayland 显示环境

### 快速验证清单

```bash
# 1. 语法检查
make syntax

# 2. 全量自测（秒级）
python3 tests/test_headless.py
python3 tests/test_bootdiag.py
python3 tests/test_shirudo.py

# 3. 生成自检 ISO
bash scripts/make-selftest-iso.sh build/selftest

# 4. 静态回归（无需 QEMU）
bash scripts/regress_iso.sh build/selftest/yuchenos-selftest.iso --no-qemu
```

## 图标系统（雨晨图标设计规范）

所有软件图标遵循 **MIUI/HyperOS 渐变圆角方形** 风格，规范见 [`docs/ICON_SPEC.md`](./docs/ICON_SPEC.md)。

### 生成新图标

```bash
# 方式一：自动从 Lucide 获取路径数据（推荐）
python3 scripts/gen_icons.py --name calendar --auto --palette advanced

# 方式二：快捷脚本
./scripts/icon-gen.sh calendar advanced

# 查看可用配色方案
python3 scripts/gen_icons.py --list-palettes

# 自定义输出目录
python3 scripts/gen_icons.py --name printer --paths '<path d="..." />' --output ./my_icons/
```

### 现有图标清单

| 名称 | 配色 | 用途 |
|------|------|------|
| welcome | 珊瑚红→深红 | 欢迎页 |
| language | 青绿→深青 | 语言选择 |
| keyboard | 紫罗兰→深紫 | 键盘布局 |
| disk | 粉红→玫红 | 磁盘分区 |
| mirror | 天蓝→青色 | 软件源 |
| user | 粉橘→金黄 | 用户设置 |
| advanced | 淡紫→粉紫 | 高级选项 |
| peripheral | 薄荷绿→浅青 | 设备体检 |
| install | 暖杏→桃色 | 安装执行 |
| done | 翠绿→亮绿 | 完成状态 |
| arrow-left | 银灰→深蓝 | 返回 |
| arrow-right | 紫罗兰→深紫 | 前进 |

自动生成图标保存在 `gui/icons/ui_style/*.svg`。
