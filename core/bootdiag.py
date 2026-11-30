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
   - 无进展（no progress）—— 日志不再推进，需要更深的追踪手段

注意（踩过的坑）
----------------
不要把某个平台变体的启动链路硬套到另一个变体上。本模块当前的阶段表是
**按 amd64 + GRUB2 + SeaBIOS 实测日志**建立的（YuchenOS-7.4.0-rc4）。
Jetson/aarch64（L4T）变体的链路是 BootROM→MB1→MB2→UEFI→L4TLauncher，
必须另建规则表，见 `STAGE_RULES_L4T`。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Iterable, List, Optional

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


# amd64 + GRUB2 + SeaBIOS（当前实测基线：YuchenOS-7.4.0-rc4-desktop-amd64）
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
        r"Kernel panic|Unable to handle kernel|Oops:|BUG:",
        "hard",
        "内核 panic。往前找最后一条非错误日志定位 panic 前的上下文；"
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
    FailureRule(
        "STARVATION",
        "调度停滞（抢不到 CPU）",
        r"scheduling stalled|hung_task|BUG: soft lockup|BUG: hung task|"
        r"rcu_.*detected stalls|soft lockup - CPU",
        "starvation",
        "某个 CPU 长时间得不到调度。需要在实验机内采集 ftrace 的 "
        "sched_wakeup→sched_switch 配对，定位「谁在等谁」；"
        "在容器/宿主侧采集无效，必须在 guest 内做。",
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
)


# ---------------------------------------------------------------------------
# 数据结构
# ---------------------------------------------------------------------------
@dataclass
class StageHit:
    """某阶段的命中记录。"""

    stage: Stage
    line_no: int        # 1-based 行号
    text: str           # 原始（清洗后）日志行
    timestamp: Optional[float]   # 内核时间戳（秒）

    @property
    def ts_str(self) -> str:
        return f"{self.timestamp:10.6f}s" if self.timestamp is not None else "       —— "


@dataclass
class Diagnosis:
    """一条失败结论。"""

    category: str
    title: str
    nature: str
    advice: str
    evidence: List[tuple] = field(default_factory=list)   # [(行号, 原文)]
    detail: str = ""                                          # 量化补充

    @property
    def nature_cn(self) -> str:
        return {
            "waiting": "等条件",
            "starvation": "抢不到 CPU",
            "hard": "硬失败",
            "unknown": "性质未知",
        }.get(self.nature, self.nature)


@dataclass
class BootReport:
    """一次完整的启动诊断结果。"""

    log_path: str = ""
    total_lines: int = 0
    hits: List[StageHit] = field(default_factory=list)
    diagnoses: List[Diagnosis] = field(default_factory=list)
    stage_stalls: List[tuple] = field(default_factory=list)   # [(stage, starting行号, 最后一条相关日志)]
    last_timestamp: Optional[float] = None
    reached_userspace: bool = False
    rules: tuple = ()          # 本次使用的阶段规则表（供 missing_stages 使用）

    # -- 便捷属性 ---------------------------------------------------------
    @property
    def last_ok_stage(self) -> Optional[StageHit]:
        """最后成功进入的阶段。"""
        return self.hits[-1] if self.hits else None

    @property
    def missing_stages(self) -> List[Stage]:
        got = {h.stage.name for h in self.hits}
        return [s for s in self.rules if s.name not in got]

    @property
    def hard_failures(self) -> List[Diagnosis]:
        return [d for d in self.diagnoses if d.nature == "hard"]

    @property
    def health(self) -> str:
        """系统健康度判定。

        这是本模块最关键的一个结论 —— **「引导完成」不等于「系统健康」**。

        实测案例（YuchenOS-7.4.0-rc4）：串口日志里明明出现了
        `Reached target multi-user.target`，systemd 也确实把 target 走到了，
        但 rootfs 所在介质有 88.3 MiB 的容量缺口，EXT4 I/O error 持续刷屏、
        十几个 systemd unit 启动失败。**只看「到达 multi-user.target」会把这个
        坏 ISO 判成 PASS。**

        DEGRADED 就是专门标记这类「引导链路走完、但系统在持续报错」的假阳性。
        """
        if self.hard_failures:
            return "DEGRADED" if self.reached_userspace else "BROKEN"
        if self.reached_userspace:
            return "HEALTHY"
        # 只有「明确的非致命失败」才算 UNHEALTHY；
        # NO_PROGRESS 性质是 unknown（判不出来），不该降级为 UNHEALTHY ——
        # 「不知道」和「明确不健康」是两回事，混淆会误导排查方向。
        if any(d.nature != "unknown" for d in self.diagnoses):
            return "UNHEALTHY"
        return "UNKNOWN"

    @property
    def health_cn(self) -> str:
        return {
            "HEALTHY": "健康",
            "DEGRADED": "引导完成但系统不健康",
            "BROKEN": "引导中断（有硬失败）",
            "UNHEALTHY": "未就绪（有非致命失败）",
            "UNKNOWN": "无法判定",
        }.get(self.health, self.health)

    def to_dict(self) -> dict:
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


def _parse_timestamp(line: str) -> Optional[float]:
    m = _TS_RE.match(line)
    return float(m.group(1)) if m else None


def _find_stages(lines: List[str], rules: tuple) -> List[StageHit]:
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

    hits: List[StageHit] = []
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


def _find_stage_stalls(lines: List[str]) -> List[tuple]:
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


def _classify(lines: List[str]) -> List[Diagnosis]:
    """按失败规则表分类。命中后收集该类别的全部证据行。"""
    out: List[Diagnosis] = []
    for rule in FAILURE_RULES:
        pat = re.compile(rule.pattern)
        extra = re.compile(rule.require) if rule.require else None
        evidence: List[tuple] = []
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
        out.append(Diagnosis(
            category=rule.category,
            title=rule.title,
            nature=rule.nature,
            advice=rule.advice,
            evidence=evidence,
            detail=detail,
        ))
    # 严重度排序：硬失败在前，性质未知的在后
    order = {"hard": 0, "starvation": 1, "waiting": 2, "unknown": 3}
    out.sort(key=lambda d: order.get(d.nature, 9))
    return out


def _quantify_overrun(lines: List[str], evidence: List[tuple]) -> tuple:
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


def diagnose(log_path: str, rules: tuple = None) -> BootReport:
    """分析串口日志，产出启动阶段诊断报告。

    参数
    ----
    log_path : 串口日志路径
    rules    : 阶段规则表，默认用 x86（实测基线）。L4T 变体传 STAGE_RULES["l4t"]。
    """
    rules = rules or STAGE_RULES["x86"]
    rep = BootReport(log_path=log_path, rules=rules)

    try:
        with open(log_path, "r", encoding="utf-8", errors="replace") as f:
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
    L: List[str] = []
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
    return json.dumps(rep.to_dict(), ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# CLI: python3 -m core.bootdiag <serial.log>
# ---------------------------------------------------------------------------
def main(argv: Optional[Iterable[str]] = None) -> int:
    import argparse
    import shlex
    import sys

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
            "CATEGORIES": ",".join(d.category for d in rep.diagnoses) or "-",
            "REACHED_USERSPACE": "1" if rep.reached_userspace else "0",
            "LAST_STAGE": (rep.last_ok_stage.stage.title if rep.last_ok_stage else "-"),
            "MISSING": ",".join(s.title for s in rep.missing_stages) or "-",
        }
        for k, v in vals.items():
            print(f"{k}={shlex.quote(v)}")
        # 退出码语义：0=健康 1=非致命失败 2=有硬失败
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
