# Changelog — YuchenOS 安装器与诊断工具集

所有重要变更按日期倒序记录。格式参考 [Keep a Changelog](https://keepachangelog.com/)。

---

## [Unreleased]

### Added
- `core/shirudo.py`：Shirudo eBPF 就绪度检查器（形态 A，五档判定），诚实标注能力边界——安装介质无法自证「打补丁内核 / 签名密钥链」，需 `--confirm-patched` / `--confirm-sigkey` 显式确认才判 READY。详见 [`docs/Shirudo可行性评估.md`](./docs/Shirudo可行性评估.md)。
- `core/iso_packcheck.py`：ISO 打包侧预检（前移到 xorriso 之前），ext4 取 superblock 逻辑尺寸抓稀疏文件坑。详见 #46。
- `tests/test_iso_packcheck.py`：7 项合成自测覆盖稀疏 ext4、非 ext4 保守、CLI 退出码等场景。
- `tests/test_qemugdb.py`：7 项合成自测（synthetic gdb dump 驱动 classify_dump）。
- `scripts/qemu_gdb_probe.sh`：QEMU+GDB 薄壳真跑入口（gated，工具缺则 unavailable 不伪造）。
- `installer.py` 新增 CLI 入口：`--shirudo / --shirudo-rootfs`、`--irq-diag / --irq-path`、`--iso-packcheck / --pack-tree / --pack-media`、`--pci-vid / --pci-did / --platform`。

### Changed
- `.github/workflows/yuchenos-iso-regress.yml`：自检步从 11/18 补齐至 18/18；verdict 聚合同步更新。
- `scripts/make-selftest-iso.sh`：xorriso 前插入打包侧预检段（5a）（PCK_MEDIA_MB / PCK_SKIP 控制）。
- `README.md`：重写为项目主入口介绍（原 ci 工程物料集定位已过时）。
- `core/modaliascheck.py`：扩展 PCI / platform MODALIAS 构造器（`pci_modalias` / `platform_modalias`），CLI 加对应参数。
- `core/hardware.py`：VFS 三层护栏增强——`_block_fd_holders()` 扫 `/proc/*/fd` 归一化整盘持有者（sd*/hd*/nvme*/md*/dm-*/loop*/sr*），字符设备（urandom/null/pts）跳过不统计。
- CI pipeline：新增 `st_shirudo` / `st_packcheck` / `st_colddata` / `st_irqdiag` / `st_lsmcheck` / `st_modalias` / `st_payloadcheck` / `st_qemugdb` / `st_vfs_guard`。

### Fixed
- **payloadcheck.py** 初版 ext4 字段偏移全错（s_blocks_count 写到 @0 而非 @4；魔数 0x53EF 反了；s_log_block_size 读 2 字节误写 4 字节）——靠造真实 16MiB ext4 + 砍到 8MiB 实测核对修正。
- **hardware.py** 初版 regex fallback 到原始 dev_name，把 `/dev/urandom`、`/dev/null`、`/dev/pts/0` 等**字符设备**当成「整盘」记入 fd_holder_pids —— 修为只统计认识的整块设备族，不认识直接跳过。
- **qemugdb.py** QEMU `-s` 等价 `-gdb tcp::1234`（**两个**冒号），初版误写三冒号 `tcp:::1234` 连不上。
- **regress_iso.sh** 截断段权威判定换成 `core.payloadcheck`（debugfs 仅作佐证 fallback）。
- GH Actions 表达式陷阱：push 事件下 `inputs.*` 全 null 但 `null != ''` 为 True —— 拿 inputs 分支判断必须叠 `github.event_name=='workflow_dispatch'`。

---

## v0.9.0 — 2026-11-30（集成测试里程碑）

### Added
- `core/bootdiag.py`：启动阶段诊断器，健康度五档（HEALTHY / **DEGRADED** / BROKEN / UNHEALTHY / UNKNOWN）。DEGRADED 专治「走到 multi-user.target 但持续报错」的坏 ISO。STAGE_RULES["x86"]（基线 amd64+GRUB2+SeaBIOS）/ ["l4t"]（Jetson/aarch64，多 PSCROM/BL31-OP-TEE 两级），两条链路不可混用。每条结论指回日志行号。
- `core/peripheral.py`：外设四级风险体检（ok / low / medium / high），读 `/sys/bus/usb/devices` 不调 pyusb。VID:PID 相同 ≠ 协议相同；通用芯片 ID（Winbond/WCH/Linux gadget）标注「需核对序列号」。
- `core/peripheral_db.py`：内置外设协议设备库（93 条精选）。
- `core/lsmcheck.py`：LSM 安全配置静态检查（EXCLUSIVE={selinux,apparmor,smack} / NON_MUTABLE={capability,ima,evm} / MUTABLE 其余）。`lsm=` 是完整白名单非追加；EXCLUSIVE 多个给只有第一个生效；`permissive=1` 是陷阱。
- `core/colddata.py`：rootfs 冷数据探测（agedu 风格），判冷双条件（尺寸≥门槛 AND 最后活跃>N 天）。noatime 退化 mtime 并标注。受保护目录标红不计可回收。**只读不删**，不因有候选返回非 0。
- `core/irqdiag.py`：中断系统诊断（/proc/interrupts 两次快照 delta），饱和必须两次快照差。只读契约 + CLI。
- `core/payloadcheck.py`：ISO 载荷截断校验器（零依赖 struct 解析 ext4 superblock），三档 HEALTHY / BENIGN_TRUNCATION / FATAL_TRUNCATION。
- `core/qemugdb.py`：QEMU+GDB 早停抓栈辅助（gdbstub 参数 / batch 命令 / dump 归类 CAPTURED / NO_SYMBOLS / NO_DATA）。能力边界诚实声明：无同构建 vmlinux 时 bt 只有裸地址。
- `core/modaliascheck.py`：驱动自动加载链路检查器（MODALIAS → alias → .ko → blacklist → udev 规则）。判定 OK / BUILTIN_OK / MODULE_MISSING / BLACKLISTED / NO_ALIAS_MATCH。blacklist 只拦 alias 触发自动加载，直接 modprobe 不受影响。
- `core/timingdiag.py` + `core/perfanalyze.py`：时间子系统与 CPU 消耗分析。
- `core/wayland.py`：Wayland 就绪度 + musl 阻塞点探测。
- `core/libcabi.py`：glibc ABI 地板检查器。
- `installer-vm/`：live/VM 场景脚本（含 trace-probe 注入）。

### Fixed
- `partitioning._guard()` 漏掉 `is_in_use` 判断——真实安全漏洞，补齐。
- `wizard.execute()` 里护栏复检必须区分 preview/write：否则在探测不到真实盘的环境（live ISO / 合成盘 / 单测）下预览命令生成不出。
- `core/peripheral.py` 空结果缓存 bug：CI runner 上必挂，修复。
- CI 自检 step 缺 `working-directory: repo`（checkout 用了 path: repo，代码落在 workspace/repo/），修掉连续三次红灯。
- `systemd` 彩色输出用 ANSI 序列插断字符串（`Reached target \e[0;1;39mmulti-user.target\e[0m`），裸 grep 匹配不到——any matcher 必须先做 ANSI 归一化。
- 回归 TARGET 要拆两级（sysinit / user）——合成一个会被 `paths.target`（极早期就打到）命中，掩盖「连 basic.target 都没到」。

### Documentation
- `docs/ARCHITECTURE.md`：架构总览文档（安装流程 + GUI + 对比分析 + 链路图）。
- `docs/启动阶段诊断指南.md`
- `docs/外设协议逆向指南.md`
- `docs/Actions启用指南.md`（已归档，现为历史引用）
- `docs/推送卡.md`
- `docs/Actions执行卡.md`
- `docs/KVM-QEMU安装指南.md`
- `docs/CI_CD集成指南.md`
- `CONTRIBUTING.md`：贡献者指南（零依赖铁律、CI 同步契约、commit message 规范、PR 自查清单、踩坑速查表）。

---

## v0.8.0 — 2026-11-29（初始里程碑）

### Added
- `gui/main.py`：Tkinter GUI（10 阶段状态机）。
- `installer.py`：CLI / 无头驱动，支持 dry-run 全路径走通。
- `real_install.py`：真写执行器（预检 + 双确认 + 默认 dry-run）。
- `scripts/regress_iso.sh`：ISO 回归主脚本（载荷声明大小 vs 实际可读大小 + ext4 空闲区判定 + 引导链 + 可选 QEMU 实测）。
- `scripts/make-selftest-iso.sh`：现场生成自检 ISO（CI 模式用，不入库二进制）。
- `core/wizard.py`：10 阶段状态机 WELCOME→LANGUAGE→KEYMAP→DISK→MIRROR→USER→ADVANCED→PERIPHERAL→INSTALL→DONE。
- `core/partitioning.py`：分区计划生成（parted GPT + wipe/hbsplit/custom 布局）。
- `core/install.py`：复制安装（mkfs + rsync + grub-install + chroot）+ LSM preflight。
- `core/hardware.py`：磁盘探测 + 安全护栏（系统盘/Ventoy/活动挂载禁用写入）。
- `docs/真写执行卡.md`、`docs/推送卡.md`
- `tests/test_headless.py`：无头自测套件（非 pytest，直接 python3 跑）。

### Note
- 本版本为原型里程碑，尚未接入 CI 自动化。后续迭代持续补诊断器与测试覆盖率。
