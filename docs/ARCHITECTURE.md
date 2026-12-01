# YuchenOS 安装器与诊断工具集 — 架构文档

> **当前版本**：v0.9.0（集成测试里程碑）
> **维护者**：YuchenOS Installer Team
> **更新日期**：2026-12-01

---

## 一、项目定位

参照 openKylin YuchenOS 图形安装器，实现完整 10 阶段状态机：
```
WELCOME → LANGUAGE → KEYMAP → DISK → MIRROR → USER → ADVANCED
        → PERIPHERAL → INSTALL → DONE
```

核心能力：GPT/EFI 分区、ext4/btrfs、auto-swap 按真实容量缩放、home 分离、
wipe/hbsplit/custom 布局、复制安装（mkfs+rsync+grub-install+chroot）。

**重要纪律**：**所有 core 模块零依赖**（纯 Python 标准库 os/re/struct/fnmatch/json/argparse/dataclasses/shutil），
安装介质常年缺 pyusb/debugfs/genisoimage 等包，禁止 import 非标准库或调外部工具。

---

## 二、整体架构

```
┌─────────────────────────────────────────────────────────────────────┐
│  YuchenOS Live ISO                                                  │
│  GRUB2 bzImage → initramfs (zstd cpio)                             │
│         ↓                                                           │
│  init.d/ 脚本链（live-boot 协议）                                   │
│  root=live:/yuchen/rootfs.img rdinit=/init                          │
│         ↓                                                           │
│  进入桌面环境 (graphical.target)                                    │
│         ↓                                                           │
│  启动 yuchenos-installer GUI                                       │
│         ↓                                                           │
│  [10 阶段向导]                                                      │
│         ↓                                                           │
│  ┌────────────────────────────────────────────────────────┐        │
│  │ 分区计划: parted wipe sda → EFI(512M) + root(ext4)       │        │
│  │ 复制 rootfs: rsync /yuchen/rootfs.img/ → /mnt/install/   │        │
│  │ 引导器: grub-install --efi-directory=/mnt/efi            │        │
│  │ 配置: useradd + systemctl set-default graphical.target    │        │
│  └────────────────────────────────────────────────────────┘        │
│         ↓                                                           │
│  [DONE 页] 提示重启                                                 │
│         ↓                                                           │
│  重启 → 从目标盘引导 → YuchenOS 桌面                                  │
└─────────────────────────────────────────────────────────────────────┘
```

---

## 三、核心模块详解

### 3.1 安装器本体

| 模块 | 职责 | CLI 入口 |
|------|------|---------|
| `core/wizard.py` | 10 阶段状态机（含 PERIPHERAL 新阶段） | `installer.py` 内驱动 |
| `core/hardware.py` | 磁盘探测 + VFS 三层护栏（系统盘/Ventoy/活动挂载/fd持有） | `--disk <name>` |
| `core/partitioning.py` | 分区计划生成（parted GPT + wipe/hbsplit/custom） | 内嵌于 wizard |
| `core/install.py` | 复制安装 + LSM preflight 安全降级检查 | 内嵌于 wizard |
| `gui/main.py` | Tkinter GUI（渲染 10 阶段页面） | `python3 gui/main.py` |
| `real_install.py` | 真写执行器（预检 + 双确认 + 默认 dry-run） | `--allow-write` |

**关键设计决策**：
- `execute()` 里护栏复检必须区分 preview/write —— 否则在 live ISO 环境下预览命令生成不出
- VFS 三层是 `is_in_use` 的完整证据（路径引用层 + 打开实例层 + 挂载点层）

### 3.2 诊断工具集（全部零依赖）

| 模块 | 回答什么问题 | 健康度 |
|------|-------------|--------|
| `core/bootdiag.py` | 「回滚到哪个阶段失败？属于哪类失败？」 | HEALTHY / DEGRADED / BROKEN / UNHEALTHY / UNKNOWN |
| `core/payloadcheck.py` | 「ISO 载荷是否被截断？落在空闲区还是已分配数据？」 | HEALTHY / BENIGN_TRUNCATION / FATAL_TRUNCATION |
| `core/irqdiag.py` | 「中断系统是否饱和？」（两次快照 delta） | HEALTHY / DEGRADED / BROKEN / UNKNOWN |
| `core/peripheral.py` | 「外设协议内核认不认得？风险几级？」 | ok / low / medium / high |
| `core/modaliascheck.py` | 「认得之后驱动能否被 udev 自动加载？」 | OK / BUILTIN_OK / MODULE_MISSING / BLACKLISTED / NO_ALIAS_MATCH |
| `core/lsmcheck.py` | 「lsm= 参数配置是否正确？有无 permissive=1 陷阱？」 | 返回报告不下 verdict |
| `core/colddata.py` | 「哪些冷文件可以归档观察？」（agedu 风格） | 只读建议不阻断 |
| `core/qemugdb.py` | 「内核 panic 时崩溃点在哪条指令？」 | CAPTURED / NO_SYMBOLS / NO_DATA |
| `core/shirudo.py` | 「Shirudo eBPF 平台是否就绪？」（形态 A 检查器） | NOT_SHIPPED / NO_TPM / NO_PATCHED_KERNEL / PARTIAL / READY |

