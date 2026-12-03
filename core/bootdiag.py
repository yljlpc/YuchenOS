"""core/bootdiag.py —— 启动阶段诊断器

把「串口日志显示 FAILED」翻译成「卡在第 N 阶段、属于哪一类失败、该查什么」。

设计原则
--------
1. **零依赖**：只用标准库。安装介质（live ISO）环境里没有 pip、没有 pyusb，
   任何体检/诊断功能都不能给安装器增加依赖。
2. **证据链**：每条结论必须能指回原始日志的行号与内容。不做无源推断——
   没有证据支撑的猜测比不给结论更糟。
3. **阶段可插拔**：阶段由「标记规则表」定义。新增平台变体（例如 aarch64/L4T
   的 BootROM→MB1→MB2→UEFI 链路）只需追加规则表，不必改诊断逻辑。
4. **区分失败性质**：
   - 等条件（waiting）—— 进程在等某个东西（设备就绪、依赖满足）
   - 抢不到 CPU（starvation）—— 进程该跑但拿不到时间片
   - 硬失败（hard failure）—— panic / I/O error / 介质越界
   - 软告警（soft）—— **内核 WARN 告警：没有中断启动，但明确报告了缺陷**
   - 无进展（no progress）—— 日志不再推进，需要更深的追踪手段

关于软告警为什么必须单列
------------------------
第 24 章的核心观察是：「WARN 保留了告警位置与调用栈，解码它还需要匹配的构建对象。」

内核 `WARN_ON()` 打出的告警长这样：

    [   12.345678] WARNING: CPU: 0 PID: 1 at kernel/sched/core.c:1234 warn_smp_preempt+0x73/0x100
    [   12.345681] Call Trace:
    [   12.345683]  dump_stack_lvl+0x48/0x60
    [   12.345684]  ? __warn+0x91/0x100

**它不中断启动**，系统照样走到 multi-user.target。只看「是否到达用户空间」会判成
PASS —— 但内核明确报告了一个缺陷，这跟「引导完成 ≠ 系统健康」是同一个陷阱。
所以软告警必须让健康度从 HEALTHY 降级为 DEGRADED。

两个容易踩的坑：
  1. `WARN_ON_ONCE` **只打印一次**。出现次数少 ≠ 问题不严重，不能按行数判严重度。
  2. `at file:line` 已经由内核解码好了；再往下的 `+0x73/0x100` 偏移要靠
     **与该内核同一次构建**的 vmlinux + Module.symvers 才能解出符号名。

注意（踩过的坑）
----------------
不要把某个平台变体的启动链路硬套到另一个变体上。本模块当前的阶段表是
**按 amd64 + GRUB2 + SeaBIOS 实测日志**建立的（YuchenOS-7.4.0-rc4，内核基线已升级至 Linux 7.4-rc5）。
Jetson/aarch64（L4T）变体的链路是 BootROM→MB1→MB2→UEFI→L4TLauncher，
必须另建规则表，见 `STAGE_RULES_L4T`。
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass, field

# ---------------------------------------------------------------------------
# 内核时间戳：[    4.055797] → 4.055797
# ---------------------------------------------------------------------------
_TS_RE = re.compile(r"^\s*\[\s*(\d+\.\d+)\]")

# ANSI 转义序列（串口日志里 systemd 的 [  OK  ] / [!p 会带这些）
_ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[a-zA-Z]|\x1b[=>]|\r")


def _strip_ansi(line: str) -> str:
    """去掉 ANSI 控制序列与回车，保留可打印内容。"""
    return _ANSI_RE.sub("", line).rstrip()


# ---------------------------------------------------------------------------
# 阶段规则表
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Stage:
    """一个启动阶段的定义。"""

    name: str          # 机器可读标识
    title: str         # 中文标题
    patterns: tuple    # 命中任一即视为"进入该阶段"（正则，对清洗后的行匹配）
    note: str = ""     # 阶段职责说明


# amd64 + GRUB2 + SeaBIOS（当前实测基线：YuchenOS-7.4.0-rc4-desktop-amd64，内核 7.4-rc5）
STAGE_RULES_X86: tuple = (
    Stage("BIOS", "固件自检",
          (r"SeaBIOS", r"UEFI", r"OVMF", r"American-2\.6", r"Booting from"),
          "BIOS/UEFI 初始化硬件，选择启动设备"),
    Stage("BOOTLOADER", "引导程序",
          # 注意：不要把 "BOOT_IMAGE=" 算进 bootloader —— 那是**内核回显**
          # 内核命令行时打印的，出现在内核接管之后，会让时间线行号倒序。
          (r"iPXE", r"Welcome to GRUB", r"GNU GRUB",
           r"Loading (initial )?(ramdisk|kernel)"),
          "GRUB2 装载内核与 initramfs，传递内核参数"),
    Stage("KERNEL", "内核接管",
          (r"Booting the kernel", r"Linux version \d"),
          "内核解压、进入 early init，建立内存管理与调度器"),
    Stage("KERNEL-INIT", "内核初始化",
          (r"Freeing unused kernel image", r"Write protecting the kernel",
           r"Freeing init memory", r"Run /init as init process"),
          "内核启动初段，释放内存、初始化子系统"),
    Stage("PID1", "init 阶段编排",
          (r"yuchen-init:", r"stage: \d\d-"),
          "yuchen-init 依次执行 00..60 阶段，挂载 rootfs、准备切换"),
    Stage("SWITCH-ROOT", "切换真实根",
          (r"switch_root to /newroot", r"switch_root: switching root"),
          "从 initramfs 切换到真实根文件系统，exec /sbin/init"),
    Stage("SYSTEMD", "systemd 启动",
          (r"systemd\[1\]: systemd \d", r"Welcome to .*GNU/Linux",
           r"Detected architecture"),
          "PID 1 接管，管理全部 unit 与依赖顺序"),
    # 注意：TARGET 必须拆成两级。只用一个笼统的 "Reached target .*\.target"
    # 会把 paths.target（systemd 极早期就打到的）当成"达到系统目标"，
    # 从而掩盖"其实连 basic.target 都没到"这个关键事实。
    Stage("TARGET-SYSINIT", "systemd 基础目标",
          (r"Reached target (sysinit|basic)\.target",),
          "systemd 完成最基础的 unit 依赖"),
    Stage("TARGET-USER", "多用户/图形目标",
          (r"Reached target (multi-user|graphical)\.target",),
          "systemd 达到可登录状态 —— 这才是真正的「用户空间就绪」"),
    Stage("USERSPACE", "登录提示符",
          (r"login:", r"Started .*[Gg]etty"),
          "getty 启动，用户可交互"),
)

# Jetson / aarch64（L4T）变体：BootROM → MB1 → MB2 → UEFI → L4TLauncher
# 与 x86 链路的阶段语义不同，另建规则表，不与 x86 混用。
STAGE_RULES_L4T: tuple = (
    Stage("BOOTROM", "BootROM",
          (r"BootROM", r"BR-BCT", r"AOTZRAM"),
          "SoC 内固化 ROM，初始化启动介质、校验引导组件"),
    Stage("MB1", "MB1 早期硬件初始化",
          (r"MB1", r"Memory BCT", r"pinmux"),
          "BPMP 上执行，配置 pinmux/PMIC、初始化 DDR"),
    Stage("MB2", "MB2",
          (r"MB2",),
          "CCPLEX 上执行，加载后续固件；MB2 Applet 用于主机端识别板卡"),
    Stage("TEE", "可信执行环境",
          (r"OP-TEE", r"BL31", r"TF-A"),
          "BL31/OP-TEE 初始化安全世界"),
    Stage("UEFI", "UEFI",
          (r"UEFI", r"uefi"),
          "标准固件环境，选择启动项、加载 OS 引导程序"),
    Stage("L4T-LAUNCHER", "L4TLauncher",
          (r"L4TLauncher", r"l4tlauncher"),
          "按启动模式选择内核、DTB、initrd 并移交控制权"),
    Stage("KERNEL", "内核接管",
          (r"Linux version \d", r"Booting the kernel"),
          "解析 DTB，完成设备注册与驱动匹配"),
    Stage("SYSTEMD", "systemd 启动",
          (r"systemd\[1\]: systemd \d",),
          "PID 1 接管"),
    Stage("TARGET", "达到系统目标",
          (r"Reached target .*\.target",),
          "systemd 达到某个 target"),
)

STAGE_RULES = {
    "x86": STAGE_RULES_X86,
    "l4t": STAGE_RULES_L4T,
}

# ---------------------------------------------------------------------------
# L4T 故障定位表（来自《从上电到 Ubuntu：完整梳理 Jetson 启动链路》第 9 篇）
#
# 按「最后成功到达的阶段」映射排查方向。核心纪律：启动阶段之间存在依赖，
# 前一阶段的错误会让后续阶段无法运行 —— 所以先定位**最后一个成功的阶段**，
# 再看它向下一阶段移交的组件与配置。
# ---------------------------------------------------------------------------
L4T_FAULT_DIRECTION = {
    "BOOTROM": "上电后无启动迹象 → 查电源、启动介质、BootROM；核对 BR-BCT 启动配置",
    "MB1": "进不了后续固件阶段 → 查 MB1、MB2、Memory BCT、DDR 初始化（pinmux/PMIC/SDRAM）",
    "MB2": "进不了后续固件阶段 → 查 MB2 运行变体（主机/CCPLEX）与板卡识别信息",
    "TEE": "进不了 UEFI → 查 BL31/OP-TEE 安全世界初始化",
    "UEFI": "能进 UEFI 但起不了系统 → 查启动模式、启动设备、extlinux.conf 的 FDT/LINUX 项",
    "L4T-LAUNCHER": "能进 UEFI 但起不了系统 → 查 L4TLauncher 的内核/DTB/initrd 选择与启动模式",
    "KERNEL": "内核起不了 rootfs → 查 root 参数、存储驱动、文件系统；panic 则查内核初始化与 init 程序",
    "SYSTEMD": "进了用户空间但服务起不来 → 查 systemd Unit、服务依赖与日志",
    "TARGET": "已达到 target → 查启动后残留错误（见 bootdiag 软/硬失败与 timingdiag）",
}


def l4t_fault_advice(last_stage_name: str) -> str:
    """给定最后成功的 L4T 阶段名，返回排查方向。"""
    return L4T_FAULT_DIRECTION.get(last_stage_name,
                                   "按「最后成功阶段 → 它向下一阶段移交的组件」顺序排查")


# ---------------------------------------------------------------------------
# 失败分类规则
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class FailureRule:
    """一类失败特征的判定规则。"""

    category: str      # 机器可读类别
    title: str         # 中文标题
    pattern: str       # 触发正则
    nature: str        # nature 字段：waiting / starvation / hard / unknown
    advice: str        # 建议动作（可执行）
    require: str = ""  # 附加必须同时出现的正则（佐证），空表示不需要


FAILURE_RULES: tuple = (
    FailureRule(
        "MEDIA_OVERRUN",
        "载荷超出介质容量（产物打包缺陷）",
        r"attempt to access beyond end of device",
        "hard",
        "ISO 内的 rootfs.img 声明长度超过了介质实际容量 —— 这是打包缺陷，"
        "不是环境问题。重新用 xorriso 以正确的 -size 参数重制 ISO，"
        "或用 scripts/regress_iso.sh 的静态校验确认载荷声明大小 == 实际可读大小。",
    ),
    FailureRule(
        "IO_ERROR",
        "块设备读错误",
        r"I/O error, dev \S+|Buffer I/O error on dev",
        "hard",
        "根文件系统所在的块设备读失败。核对 ISO 校验和、"
        "确认 QEMU 的 -cdrom 介质未损坏；若是真机，检查介质驱动与线材。",
    ),
    FailureRule(
        "MOUNT_FAIL",
        "根文件系统挂载失败",
        r"Unable to mount root fs|VFS: Cannot open root device|"
        r"Failed to mount \S+|mount: .*accessing .*denied",
        "hard",
        "内核找不到或挂不上根文件系统。核对内核参数 root=/ 与 initramfs 中的"
        "root 设备是否一致（例如 live 模式应为 root=live:/yuchen/rootfs.img）。",
    ),
    FailureRule(
        "PANIC",
        "内核级硬失败",
        # 只认真正的整机停止。注意 "Oops:" 不在这里 ——
        # Oops 是进程级异常，系统通常还能继续跑，归到软告警 KERNEL_OOPS。
        r"Kernel panic",
        "hard",
        "内核 panic —— 整机停止。往前找最后一条非错误日志定位 panic 前的上下文；"
        "常见成因是设备树/驱动不匹配或内存布局错误。",
    ),
    FailureRule(
        "INIT_KILLED",
        "init 被杀 / PID1 挂起",
        r"Attempted to kill init|PID1 will hang|Kernel panic - not syncing: "
        r"Attempted to kill init",
        "starvation",
        "init 进程被反复杀掉或主动挂起，systemd 无法作为 PID 1 运行。"
        "检查 initramfs 的 init 逻辑与 systemd 单元依赖；"
        "若日志显示大量 I/O 错误，优先排查介质/载荷而非 init 本身。",
    ),
    # ------------------------------------------------------------------
    # 锁死三型分型（萃取自「Linux日志」专辑：soft lockup 不是死机）
    # 三类故障日志长得像、根因完全不同，必须先分型再排查：
    #   soft lockup —— 核被同一执行流占住，但中断仍开启，系统通常还能响应
    #   hard lockup —— 中断关闭，NMI 都唤不醒，最严重
    #   hung task   —— 不是 CPU 问题，是进程睡死在 D 状态等锁/等 IO
    # ------------------------------------------------------------------
    FailureRule(
        "SOFT_LOCKUP",
        "软锁死（单核长时间不发生任务切换，中断仍开启）",
        r"BUG: soft lockup|soft lockup - CPU|NMI watchdog:.*soft lockup|"
        r"rcu_.*detected stalls",
        "starvation",
        "单核被同一执行流占住超阈值（默认 10-20s，kernel.watchdog_thresh），"
        "但中断仍开启 —— 系统通常还能 SSH，只是卡顿/超时。"
        "单条偶发多为长操作结束自行恢复，先观察频次；同核或同类线程反复密集出现才需排查。"
        "六类常见成因：①内核态死循环/驱动 bug（Call Trace 指向驱动函数）"
        "②临界区过大持自旋锁做重活（Call Trace 命中 native_queued_spin_lock_slowpath = 多核抢一把锁）"
        "③软中断/收包风暴（NET_RX 集中在单核）"
        "④内存回收抖动（kswapd/kcompactd 高压）或 cgroup 内存超限触发 stop_machine 死锁"
        "⑤网卡/光模块硬件异常（链路反复 up/down + 海量 RX dropped）"
        "⑥虚拟化 steal time 高（先看 mpstat 的 %steal 再怀疑 guest 内核）"
        "⑦idle 循环异常（swapper 线程被占 → 过热/固件/BIOS C-State 漂移）"
        "排查顺序：Call Trace 栈帧模式 → CPU/steal 分布 → /proc/softirqs → "
        "ethtool 丢包计数 → 同集群正常机对照（量级差异比绝对值更有效）。"
        "三大误区：①调参消音（watchdog_thresh/hung_task_timeout 互不影响，调参只是让日志消失不是修复）"
        "②kill D 状态进程（信号送不进去，等条件消失或重启才行）"
        "③hung_task_panic=1 一开了之（NFS 抖动变重启事故）"
        "调大 watchdog_thresh 或设 softlockup_panic=1 只是调节报警行为，不是修复手段。",
    ),
    FailureRule(
        "HARD_LOCKUP",
        "硬锁死（关闭中断，NMI 都无法唤醒）",
        r"hard LOCKUP|NMI watchdog:.*hard lockup",
        "hard",
        "CPU 关闭中断后陷入死循环，NMI 都唤不醒 —— 比 soft lockup 严重得多，"
        "机器可能完全无响应。常见根因：关中断死循环（驱动/内核模块 bug）、"
        "硬件或固件异常。处置：抓 kdump 内核转储交内核人员分析；"
        "在实验环境可配置 kdump 或用 sysrq 抓取现场，不要急于重启掩盖。",
    ),
    FailureRule(
        "HUNG_TASK",
        "hung task（进程睡死等锁/等 IO，非 CPU 问题）",
        r"INFO: task \S+ blocked for more than \d+ seconds|hung_task",
        "waiting",
        "进程进入不可中断睡眠（D 状态）超时（默认 120s，"
        "kernel.hung_task_timeout_secs）—— 这不是 CPU 占死，"
        "是进程在等锁、等磁盘 IO、等网络。注意与 soft/hard lockup 区分："
        "那两类针对 CPU 核，这一类针对睡死的进程。"
        "排查：看该进程在等什么（IO  await 爆表 → 磁盘问题；"
        "等锁 → 持锁方是谁）。调大 hung_task_timeout_secs 只是推迟报警。",
    ),
    FailureRule(
        "INIT_FAIL",
        "init 脚本显式失败",
        r"live-boot FAILED|live-boot: FAILED|stage: \d\d-\S+ FAILED",
        "hard",
        "yuchen-init 的某个阶段自己报了失败。看日志中该 stage 的 starting 与 "
        "失败行之间的内容，通常直接写明了原因（如找不到 ISO、找不到 rootfs.img）。",
    ),
    FailureRule(
        "SERVICE_FAIL",
        "systemd 单元启动失败",
        r"\[FAILED\] Failed to start",
        "waiting",
        "某个 systemd unit 启动失败。失败往往是被上游依赖拖累的结果，"
        "往上追第一个失败的 unit，而不是最后打印 FAILED 的那个。",
    ),
    FailureRule(
        "DEVICE_WAIT",
        "等待设备就绪超时",
        # 注意：不要把 "Expecting device dev-ttyS0.device" 当失败——
        # 串口控制台等自己的 ttyS0 是正常行为。必须是「超时/失败」才算。
        r"Timeout waiting for device|Failed to wait for device|"
        r"Job \S+ failed because of unmet condition|"
        r"dev-ttyS0\.device.*timed out",
        "waiting",
        "systemd 在等某个设备 unit 就绪并超时了。检查该设备是否真实存在"
        "（驱动未加载 / 硬件未识别 / 设备名写错）。",
    ),
    FailureRule(
        "GEN_FAILURE",
        "生成器执行失败",
        r"systemd-\S+-generator failed with exit status|Cannot dissect image",
        "hard",
        "systemd 的磁盘/分区生成器失败，通常是根设备不可读或分区表无法解析。"
        "结合同一时刻的 I/O 错误一起看。",
    ),
    # ------------------------------------------------------------------
    # 软告警：不中断启动，但内核明确报告了缺陷
    # ------------------------------------------------------------------
    FailureRule(
        "WARN_ON",
        "内核 WARN 告警（未中断启动）",
        # 内核 WARN_ON 的标准格式：
        #   WARNING: CPU: 0 PID: 1234 at kernel/foo.c:123 bar+0x1a/0x20
        # 另有一批 WARN 变体不带 CPU/PID 前缀（如 WARN_ON_ONCE 首次打印）。
        r"WARNING: (CPU: \d+ PID: \d+ )?at \S+:\d+",
        "soft",
        "内核 WARN 告警。系统没有因此中断，但内核明确报告了一处缺陷 —— "
        "这不是「正常现象」。告警行里的 `at 文件:行号` 已被内核解码，"
        "后面的 `+0x偏移/0x大小` 需要与该内核**同一次构建**的 vmlinux 与 "
        "Module.symvers 才能解出符号名。核对引导日志里 `Kernel version` 与 "
        "实际加载的 vmlinux 是否同一构建，否则符号会张冠李戴。"
        "注意 WARN_ON_ONCE 只打印一次，出现次数少不代表问题轻。",
    ),
    FailureRule(
        "KERNEL_OOPS",
        "内核 Oops（进程级异常，未必整机崩溃）",
        # 精确匹配，避免与锁死三型规则（SOFT_LOCKUP / HUNG_TASK）的模式撞车
        # 撞车 —— 那两条是调度停滞，不是 Oops。
        # 一行日志同时命中 hard 与 soft 两条规则会让健康度自相矛盾。
        r"Oops:|Unable to handle kernel|BUG: kernel BUG at|"
        r"BUG: unable to handle page fault",
        "soft",
        "内核 Oops/BUG。Oops 通常杀掉当前进程但不必然整机崩溃，"
        "与 Kernel panic 的处置不同。往前找告警行（WARNING 行带 "
        "`at 文件:行号`），调用栈紧随其后的 `Call Trace:` 段里给出了"
        "出错路径 —— 从那里往回读第一个属于你自己的函数。",
    ),
    # ------------------------------------------------------------------
    # 安全模块（LSM）能力降级（来自 LSM 静态调用重构拆解）
    # ------------------------------------------------------------------
    # LSM 框架本身不 panic —— 模块 init() 失败只打一条 WARN，内核继续启动。
    # 但「配置里写了某安全模块却起不来」= 安全边界收窄，是能力降级信号，
    # 不是可忽略噪声。典型 dmesg 行：
    #   LSM: selinux failed to initialize
    #   Security framework initializing: ...
    # 注意区分：这是「声明的模块没起来」（降级），不是「框架未编译」（CONFIG_SECURITY=n，
    # 那是预期的 fail-open，不算缺陷）。所以只匹配 "failed to initialize" 这种明确的失败措辞。
    FailureRule(
        "LSM_INIT_FAIL",
        "安全模块（LSM）初始化失败（安全能力降级）",
        r"LSM:\s+\w+\s+failed to initialize|"
        r"security:.*failed to initialize|security:\s+\w+\s+failed",
        "soft",
        "LSM 模块 init() 失败 —— 框架层不 panic（设计上只 WARN 后继续启动），"
        "但配置里启用的安全模块没起来，等于 MAC 层保护缺失。"
        "排障三件套：核对 /sys/kernel/security/lsm 的 active 列表、"
        "启动日志里的 `initializing lsm=...`、以及 lsm.debug 参数。"
        "常见根因：模块被互斥静默禁用（如 SELinux 与 AppArmor 同时出现），"
        "或 blob 越界。这与「引导完成 ≠ 系统健康」是同一类软缺陷。",
    ),
    # ------------------------------------------------------------------
    # 内存 / 进程管理软缺陷（来自 OOM 与 fork 失败的启动诊断萃取）
    #
    # 这些行不中断启动（内核 OOM killer 杀掉一个进程后系统继续跑），
    # 但「看着绿了其实烂着」——已有一个进程因内存耗尽被杀、或进程创建
    # 已失败。是能力降级信号，不是可忽略噪声。
    # ------------------------------------------------------------------
    FailureRule(
        "OOM_KILL",
        "内存耗尽触发 OOM killer（已杀掉一个进程）",
        # 内核 oom_kill 的明确措辞（新旧内核两种）：
        #   Out of memory: Killed process 1234 (sshd) total-ss:4096kB
        #   oom-kill:constraint=CONSTRAINT_NONE,totalpages=...
        r"Out of memory: Killed process \d+|oom-kill:constraint=|"
        r"Memory cgroup out of memory: Killed process \d+",
        "soft",
        "内存耗尽，内核 OOM killer 已经杀掉一个进程。系统虽能继续，但容量"
        "不够——要么是配置里 swap 太小 / 没配，要么是某服务内存泄漏。"
        "被杀的是谁见 `Killed process <pid> (<cmd>)`。启动阶段就 OOM，"
        "优先怀疑 rootfs 里塞了过多 / 过重的常驻服务，或 initramfs 把 "
        "整包系统拉进了 256 MiB 的内存里。核对 meminfo 与 swap 实际大小。",
    ),
    FailureRule(
        "FORK_FAIL",
        "进程创建失败（fork 资源不足 / ENOMEM）",
        # fork 失败的明确措辞：
        #   fork: Can't allocate task
        #   bash: fork: retry: Resource temporarily unavailable
        #   <cmd>: Cannot allocate memory   （ENOMEM 触发 fork/clone 失败）
        r"fork: Can'?t allocate task|fork: retry: Resource temporarily unavailable|"
        r"task: Out of memory: fork failed|Cannot allocate memory",
        "soft",
        "进程创建失败 —— 通常是内存耗尽或 PID/线程数耗尽的下游症状。"
        "若同时出现 OOM_KILL，根因是内存；若无 OOM，优先查 pid_max 与 "
        "当前 PID 使用量（zombie 堆积会把 PID 表耗尽，导致健康进程也无法 "
        "fork）。zombie 在串口日志里通常不直接告警，需 ps 观测 `Z` 状态进程"
        "数量佐证。",
    ),
    # AVC/apparmor 的 DENIED 是运行时拒绝，不是启动缺陷，归 waiting 而非 soft ——
    # 它表示保护**正常工作**（拦下了一次越权），不该被当成系统故障。
    # 因此**不**把 apparmor="DENIED" / avc:  denied  加进失败规则。
)


# ---------------------------------------------------------------------------
# 内核 WARN 坐标解析（第 24 章）
# ---------------------------------------------------------------------------
# WARNING: CPU: 0 PID: 1234 at kernel/sched/core.c:1234 warn_smp_preempt+0x73/0x100
_RE_WARN_COORD = re.compile(
    r"WARNING:\s*(?:CPU:\s*(?P<cpu>\d+)\s+PID:\s*(?P<pid>\d+)\s+)?"
    r"at\s+(?P<file>[^\s:]+):(?P<line>\d+)\s+"
    r"(?P<sym>[A-Za-z_][\w\.]*)(?:\+(?P<off>0x[0-9a-f]+)/(?P<size>0x[0-9a-f]+))?"
)

# 调用栈帧：  ? warn_smp_preempt+0x73/0x100
# 注意：帧行带内核时间戳前缀，实际形态是
#   [   12.345683]  dump_stack_lvl+0x48/0x60
# 所以匹配前必须先剥掉 "[   12.345683] " 这一段。
_RE_CALL_TRACE_FRAME = re.compile(
    r"^\s*\??\s*(?P<sym>[A-Za-z_][\w\.]*)\+"
    r"(?P<off>0x[0-9a-f]+)/(?P<size>0x[0-9a-f]+)"
)

# Call Trace 段落的起止标记
_RE_CALL_TRACE_START = re.compile(r"^\s*(?:<TASK>|Call Trace:)", re.I)

# 内核时间戳前缀（与 _TS_RE 同源，但这里要的是"剥掉"而不是"解析出"）
_RE_TS_PREFIX = re.compile(r"^\s*\[\s*\d+\.\d+\]\s*")

# 内核 WARN 机制的样板帧 —— 每个告警都一样，是噪声。
_NOISE_FRAMES = (
    "dump_stack_lvl", "dump_stack", "show_stack", "__warn", "__pfx_",
    "warn_smp_preempt", "warn_smp", "printk", "vprintk", "vprintk_emit",
    "vprintk_store", "__stack_trace", "__print", "panic", "die", "oops",
    "bug_handler", "default_print", "printk_safe", "__printk",
)

# 通用内核入口帧 —— 栈的最外层，表示"从哪儿进来的"，不是业务代码。
_CORE_ENTRY_FRAMES = (
    "do_one_initcall", "ret_from_fork", "entry_SYSCALL_64", "ret_from_fork_asm",
    "process_one_work", "kthread", "start_kernel", "kernel_init",
    "run_init_process", "do_execveat_common", "execve",
)


def parse_warn_coordinate(line: str) -> dict | None:
    """从一条 WARN 行解出「第 24 章的告警坐标」。

    观察关系：触发条件 → WARN 坐标 → 模块/节偏移 → 匹配符号 → 源码行

    返回 None 表示该行不是可解码的 WARN 行。
    字典字段：
        cpu/pid    告警发生的 CPU 与进程号（部分变体没有）
        file/line  内核已解码好的源码位置
        sym        告警点所在函数（带 +0x偏移 时 sym 为裸符号名）
        off/size   指令偏移与函数大小（需匹配构建才能解符号）
    """
    m = _RE_WARN_COORD.search(line)
    if not m:
        return None
    d = m.groupdict()
    out = {
        "file": d.get("file") or "",
        "line": int(d.get("line") or 0),
        "sym": d.get("sym") or "",
        "off": d.get("off") or "",
        "size": d.get("size") or "",
    }
    if d.get("cpu") is not None:
        out["cpu"] = int(d["cpu"])
    if d.get("pid") is not None:
        out["pid"] = int(d["pid"])
    return out


def parse_call_trace(lines: list[str], start: int, max_frames: int = 8) -> list[tuple]:
    """从 start 行之后提取 Call Trace 调用栈帧。

    内核在 WARN/Oops 之后打印：
        [   12.345681] Call Trace:
        [   12.345682]  <TASK>
        [   12.345683]  dump_stack_lvl+0x48/0x60
        [   12.345684]  ? __warn+0x91/0x100

    返回 [(符号, 偏移, 大小, 行号)]，最多 max_frames 帧。
    找不到 Call Trace 段时返回空列表（不报错 —— 变体日志可能没有栈）。

    注意：帧行带内核时间戳前缀，必须先剥掉 "[   12.345683] " 再匹配。
    """
    frames: list[tuple] = []
    started = False
    for idx in range(start, min(start + 40, len(lines))):
        raw = lines[idx]
        # 剥掉内核时间戳前缀，只留消息正文
        body = _RE_TS_PREFIX.sub("", raw)
        if _RE_CALL_TRACE_START.match(body):
            started = True
            continue
        if not started:
            continue
        m = _RE_CALL_TRACE_FRAME.match(body)
        if m:
            frames.append((m.group("sym"), m.group("off"), m.group("size"), idx + 1))
            if len(frames) >= max_frames:
                break
            continue
        # 栈帧之间的空行/杂项行跳过，但一旦遇到新的段落标题就结束
        if body.strip() == "":
            continue
        if body.lstrip().startswith("---[ end trace"):
            break
    return frames


# ---------------------------------------------------------------------------
# 锁死三型量化（萃取自「Linux日志」专辑第 4 篇）
# ---------------------------------------------------------------------------
#
# soft lockup 日志格式：
#   NMI watchdog: BUG: soft lockup - CPU#35 stuck for 22s! [msgr-worker-1:30374]
# 字段：CPU 编号、卡住时长（秒）、在场线程名、PID
#
# hard lockup 日志格式：
#   NMI watchdog: BUG: hard lockup - CPU#0 stuck for 23s! [swapper/0:0]
#
# hung task 日志格式：
#   INFO: task kworker/0:1:123 blocked for more than 120 seconds.
# 字段：进程名（含 kthread 后缀）、阻塞时长（秒）
#
# 六类成因自动推断（按线程名 + Call Trace 栈帧模式匹配）：
#   kswapd/kcompactd → ④ 内存回收抖动
#   migration         → ① 内核态死循环 或 ⑥ 虚拟化 steal
#   eth/enp/bond/NET_RX → ③ 软中断/收包风暴 或 ⑤ 网卡硬件
#   msgr-worker/ceph   → ⑤ 网卡/光模块硬件异常
#   kworker           → ① 内核态死循环/驱动 bug
#   swapper           → idle 循环异常（过热/固件/BIOS C-State）
#   其他              → 需人工排查
#
# Call Trace 栈帧模式（来自开源系统修复经验）：
#   native_queued_spin_lock_slowpath → ② 多核抢一把自旋锁（spinlock contention）
#   _raw_spin_lock                  → ② 同上
#   stop_machine                    → ④ cgroup 内存超限触发 stop_machine 死锁
#   __schedule / schedule           → 调度器自身问题

_RE_SOFT_LOCKUP = re.compile(
    r"CPU#(\d+)\s+stuck\s+for\s+(\d+)s!\s*\[([^\]]+):(\d+)\]"
)
_RE_HUNG_TASK = re.compile(
    r"INFO:\s+task\s+(\S+)\s+blocked\s+for\s+more\s+than\s+(\d+)\s+seconds"
)

# Call Trace 栈帧中的关键函数名 → 成因推断
_RE_SPINLOCK_FRAME = re.compile(
    r"native_queued_spin_lock_slowpath|_raw_spin_lock|"
    r"queued_spin_lock_slowpath"
)
_RE_STOP_MACHINE = re.compile(r"stop_machine")
_RE_SCHEDULE = re.compile(r"__schedule\b|schedule\(")


def _triage_lockup(thread_name: str, call_trace: str = "") -> str:
    """按在场线程名 + Call Trace 栈帧推断六类成因。

    线程名只是「在场者」，不代表肇事方 —— 但它能把排查方向收窄一半：
    看到 kswapd 就不必查网卡，看到 msgr-worker 就不必查内存回收。

    Call Trace 栈帧提供第二层信号：
    - native_queued_spin_lock_slowpath → 多核抢一把自旋锁（成因②）
    - stop_machine → cgroup 内存超限触发（成因④变体）
    - __schedule → 调度器自身问题
    """
    t = thread_name.lower()
    ct = call_trace.lower()

    # Call Trace 优先：栈帧比线程名更直接指向根因
    if _RE_SPINLOCK_FRAME.search(ct):
        return "②多核抢一把自旋锁（spinlock contention，Call Trace 命中 native_queued_spin_lock_slowpath）"
    if _RE_STOP_MACHINE.search(ct):
        return "④cgroup 内存超限触发 stop_machine 死锁（migration/X 线程被钉住）"
    if _RE_SCHEDULE.search(ct):
        return "①内核态死循环/调度器异常（Call Trace 命中 __schedule）"

    # 线程名推断
    if "kswapd" in t or "kcompactd" in t:
        return "④内存回收抖动（kswapd/kcompactd 高压占核）"
    if "migration" in t:
        return "①内核态死循环 或 ⑥虚拟化 steal time 高（migration 线程被占，先看 mpstat %steal）"
    if any(k in t for k in ("eth", "enp", "bond", "net_rx", "softirq")):
        return "③软中断/收包风暴 或 ⑤网卡硬件异常（链路反复 up/down）"
    if any(k in t for k in ("msgr", "ceph", "osd")):
        return "⑤网卡/光模块硬件异常（异常收包路径占核）"
    if "kworker" in t:
        return "①内核态死循环/驱动 bug（看 Call Trace 指向哪个驱动函数）"
    if "swapper" in t:
        return "idle 循环异常（过热/固件/BIOS C-State 漂移导致 watchdog 计时失准）"
    return "需人工排查：线程名未命中已知模式，看 Call Trace 与 /proc/softirqs"


def _quantify_lockup(lines: list[str], evidence: list[tuple]) -> tuple:
    """从锁死行解出 CPU/时长/线程/PID，提取 Call Trace，推断成因。

    融入开源系统修复经验（devopsaitoolkit / php.cn / fudengji.cn）：
    - Call Trace 栈帧模式优先于线程名（native_queued_spin_lock_slowpath → ②）
    - Tainted 标志检测（out-of-tree 模块加载）
    - 三大误区提醒（调参消音 / kill D 进程 / panic 一开了之）

    返回 (量化描述, 补充证据行)。
    """
    hit_lines = {n for n, _ in evidence}
    detail_parts: list[str] = []
    for n, text in evidence:
        # soft / hard lockup 行
        m = _RE_SOFT_LOCKUP.search(text)
        if m:
            cpu = m.group(1)
            secs = m.group(2)
            thread = m.group(3)
            pid = m.group(4)
            detail_parts.append(f"CPU#{cpu} 卡住 {secs}s，线程 {thread}[{pid}]")
            # 先提取完整 Call Trace 文本（用于栈帧模式匹配）
            frames = parse_call_trace(lines, n)
            ct_text = " ".join(f[0] for f in frames) if frames else ""
            # 成因推断：Call Trace 栈帧优先，线程名兜底
            triage = _triage_lockup(thread, call_trace=ct_text)
            detail_parts.append(f"推断成因：{triage}")
            if frames:
                top = frames[0]
                detail_parts.append(
                    f"Call Trace 首帧：{top[0]}+{top[1]}/{top[2] or '?'}"
                )
            # Tainted 标志：out-of-tree/proprietary 模块加载
            # Tainted 行通常在 soft lockup 行之后 1-3 行
            tainted_found = "Tainted:" in text or any(
                "Tainted:" in lines[i]
                for i in range(max(0, n - 3), min(len(lines), n + 5))
            )
            if tainted_found:
                detail_parts.append("⚠ Tainted 标志：加载了 out-of-tree/proprietary 模块")
            continue
        # hung task 行
        m = _RE_HUNG_TASK.search(text)
        if m:
            task = m.group(1)
            secs = m.group(2)
            detail_parts.append(f"进程 {task} 阻塞 {secs}s")
            detail_parts.append("排查：IO await 爆表→磁盘问题；等锁→查持锁方")
            continue
    # 三大误区提醒（来自开源系统修复经验）
    detail_parts.append(
        "三大误区：①调参消音（watchdog_thresh/hung_task_timeout 互不影响，"
        "调参只是让日志消失不是修复）②kill D 状态进程（信号送不进去，"
        "等条件消失或重启才行）③hung_task_panic=1 一开了之（NFS 抖动变重启事故）"
    )
    detail = " | ".join(detail_parts) if detail_parts else ""
    # 收集 Call Trace 行作为补充证据
    extra_evidence: list[tuple] = []
    for n, _ in evidence:
        frames = parse_call_trace(lines, n)
        for sym, off, size, line_no in frames[:4]:
            if line_no not in hit_lines:
                extra_evidence.append((line_no, f"  {sym}+{off}/{size or '?'}"))
                hit_lines.add(line_no)
    return detail, extra_evidence


# ---------------------------------------------------------------------------
# 数据结构
# ---------------------------------------------------------------------------
@dataclass
class StageHit:
    """某阶段的命中记录。"""

    stage: Stage
    line_no: int        # 1-based 行号
    text: str           # 原始（清洗后）日志行
    timestamp: float | None   # 内核时间戳（秒）

    @property
    def ts_str(self) -> str:
        """时间戳的可读字符串：有则为 `4.055797s`，无则为占位 `——`。"""
        return f"{self.timestamp:10.6f}s" if self.timestamp is not None else "       —— "


@dataclass
class Diagnosis:
    """一条失败结论。"""

    category: str
    title: str
    nature: str
    advice: str
    evidence: list[tuple] = field(default_factory=list)   # [(行号, 原文)]
    detail: str = ""                                          # 量化补充

    @property
    def nature_cn(self) -> str:
        """失败性质的中文表述（如 waiting → 等条件）。"""
        return {
            "waiting": "等条件",
            "starvation": "抢不到 CPU",
            "hard": "硬失败",
            "soft": "软告警",
            "unknown": "性质未知",
        }.get(self.nature, self.nature)


@dataclass
class BootReport:
    """一次完整的启动诊断结果。"""

    log_path: str = ""
    total_lines: int = 0
    hits: list[StageHit] = field(default_factory=list)
    diagnoses: list[Diagnosis] = field(default_factory=list)
    stage_stalls: list[tuple] = field(default_factory=list)   # [(stage, starting行号, 最后一条相关日志)]
    last_timestamp: float | None = None
    reached_userspace: bool = False
    rules: tuple = ()          # 本次使用的阶段规则表（供 missing_stages 使用）

    # -- 便捷属性 ---------------------------------------------------------
    @property
    def last_ok_stage(self) -> StageHit | None:
        """最后成功进入的阶段。"""
        return self.hits[-1] if self.hits else None

    @property
    def missing_stages(self) -> list[Stage]:
        """按规则表顺序返回日志中未命中的阶段（日志没走到那里）。"""
        got = {h.stage.name for h in self.hits}
        return [s for s in self.rules if s.name not in got]

    @property
    def hard_failures(self) -> list[Diagnosis]:
        """性质为 hard（硬失败）的失败结论列表。"""
        return [d for d in self.diagnoses if d.nature == "hard"]

    @property
    def soft_failures(self) -> list[Diagnosis]:
        """软告警：没有中断启动，但内核明确报告了缺陷。

        第 24 章的核心价值就在这里 —— WARN_ON 告警不打则已中断，
        但它带着**告警坐标**（文件:行号 + 符号 + 偏移）。
        只看「是否到达 multi-user.target」会把它判成 PASS。
        """
        return [d for d in self.diagnoses if d.nature == "soft"]

    @property
    def warn_coordinates(self) -> list[dict]:
        """所有可解码的 WARN 坐标（供人工定位到源码行）。"""
        out: list[dict] = []
        for d in self.soft_failures:
            for n, t in d.evidence:
                c = parse_warn_coordinate(t)
                if c:
                    c["line_no"] = n
                    c["category"] = d.category
                    out.append(c)
                    break
        return out

    @property
    def starvation_failures(self) -> list[Diagnosis]:
        """抢不到 CPU 类的失败。"""
        return [d for d in self.diagnoses if d.nature == "starvation"]

    @property
    def health(self) -> str:
        """系统健康度判定。

        这是本模块最关键的一个结论 —— **「引导完成」不等于「系统健康」**。

        实测案例（YuchenOS-7.4.0-rc4，内核基线 7.4-rc5）：串口日志里明明出现了
        `Reached target multi-user.target`，systemd 也确实把 target 走到了，
        但 rootfs 所在介质有 88.3 MiB 的容量缺口，EXT4 I/O error 持续刷屏、
        十几个 systemd unit 启动失败。**只看「到达 multi-user.target」会把这个
        坏 ISO 判成 PASS。**

        DEGRADED 就是专门标记这类「引导链路走完、但系统在持续报错」的假阳性。

        软告警同样能把 HEALTHY 降级为 DEGRADED：内核 WARN 不会中断启动，
        但它明确报告了一处缺陷 —— 判成 HEALTHY 等于把「内核说了有问题」
        当成「内核说没问题」。

        矩阵（列 = 是否到达用户空间）：

            | 失败性质       | 到用户空间 | 未到用户空间 |
            |----------------|-----------|--------------|
            | hard 硬失败    | DEGRADED  | BROKEN       |
            | starvation     | DEGRADED  | BROKEN       |
            | soft 软告警    | DEGRADED  | UNHEALTHY    |
            | waiting 等条件 | DEGRADED  | UNHEALTHY    |
            | 无             | HEALTHY   | UNKNOWN      |

        两处关键取舍：
        1. **soft 告警能把 HEALTHY 降级成 DEGRADED** —— 内核 WARN 不会中断
           启动，但内核明确报告了缺陷。
        2. **starvation 在未到用户空间时判 BROKEN 而不是 UNHEALTHY** ——
           CPU 卡死（soft lockup / hung task / rcu stall）不会自己恢复，
           引导实际上已经中断。UNHEALTHY 留给「还可能在等条件」的等待类。
        """
        hard = self.hard_failures
        starve = self.starvation_failures
        soft = self.soft_failures
        waiting = [d for d in self.diagnoses if d.nature == "waiting"]

        if self.reached_userspace:
            if hard or starve or soft or waiting:
                return "DEGRADED"
            return "HEALTHY"

        # 未到达用户空间
        if hard or starve:
            return "BROKEN"
        if soft or waiting:
            return "UNHEALTHY"
        # 只有「明确的非致命失败」才算 UNHEALTHY；
        # NO_PROGRESS 性质是 unknown（判不出来），不该降级为 UNHEALTHY ——
        # 「不知道」和「明确不健康」是两回事，混淆会误导排查方向。
        if any(d.nature != "unknown" for d in self.diagnoses):
            return "UNHEALTHY"
        return "UNKNOWN"

    @property
    def health_cn(self) -> str:
        """健康度判定的中文表述（如 HEALTHY → 健康）。"""
        return {
            "HEALTHY": "健康",
            "DEGRADED": "引导完成但系统不健康",
            "BROKEN": "引导中断（有硬失败）",
            "UNHEALTHY": "未就绪（有非致命失败）",
            "UNKNOWN": "无法判定",
        }.get(self.health, self.health)

    def to_dict(self) -> dict:
        """转成可 JSON 序列化的字典：健康度 + 阶段时间线 + 失败诊断等。"""
        return {
            "log_path": self.log_path,
            "total_lines": self.total_lines,
            "reached_userspace": self.reached_userspace,
            "health": self.health,
            "health_cn": self.health_cn,
            "last_timestamp": self.last_timestamp,
            "timeline": [
                {
                    "stage": h.stage.name,
                    "title": h.stage.title,
                    "line": h.line_no,
                    "timestamp": h.timestamp,
                    "evidence": h.text.strip(),
                }
                for h in self.hits
            ],
            "missing_stages": [s.name for s in self.missing_stages],
            "stage_stalls": [
                {"stage": s, "line": ln, "last_log": last}
                for s, ln, last in self.stage_stalls
            ],
            "soft_failures": [d.category for d in self.soft_failures],
            "warn_coordinates": self.warn_coordinates,
            "diagnoses": [
                {
                    "category": d.category,
                    "title": d.title,
                    "nature": d.nature,
                    "nature_cn": d.nature_cn,
                    "advice": d.advice,
                    "detail": d.detail,
                    "evidence": [{"line": n, "text": t} for n, t in d.evidence],
                }
                for d in self.diagnoses
            ],
        }


# ---------------------------------------------------------------------------
# 核心：解析
# ---------------------------------------------------------------------------
_STAGE_START_RE = re.compile(r"stage:\s+(\d\d-[A-Za-z0-9_-]+)\s+starting")
_STAGE_OK_RE = re.compile(r"stage:\s+(\d\d-[A-Za-z0-9_-]+)\s+ok")
_STAGE_FAIL_RE = re.compile(r"stage:\s+(\d\d-[A-Za-z0-9_-]+)\s+FAILED")

# sr0: rw=8912896, sector=3559948, nr_sectors = 8 limit=3379200
_SECTOR_RE = re.compile(r"sector=(\d+).*limit=(\d+)")


def _parse_timestamp(line: str) -> float | None:
    """从日志行首解析内核时间戳（`[    4.055797]` → 4.055797），无则 None。"""
    m = _TS_RE.match(line)
    return float(m.group(1)) if m else None


def _find_stages(lines: list[str], rules: tuple) -> list[StageHit]:
    """按阶段顺序扫描日志，记录每个阶段的代表命中行。

    精度要点
    --------
    同一个阶段在日志里往往出现两次：一次是 yuchen-init 自己打的（无内核
    时间戳），一次是内核带时间戳重打的（`[    2.433233] stage: ...`）。
    **优先选带内核时间戳的那一行**，否则时间线全是「——」，无法算阶段耗时。

    实现上不能"第一次命中就锁定"——无时间戳的那行总是排在前面。
    """
    # stage.name -> 候选命中（带时间戳的优先）
    cands: dict = {}
    for idx, raw in enumerate(lines, 1):
        clean = _strip_ansi(raw)
        ts = _parse_timestamp(clean)
        for st in rules:
            for pat in st.patterns:
                if re.search(pat, clean):
                    cands.setdefault(st.name, []).append(
                        StageHit(st, idx, clean, ts))
                    break

    hits: list[StageHit] = []
    for st in rules:
        lst = cands.get(st.name)
        if not lst:
            continue
        with_ts = [h for h in lst if h.timestamp is not None]
        hits.append(with_ts[0] if with_ts else lst[0])

    # 时间线按阶段顺序（而不是行号顺序）排列，更符合"阶段链"的语义
    order = {st.name: i for i, st in enumerate(rules)}
    hits.sort(key=lambda h: order.get(h.stage.name, 999))
    return hits


# switch_root 成功后 init 进程 exec 掉了，不会再打印 "stage: 60-switch-root ok"。
# 所以「有 switch_root to /newroot」本身就是该阶段的完成标志，不能判成卡住。
_STAGE_DONE_ALT = {
    "60-switch-root": r"switch_root to /newroot",
}


def _find_stage_stalls(lines: list[str]) -> list[tuple]:
    """找出「有 starting 但没有 ok/FAILED」的阶段 —— 卡在某个阶段等条件。

    返回 [(stage, starting行号, 卡住时最后一条带时间戳的日志)]
    """
    started: dict = {}      # stage -> 行号
    finished: set = set()
    progressed: dict = {}   # stage -> 该阶段开始后第一条带时间戳的日志(行号, 文本)

    for idx, raw in enumerate(lines, 1):
        clean = _strip_ansi(raw)
        m = _STAGE_START_RE.search(clean)
        if m:
            started.setdefault(m.group(1), idx)
            continue
        m = _STAGE_OK_RE.search(clean)
        if m:
            finished.add(m.group(1))
            continue
        m = _STAGE_FAIL_RE.search(clean)
        if m:
            finished.add(m.group(1))
            continue
        # 记录各阶段开始后到达的最远位置（用于定位"卡在什么上"）
        if started and _parse_timestamp(clean) is not None:
            for st in started:
                if st not in finished and st not in progressed:
                    progressed[st] = (idx, clean.strip())

    # 替代完成标志（如 switch_root）
    all_text = "\n".join(lines)
    alt_done = set()
    for st, pat in _STAGE_DONE_ALT.items():
        if re.search(pat, all_text):
            alt_done.add(st)

    stalls = []
    for st, ln in started.items():
        if st in finished or st in alt_done:
            continue
        ctx = progressed.get(st, (ln, ""))
        stalls.append((st, ln, ctx[1]))
    return sorted(stalls, key=lambda x: x[1])


def _classify(lines: list[str]) -> list[Diagnosis]:
    """按失败规则表分类。命中后收集该类别的全部证据行。"""
    out: list[Diagnosis] = []
    for rule in FAILURE_RULES:
        pat = re.compile(rule.pattern)
        extra = re.compile(rule.require) if rule.require else None
        evidence: list[tuple] = []
        for idx, raw in enumerate(lines, 1):
            clean = _strip_ansi(raw)
            if pat.search(clean) and (extra is None or extra.search(clean)):
                evidence.append((idx, clean.strip()))
        if not evidence:
            continue
        detail = ""
        if rule.category == "MEDIA_OVERRUN":
            # sector/limit 在紧随其后的行（内核把两个信息拆成两行打印），
            # 必须跨行找，否则量化永远是空的。
            detail, extra_evidence = _quantify_overrun(lines, evidence)
            have = {n for n, _ in evidence}
            for n, t in extra_evidence:
                if n not in have:
                    evidence.append((n, t))
            evidence.sort(key=lambda x: x[0])
        elif rule.category in ("WARN_ON", "KERNEL_OOPS"):
            # 告警坐标 + 调用栈：这是 WARN 最有价值的部分（第 24 章）
            detail, extra_evidence = _quantify_warn(lines, evidence)
            have = {n for n, _ in evidence}
            for n, t in extra_evidence:
                if n not in have:
                    evidence.append((n, t))
            evidence.sort(key=lambda x: x[0])
        elif rule.category in ("SOFT_LOCKUP", "HARD_LOCKUP", "HUNG_TASK"):
            # 锁死三型量化：CPU/时长/线程 + Call Trace + 六类成因推断
            # （萃取自「Linux日志」专辑第 4 篇）
            detail, extra_evidence = _quantify_lockup(lines, evidence)
            have = {n for n, _ in evidence}
            for n, t in extra_evidence:
                if n not in have:
                    evidence.append((n, t))
            evidence.sort(key=lambda x: x[0])
        out.append(Diagnosis(
            category=rule.category,
            title=rule.title,
            nature=rule.nature,
            advice=rule.advice,
            evidence=evidence,
            detail=detail,
        ))
    # 严重度排序：硬失败在前，软告警次之，性质未知的在后
    order = {"hard": 0, "soft": 1, "starvation": 2, "waiting": 3, "unknown": 4}
    out.sort(key=lambda d: order.get(d.nature, 9))
    return out


def _quantify_warn(lines: list[str], evidence: list[tuple]) -> tuple:
    """从 WARN 行解出告警坐标，并抓取紧随其后的 Call Trace 栈帧。

    内核打印格式：
        [   12.345678] WARNING: CPU: 0 PID: 1 at kernel/sched/core.c:1234 warn+0x73/0x100
        [   12.345681] Call Trace:
        [   12.345683]  dump_stack_lvl+0x48/0x60
        [   12.345684]  ? __warn+0x91/0x100

    返回 (量化描述, 补充证据行)
    """
    hit_lines = {n for n, _ in evidence}
    for n, text in evidence:
        coord = parse_warn_coordinate(text)
        if not coord:
            continue
        parts = [f"告警坐标 {coord['file']}:{coord['line']}"]
        if coord.get("sym"):
            sym = coord["sym"]
            if coord.get("off"):
                sym += f"+{coord['off']}/{coord.get('size') or '?'}"
            parts.append(f"符号 {sym}")
        if "cpu" in coord:
            parts.append(f"CPU {coord['cpu']} PID {coord.get('pid', '?')}")

        # Call Trace 栈：从告警行往后找（内核在告警与栈之间会插若干行）
        frames = parse_call_trace(lines, n - 1, max_frames=24)
        extra: list[tuple] = []
        if frames:
            # 内核按「内层在前」打印栈，所以业务/驱动帧在**栈底**。
            # 反转成「外层在前」后，从最外层往里找第一个非内核入口帧
            # —— 那就是"是谁调用到了出问题的内核路径"。
            entry = _find_call_entry(frames)
            if entry:
                parts.append(f"调用入口帧 {entry[0]}+{entry[1]}（行 {entry[3]}）")
            else:
                parts.append("调用栈（未区分出入口帧）")
            # 展示时按外层在前（与常规 backtrace 阅读方向一致）
            syms = " ← ".join(f[0] for f in reversed(frames[:6]))
            parts.append(f"调用栈（外→内）{syms}")
            # 证据行取栈底几帧（最接近业务代码的那些）
            for sym, off, size, ln in reversed(frames[-4:]):
                if ln not in hit_lines:
                    extra.append((ln, lines[ln - 1].strip()))
            extra.sort(key=lambda x: x[0])
        else:
            parts.append("（未捕获到 Call Trace 段）")
        return "  |  ".join(parts), extra
    return "", []


def _find_call_entry(frames: list[tuple]) -> tuple | None:
    """从调用栈里定位「调用入口帧」。

    输入是内核原始顺序（**内层在前**）。返回栈底第一个既不是 WARN 样板帧、
    也不是通用内核入口帧的帧 —— 它代表"谁调用进来触发了这条路径"。

    为什么不能简单取栈顶：栈顶是 dump_stack_lvl / __warn 这类样板，
    每个告警都一样，没有信息量。
    为什么不能简单取栈底：栈底是 do_one_initcall / ret_from_fork 这类
    通用内核入口，也不指向具体代码。
    """
    for f in reversed(frames):
        sym = f[0]
        if _is_noise_frame(sym) or _is_core_entry_frame(sym):
            continue
        return f
    return None


def _is_noise_frame(sym: str) -> bool:
    """判断某个栈帧是否属于内核 WARN 机制的样板噪声。"""
    return any(sym.startswith(p) for p in _NOISE_FRAMES)


def _is_core_entry_frame(sym: str) -> bool:
    """判断某个栈帧是否属于通用内核入口（栈的最外层）。"""
    return any(sym.startswith(p) for p in _CORE_ENTRY_FRAMES)


def _quantify_overrun(lines: list[str], evidence: list[tuple]) -> tuple:
    """从 sector/limit 行算出超出的具体字节数。

    内核打印格式（两行）：
        [    4.446394] kworker/u8:0: attempt to access beyond end of device
        [    4.446394] sr0: rw=8912896, sector=3559948, nr_sectors = 8 limit=3379200

    返回 (量化描述, 补充证据行)
    """
    hit_lines = {n for n, _ in evidence}
    for n, _ in evidence:
        # 向后找 3 行（内核相邻打印），向前找 1 行兜底
        for delta in (1, 2, 3, -1):
            j = n + delta
            if j < 1 or j > len(lines) or j in hit_lines:
                continue
            m = _SECTOR_RE.search(lines[j - 1])
            if not m:
                continue
            sector = int(m.group(1))
            limit = int(m.group(2))
            if sector > limit:
                over = sector - limit
                detail = (f"目标扇区 {sector} > 介质上限 {limit}，"
                          f"超出 {over} 扇区 ≈ {over * 512 / 1024 / 1024:.1f} MiB")
                return detail, [(j, lines[j - 1].strip())]
    return "", []


def diagnose(log_path: str, rules: tuple | None = None) -> BootReport:
    """分析串口日志，产出启动阶段诊断报告。

    参数
    ----
    log_path : 串口日志路径
    rules    : 阶段规则表，默认用 x86（实测基线）。L4T 变体传 STAGE_RULES["l4t"]。
    """
    rules = rules or STAGE_RULES["x86"]
    rep = BootReport(log_path=log_path, rules=rules)

    try:
        with open(log_path, encoding="utf-8", errors="replace") as f:
            raw_lines = f.read().splitlines()
    except OSError as e:
        rep.diagnoses.append(Diagnosis(
            category="LOG_UNREADABLE",
            title="无法读取串口日志",
            nature="unknown",
            advice=f"检查文件是否存在且可读：{e}",
        ))
        return rep

    lines = [_strip_ansi(x) for x in raw_lines]
    rep.total_lines = len(lines)
    rep.hits = _find_stages(lines, rules)
    rep.stage_stalls = _find_stage_stalls(lines)
    rep.diagnoses = _classify(lines)

    # 最后一次内核时间戳推进（判断日志是否还在动）
    for raw in reversed(lines):
        ts = _parse_timestamp(raw)
        if ts is not None:
            rep.last_timestamp = ts
            break

    # 是否到达用户空间
    rep.reached_userspace = any(
        re.search(r"Reached target (graphical|multi-user)\.target", x) for x in lines
    ) or any(re.search(r"login:", x) for x in lines)

    # 兜底：没命中任何失败规则，但也没到达用户空间 → 无进展
    if not rep.diagnoses and not rep.reached_userspace:
        rep.diagnoses.append(Diagnosis(
            category="NO_PROGRESS",
            title="无明确失败特征，且未到达用户空间",
            nature="unknown",
            advice="日志里没有匹配到已知的失败特征，但系统也没走到用户空间。"
                   "这通常意味着进程在静默等待或饿死：需要在实验机内采集 ftrace "
                   "的 sched_wakeup→sched_switch 配对，定位到底卡在等什么。",
            evidence=[],
        ))

    return rep


# ---------------------------------------------------------------------------
# 渲染
# ---------------------------------------------------------------------------
def format_report(rep: BootReport, max_evidence: int = 6) -> str:
    """渲染成人类可读的报告。"""
    L: list[str] = []
    bar = "=" * 62
    L.append(bar)
    L.append(" 启动阶段诊断报告")
    L.append(bar)
    L.append(f" 日志: {rep.log_path}  ({rep.total_lines} 行)")
    if rep.last_timestamp is not None:
        L.append(f" 最后内核时间戳: {rep.last_timestamp:.3f}s")
    L.append("")

    # ---- 健康度（放最前面：这决定了后面所有结论怎么读）----
    health_mark = {
        "HEALTHY": "✓", "DEGRADED": "⚠", "BROKEN": "✗",
        "UNHEALTHY": "⚠", "UNKNOWN": "?",
    }.get(rep.health, "?")
    L.append("【系统健康度】")
    L.append(f"  {health_mark} {rep.health}  ({rep.health_cn})")
    if rep.health == "DEGRADED":
        L.append("     ⚠ 引导链路已走完（到达用户空间目标），但检测到硬失败特征。")
        L.append("       这类 ISO 用「是否到达 multi-user.target」来判定会误判为 PASS，")
        L.append("       必须结合硬失败特征一起判。")
    if rep.soft_failures and not rep.hard_failures:
        L.append("     ⚠ 未见硬失败，但内核报告了软告警（WARN/Oops）。")
        L.append("       WARN 不会中断启动 —— 只看「是否到达用户空间」同样会误判为 PASS。")
    L.append("")

    # ---- 内核告警坐标 ----
    coords = rep.warn_coordinates
    if coords:
        L.append("【内核告警坐标】")
        for c in coords:
            loc = f"{c.get('file', '?')}:{c.get('line', '?')}"
            sym = c.get("sym") or "?"
            off = f"+{c['off']}/{c.get('size') or '?'}" if c.get("off") else ""
            L.append(f"  ⚠ {loc}  {sym}{off}   (日志行 {c.get('line_no', '?')})")
        L.append("     坐标已由内核解码；+偏移 需与本次构建的 vmlinux/Module.symvers 对齐")
        L.append("")

    # ---- 阶段时间线 ----
    L.append("【阶段时间线】")
    if not rep.hits:
        L.append("  （未识别出任何阶段标记）")
    for h in rep.hits:
        L.append(f"  ✓ {h.stage.title:<16} {h.ts_str}  行 {h.line_no:<5} {h.text.strip()[:52]}")
    missing = rep.missing_stages
    if missing:
        L.append(f"  ✗ 未到达: {', '.join(s.title for s in missing)}")
    L.append("")

    # ---- 卡点定位 ----
    L.append("【卡点定位】")
    if rep.hits:
        last = rep.hits[-1]
        L.append(f"  最后成功阶段: {last.stage.title}  ({last.ts_str.strip()}, 行 {last.line_no})")
    else:
        L.append("  最后成功阶段: 无（连固件/引导标记都没出现）")
    if rep.stage_stalls:
        for st, ln, ctx in rep.stage_stalls:
            L.append(f"  ✗ 阶段卡住: {st}  (行 {ln} 起了步，未见 ok)")
            if ctx:
                L.append(f"      末条上下文: {ctx[:70]}")
    if rep.diagnoses:
        first = rep.diagnoses[0]
        if first.evidence:
            L.append(f"  首个失败点: 行 {first.evidence[0][0]}  {first.evidence[0][1][:60]}")
    L.append("")

    # ---- 根因判定 ----
    L.append("【根因判定】")
    if not rep.diagnoses:
        L.append("  ✓ 未发现失败特征")
    for d in rep.diagnoses:
        L.append(f"  ✗ {d.category}  [{d.nature_cn}]  {d.title}")
        if d.detail:
            L.append(f"      量化: {d.detail}")
        for n, t in d.evidence[:max_evidence]:
            L.append(f"      行 {n:<5} | {t[:76]}")
        if len(d.evidence) > max_evidence:
            L.append(f"      …… 另有 {len(d.evidence) - max_evidence} 条同类记录")
        L.append(f"      建议: {d.advice}")
        L.append("")

    # ---- 建议动作 ----
    if rep.diagnoses:
        L.append("【建议动作（按优先级）】")
        for i, d in enumerate(rep.diagnoses, 1):
            L.append(f"  {i}. [{d.nature_cn}] {d.title}")
            L.append(f"     → {d.advice}")
        L.append("")

    L.append(bar)
    return "\n".join(L)


def to_json(rep: BootReport) -> str:
    """Serialize BootReport to JSON string for programmatic consumption.    """
    return json.dumps(rep.to_dict(), ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# CLI: python3 -m core.bootdiag <serial.log>
# ---------------------------------------------------------------------------
def main(argv: Iterable[str] | None = None) -> int:
    """CLI 入口：python3 -m core.bootdiag <serial.log> [--platform x86|l4t]。

    退出码：0=健康，1=非致命失败（含软告警），2=有硬失败。
    """
    import argparse
    import shlex

    ap = argparse.ArgumentParser(description="YuchenOS 启动阶段诊断器")
    ap.add_argument("log", help="串口日志路径")
    ap.add_argument("--platform", choices=list(STAGE_RULES.keys()), default="x86",
                    help="平台变体（阶段规则表），默认 x86")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    ap.add_argument("--shell", action="store_true",
                    help="输出 shell 可 eval 的键值对（供回归脚本消费）")
    ap.add_argument("--evidence", type=int, default=6, help="每类最多显示几条证据")
    args = ap.parse_args(list(argv) if argv is not None else None)

    rep = diagnose(args.log, STAGE_RULES[args.platform])

    if args.shell:
        # 供 bash 直接 eval，避免在 shell 里反复解析 JSON
        vals = {
            "HEALTH": rep.health,
            "HEALTH_CN": rep.health_cn,
            "HARD": ",".join(d.category for d in rep.hard_failures) or "-",
            "SOFT": ",".join(d.category for d in rep.soft_failures) or "-",
            "CATEGORIES": ",".join(d.category for d in rep.diagnoses) or "-",
            "REACHED_USERSPACE": "1" if rep.reached_userspace else "0",
            "LAST_STAGE": (rep.last_ok_stage.stage.title if rep.last_ok_stage else "-"),
            "MISSING": ",".join(s.title for s in rep.missing_stages) or "-",
        }
        # 首个告警坐标：文件:行号 —— 给 CI/回归脚本一个可直接跳转的位置
        coords = rep.warn_coordinates
        vals["WARN_COORD"] = (
            f"{coords[0].get('file', '?')}:{coords[0].get('line', '?')}"
            if coords else "-"
        )
        for k, v in vals.items():
            print(f"{k}={shlex.quote(v)}")
        # 退出码语义：0=健康 1=非致命失败（含软告警） 2=有硬失败
        if rep.hard_failures:
            return 2
        return 1 if rep.diagnoses else 0

    if args.json:
        print(to_json(rep))
    else:
        print(format_report(rep, max_evidence=args.evidence))

    # 退出码：有硬失败返回 2，仅等条件/饥饿返回 1，正常返回 0
    if rep.hard_failures:
        return 2
    if rep.diagnoses:
        return 1
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