**反误判纪律**（全量模块共享）：
- OOM_KILL vs 服务层 "Memory cgroup limit reached" —— 后者不触发内核 OOM 规则
- FORK_FAIL vs oom-kill:constraint= —— 区分软告警
- blacklist 只拦 alias 触发的自动加载，直接 modprobe 不受影响
- ext4 魔数不符直接返回 None（不解析随机字节当 ext4）

### 3.3 安装介质上的自检流程

```bash
# 单模块自测（合成输入，不依赖硬件）
python3 tests/test_<module>.py

# 全链路 headless（模拟完整安装流程）
python3 tests/test_headless.py

# ISO 回归（静态为主；需要真实 ISO 时才跑 QEMU）
bash scripts/regress_iso.sh <iso-path> [--no-qemu]
```

---

## 四、CI 与验证

### 4.1 GitHub Actions 工作流

- 文件：`.github/workflows/yuchenos-iso-regress.yml`
- 触发：push 命中 `scripts/** core/** gui/** tests/** .github/workflows/**`
- 模式：
  - **自检模式**（无 `iso_url`）：现场生成 selftest ISO，跑 18 项合成自测 + 静态校验
  - **真实模式**（有 `iso_url`）：下载 ISO + SHA256 校验 + regress_iso.sh + QEMU 实测引导
- Job Summary：汇总健康度 + 失败分类 + 调度分析 + 串口日志尾部

### 4.2 自检步矩阵（18/18 全覆盖）

| Step ID | 测试文件 | 覆盖模块 |
|---------|---------|---------|
| st_headless | test_headless.py | wizard/hardware/partitioning/install |
| st_peripheral | test_peripheral.py | peripheral/peripheral_db |
| st_bootdiag | test_bootdiag.py | bootdiag |
| st_traceanalyze | test_traceanalyze.py | traceanalyze |
| st_libcabi | test_libcabi.py | libcabi |
| st_wayland | test_wayland.py | wayland |
| st_preflight | test_install_preflight.py | install preflight |
| st_perfanalyze | test_perfanalyze.py | perfanalyze |
| st_timingdiag | test_timingdiag.py | timingdiag |
| st_shirudo | test_shirudo.py | shirudo |
| **st_packcheck** | test_iso_packcheck.py | iso_packcheck |
| st_colddata | test_colddata.py | colddata |
| st_irqdiag | test_irqdiag.py | irqdiag |
| st_lsmcheck | test_lsmcheck.py | lsmcheck |
| st_modalias | test_modaliascheck.py | modaliascheck |
| st_payloadcheck | test_payloadcheck.py | payloadcheck |
| st_qemugdb | test_qemugdb.py | qemugdb |
| st_vfs_guard | test_vfs_guard.py | hardware VFS guard |

### 4.3 推送约束（MEMORY 约定 #5）

推 `.github/workflows/` 用 SSH（本机 systemd-ssh-proxy 权限异常）：
```bash
GIT_SSH_COMMAND="ssh -F /dev/null -o StrictHostKeyChecking=accept-new \
  -o IdentitiesOnly=yes -i ~/.ssh/id_ed25519 -o ConnectTimeout=20" \
  git push origin main
```

---

## 五、踩坑历史（教训沉淀）

| 现象 | 根因 | 修复 commit |
|------|------|------------|
| payloadcheck 初版 ext4 字段偏移全错 | s_blocks_count 写到 offset 0 而非 @4；魔数写成 0x53EF 而非 0xEF53 | 靠造真实 16MiB ext4 + 砍到 8MiB 实测核对 |
| qemugdb 连不上 gdbstub | QEMU `-s` = `-gdb tcp::1234`（两个冒号），初版误写三冒号 | `core/qemugdb.py` docstring 已注明 |
| hardware.py regex 把 /dev/urandom 当整盘 | fallback 到原始 dev_name，没区分字符/块设备 | 修为：只统计 sd*/hd*/nvme*/md*/dm-*/loop*/sr* 族 |
| GH Actions `inputs.*` 在 push 时为 null 但 `null != ''` 为 True | 表达式求值陷阱 | 拿 inputs 分支判断必须叠 `github.event_name=='workflow_dispatch'` |
| systemd 彩色输出裸 grep 匹配不到 | ANSI 序列插断字符串 | 先做 ANSI 归一化 |
| CI continue-on-error 下 conclusion=success 掩盖真实失败 | `conclusion` 字段语义陷阱 | 用 `steps.x.outcome` 判断 |
| checkout `path: repo` 后脚本路径错位 | 代码落在 workspace/repo/ 子目录 | 所有跑仓库内脚本的 step 加 `working-directory: repo` |

---

## 六、未来方向

- [ ] 真实 YuchenOS ISO 产物出来后跑「真实模式」回归（含 QEMU 实测引导）
- [ ] 安装器 GUI 真机冒烟（目前只做 headless，未走过键盘导航）
- [ ] aarch64/L4T 变体：在 `STAGE_RULES["l4t"]` 基础上补实测标记
- [ ] LUKS 加密盘支持（当前局限之一）
- [ ] 网络镜像下载功能（当前局限之二）

---

*文档版本：v2.0 · 更新日期：2026-12-01*
