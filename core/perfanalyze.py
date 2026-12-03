"""core/perfanalyze.py —— CPU 消耗形态分析器（等 CPU / 烧 CPU / 等 I/O）

把「进程占着 CPU 不放」和「进程想跑却拿不到 CPU」区分开。

问题来源
--------
《Linux 内核》第 27 章的一句话把这件事讲透了：

    「CPU 密集计算与 sleep 都占据墙上时间，task-clock 和软件采样看到的范围却不同。」

这句话是整个模块的支点。**墙钟时间（wall time）不区分"在算"和"在等"**，
两者都会把时间花掉。区分它们要靠 CPU 时间（task-clock）。

于是有了三条互斥的形态：

    形态        task-clock/墙钟   任务状态   含义
    ---------- --------------- --------- ------------------------------
    烧 CPU     ≈ 1.0            R         真的在算 —— 驱动/算法有问题
    等 CPU     ≈ 0.0            R         想跑但抢不到时间片（调度饥饿）
    等 I/O     ≈ 0.0            D         卡在不可中断 I/O（存储/驱动栈）

关键：**「等 CPU」和「烧 CPU」在墙钟上无法区分，只能靠 CPU 时间占比**。
只看 perf 的 "% CPU" 或只看进程状态都会误判：
  - 只看状态：R 既可能是烧 CPU 也可能是等 CPU（可运行 ≠ 在运行）
  - 只看 %CPU：一个 0% 的进程可能是算完了，也可能是被饿死了

与 traceanalyze 的分工
----------------------
    traceanalyze —— 用 sched_wakeup→sched_switch **配对**直接证明饥饿
                     （强证据：可运行 → 真拿到 CPU 的时间差）
    perfanalyze  —— 用 CPU 时间占比 **推断**形态
                     （弱证据：只能说明"没拿到 CPU"，不能证明"本该拿到"）

所以本模块的 starvation 结论一律标注为**待确认**，并指向 traceanalyze。
绝不能把「0% CPU」直接当成「被饿死了」—— 一个刚跑完的进程也是 0%。

零依赖
------
只用标准库。安装介质环境没有 perf 二进制、没有 pyperf、没有 /usr/bin/time。
因此本模块**不要求 perf 存在**：

  - 有 perf stat / perf report → 用它们（信息更全）
  - 没有 perf → 用 /proc/<pid>/stat 的 utime+stime 采样代替 task-clock
    （utime+stime 就是 task-clock 的内核侧来源，完全等价）

设计原则
--------
1. **证据链**：每条结论指回原始文本的行号。
2. **不伪造**：缺数据就报 NO_DATA，绝不用 0 代替缺失值。
3. **区分强度**：推断出来的 starvation 明确标注「待确认」，
   确认路径指向 traceanalyze 的配对分析。
"""

from __future__ import annotations

import contextlib
import json
import re
from collections.abc import Iterable
from dataclasses import dataclass, field

# ---------------------------------------------------------------------------
# 判定结论
# ---------------------------------------------------------------------------
# CPU_BOUND  烧 CPU：CPU 时间占比高，进程真的在算
# STARVED    等 CPU：状态可运行但 CPU 时间占比极低（**推断，待确认**）
# IO_WAIT    等 I/O：状态为 D（不可中断睡眠）
# IDLE       空闲：几乎不消耗 CPU，也没卡住
# NO_DATA    证据不足，不能下结论
VERDICTS = ("CPU_BOUND", "STARVED", "IO_WAIT", "IDLE", "NO_DATA")


# ---------------------------------------------------------------------------
# perf stat 解析
# ---------------------------------------------------------------------------
# perf stat 的输出（标准格式，事件名在单位之后）：
#     1,000.00 msec task-clock:u     #  1.05 CPUs
#     2,500.00 msec cpu-clock:u
# 旧探针格式（数字直接相邻）：
#     1.000000689 task-clock:u
# 两种都支持：先尝试「数字 + 单位 + 事件名」（标准），再回退「数字 + 事件名」。
_RE_STAT_EVENT = re.compile(
    r"(?P<raw>\d[\d,]*(?:\.\d+)?)\s+"
    r"(?:(?P<unit>msec|usec|nsec|sec|ms|ns|us)\s+)?"
    r"(?P<event>[A-Za-z][\w]*(?:[-:][\w-]+)*)"
)

# "0.00% CPU" / "12.34% CPU"
_RE_STAT_CPU_PCT = re.compile(r"(\d+(?:\.\d+)?)%\s+CPU(?!\w)")

# "0.00 sec elapsed" / "1.23 seconds elapsed"
_RE_STAT_ELAPSED = re.compile(r"(\d+(?:\.\d+)?)\s+(?:sec|seconds)\s+elapsed")

# 事件默认单位（perf 未显式给出单位时）
_DEFAULT_UNIT = {
    "task-clock": "sec",
    "cpu-clock": "sec",
    "context-switches": "",
    "page-faults": "",
    "cycles": "",
    "instructions": "",
    "branch-misses": "",
}


def _to_ms(value: float, unit: str) -> float:
    """把 perf 事件值换算成毫秒。"""
    u = (unit or "").lower()
    if u in ("sec", "s", ""):
        # 无单位：按 perf 习惯，task-clock/cpu-clock 默认秒
        return value * 1000.0
    if u in ("msec", "ms"):
        return value
    if u in ("usec", "us"):
        return value / 1000.0
    if u in ("nsec", "ns"):
        return value / 1000000.0
    return value


def _parse_event_name(raw: str) -> str:
    """事件名归一化：去掉 :u / :k 权限后缀，转小写。"""
    e = raw.strip().lower()
    if ":" in e:
        e = e.split(":", 1)[0]
    return e


# ---------------------------------------------------------------------------
# perf report 解析
# ---------------------------------------------------------------------------
# perf report 的表头（perf 版本间会变，列名也可能不同）：
#     # Overhead  Command   Shared Object  Symbol
#     # ------------  ------  ---------------  --------
#     99.05%      1.000      hot_loop       [hotspot]
#
# 用表头的列位置切片，比按固定列序猜要稳（不同 perf 版本列数不同）。
_RE_REPORT_HEADER = re.compile(r"^#\s*Overhead\b.*$", re.M)


def _parse_report(text: str) -> tuple:
    """解析 perf report --stdio 输出。

    返回 (samples, hotspots, evidence_lines)
      samples  : "# Samples: N of event 'cpu-clock'" 里的 N
      hotspots : [(符号, 开销百分比, 样本数, 行号)]
      evidence : [(行号, 原文)]
    """
    samples = None
    m = re.search(r"#\s*Samples:\s*(\d+)\s+of event\s+'([^']+)'", text)
    if m:
        samples = int(m.group(1))
        sample_event = m.group(2)
    else:
        sample_event = ""

    hotspots: list[tuple] = []
    evidence: list[tuple] = []

    # 定位表头行号
    header_idx = None
    for i, line in enumerate(text.splitlines(), 1):
        if _RE_REPORT_HEADER.match(line):
            header_idx = i
            break
    if header_idx is None:
        return samples, hotspots, evidence

    header_line = text.splitlines()[header_idx - 1]
    # 列起始位置（用 "#" 之后的表头文字对齐）
    body = header_line.lstrip("#").strip()
    cols: list[tuple] = []   # (name, start)
    pos = 0
    for token in re.finditer(r"\S+", body):
        cols.append((token.group(0), token.start()))
    if not cols:
        return samples, hotspots, evidence

    lines = text.splitlines()
    for i in range(header_idx, len(lines)):
        raw = lines[i]
        if not raw.strip() or raw.startswith("#"):
            continue
        # 按列位置切片
        cells: list[str] = []
        for j, (name, start) in enumerate(cols):
            end = cols[j + 1][1] if j + 1 < len(cols) else len(raw)
            cells.append(raw[start:end].strip())
        if len(cells) < 2:
            continue
        pct_txt = cells[0].replace("%", "")
        try:
            pct = float(pct_txt)
        except ValueError:
            continue
        # 最后一列通常是 Symbol；倒数第二列是 Shared Object
        # perf 会在符号前加命名空间标记：[.] user 空间 / [k] 内核，
        # 它不是符号名本身，剥掉才利于后续匹配。
        symbol = cells[-1] if cells[-1] else ""
        symbol = re.sub(r"^\[\.\]\s*", "", symbol)
        symbol = re.sub(r"^\[k\]\s*", "", symbol)
        if not symbol:
            continue
        # 样本数：Command 列可能是数字（perf 把次数放那儿）
        count = 0
        for c in cells[1:-1]:
            try:
                count = int(float(c.replace(",", "")))
                break
            except ValueError:
                continue
        hotspots.append((symbol, pct, count, i + 1))
        evidence.append((i + 1, raw.strip()))

    return samples, hotspots, evidence


# ---------------------------------------------------------------------------
# /proc 任务采样解析
# ---------------------------------------------------------------------------
# 本模块自有的采样格式（由 guest 侧探针产出）：
#     ROUND=1
#     TASK pid=1234 comm=systemd state=R utime=120 stime=340
#     ...
#     ROUND=2
#     TASK pid=1234 comm=systemd state=R utime=180 stime=360
#     ELAPSED_MS=1000
#
# 也接受原生 /proc/<pid>/stat 形态（状态字符在最后一个 ')' 之后）：
#     1234 (systemd) R 1 1234 0 0 0 -1 4194560 ...
#     ^ 这里 utime/stime 在第 14/15 字段（1-based）

_RE_ROUND = re.compile(r"^\s*ROUND\s*=\s*(\d+)\s*$")
_RE_TASK = re.compile(
    r"^\s*TASK\s+pid=(\d+)\s+comm=(\S+)\s+state=(\S+)\s+"
    r"utime=(\d+)\s+stime=(\d+)\s*$"
)
_RE_ELAPSED = re.compile(r"^\s*ELAPSED_MS\s*=\s*(\d+)\s*$")

# 原生 /proc/<pid>/stat：pid (comm) state ...
_RE_PROC_STAT = re.compile(r"^\s*(\d+)\s+\((.*)\)\s+(\S)\s+(.*)$")


@dataclass
class TaskSample:
    """某个任务在某一轮采样中的状态。"""
    pid: int
    comm: str
    state: str        # R / S / D / Z / T ...
    utime: int = 0    # 用户态 CPU 时间（clock ticks）
    stime: int = 0    # 内核态 CPU 时间（clock ticks）

    @property
    def cpu_ticks(self) -> int:
        """该任务累计消耗的 CPU 时间（utime+stime，clock ticks）。"""
        return self.utime + self.stime


@dataclass
class PerfReport:
    """一次 CPU 消耗形态分析的完整结果。"""
    # -- perf stat 来源 --
    events: dict = field(default_factory=dict)          # 事件名 -> 原始值
    task_clock_ms: float | None = None
    cpu_util_pct: float | None = None
    elapsed_sec: float | None = None
    context_switches: int | None = None
    page_faults: int | None = None

    # -- perf report 来源 --
    samples: int | None = None
    sample_event: str = ""
    hotspots: list[tuple] = field(default_factory=list)  # (符号, %, 样本数, 行号)

    # -- /proc 采样来源 --
    rounds: list[dict] = field(default_factory=list)      # [{pid: TaskSample}]
    sampled_elapsed_ms: float | None = None
    states: dict = field(default_factory=dict)            # 状态字符 -> 出现次数

    # -- 结论 --
    verdict: str = "NO_DATA"
    reasons: list[str] = field(default_factory=list)
    evidence: list[tuple] = field(default_factory=list)
    problems: list[dict] = field(default_factory=list)

    # -- 便捷属性 --
    @property
    def has_data(self) -> bool:
        """是否拿到了任何证据（perf 事件/热点符号/任务采样任一非空）。"""
        return bool(self.events or self.hotspots or self.rounds)

    @property
    def util_ratio(self) -> float | None:
        """CPU 时间占墙钟时间的比例。

        perf stat 路径：task-clock / (elapsed)
        /proc 采样路径：ΣΔutime+stime / (elapsed_ticks)

        ≈1.0 → 烧 CPU；≈0 → 没拿到 CPU
        """
        if self.task_clock_ms is not None and self.elapsed_sec:
            return self.task_clock_ms / (self.elapsed_sec * 1000.0)
        if self.rounds and len(self.rounds) >= 2 and self.sampled_elapsed_ms:
            # 取两轮之间的 CPU 时间增量。
            # 关键：增量 == 0 也要返回 0.0，而不是 None ——
            # 「任务可运行但 CPU 时间一点没涨」正是"等 CPU"的最强证据。
            # 只有当两轮里**没有任何可配对的 pid**时才返回 None。
            delta_ticks = 0
            matched = False
            for pid, s2 in self.rounds[-1].items():
                s1 = self.rounds[0].get(pid)
                if s1 is None:
                    continue
                matched = True
                d = s2.cpu_ticks - s1.cpu_ticks
                if d > 0:
                    delta_ticks += d
            if matched:
                return delta_ticks / self.sampled_elapsed_ms
        return None

    @property
    def top_hotspots(self) -> list[tuple]:
        """开销最高的前 N 个热点符号。"""
        return sorted(self.hotspots, key=lambda h: -h[1])[:5]

    @property
    def state_breakdown(self) -> dict:
        """末轮的状态分布。"""
        if not self.rounds:
            return {}
        out: dict = {}
        for s in self.rounds[-1].values():
            out[s.state] = out.get(s.state, 0) + 1
        return out

    def to_dict(self) -> dict:
        """把报告序列化成 dict（hotspots 取 top 5，evidence 行号/原文转成可 JSON 化的结构）。"""
        return {
            "verdict": self.verdict,
            "verdict_cn": self.verdict_cn,
            "reasons": self.reasons,
            "util_ratio": self.util_ratio,
            "cpu_util_pct": self.cpu_util_pct,
            "task_clock_ms": self.task_clock_ms,
            "elapsed_sec": self.elapsed_sec,
            "samples": self.samples,
            "sample_event": self.sample_event,
            "events": self.events,
            "context_switches": self.context_switches,
            "page_faults": self.page_faults,
            "states": self.state_breakdown,
            "hotspots": [
                {"symbol": s, "overhead_pct": p, "samples": c, "line": ln}
                for s, p, c, ln in self.top_hotspots
            ],
            "evidence": [{"line": n, "text": t} for n, t in self.evidence],
            "problems": self.problems,
        }

    @property
    def verdict_cn(self) -> str:
        """判定结论的中文说明（CPU_BOUND/STARVED/IO_WAIT/IDLE/NO_DATA 的语义化文案）。"""
        return {
            "CPU_BOUND": "烧 CPU（进程真的在算）",
            "STARVED": "等 CPU（可运行但没拿到时间片，待确认）",
            "IO_WAIT": "等 I/O（卡在不可中断睡眠）",
            "IDLE": "空闲（几乎不消耗 CPU）",
            "NO_DATA": "证据不足",
        }.get(self.verdict, self.verdict)


# ---------------------------------------------------------------------------
# 解析入口
# ---------------------------------------------------------------------------
def parse_stat(text: str) -> PerfReport:
    """解析 perf stat 输出。"""
    rep = PerfReport()
    lines = text.splitlines()

    for i, line in enumerate(lines, 1):
        for m in _RE_STAT_EVENT.finditer(line):
            ev = _parse_event_name(m.group("event"))
            if not ev:
                continue
            try:
                raw = float(m.group("raw").replace(",", ""))
            except ValueError:
                continue
            unit = m.group("unit") or _DEFAULT_UNIT.get(ev, "")
            rep.events.setdefault(ev, raw)
            if ev == "task-clock":
                rep.task_clock_ms = _to_ms(raw, unit)
            elif ev == "cpu-clock":
                rep.events.setdefault("cpu-clock-ms", _to_ms(raw, unit))
            elif ev == "context-switches":
                rep.context_switches = int(raw)
            elif ev == "page-faults":
                rep.page_faults = int(raw)

        m2 = _RE_STAT_CPU_PCT.search(line)
        if m2:
            rep.cpu_util_pct = float(m2.group(1))
        m3 = _RE_STAT_ELAPSED.search(line)
        if m3:
            rep.elapsed_sec = float(m3.group(1))

    return rep


def parse_report(text: str) -> PerfReport:
    """解析 perf report --stdio 输出。"""
    rep = PerfReport()
    samples, hotspots, evidence = _parse_report(text)
    rep.samples = samples
    rep.hotspots = hotspots
    rep.evidence = evidence
    m = re.search(r"#\s*Samples:\s*\d+\s+of event\s+'([^']+)'", text)
    if m:
        rep.sample_event = m.group(1)
    return rep


def parse_proc_samples(text: str) -> PerfReport:
    """解析探针产出的 /proc 任务采样（两轮 + 时间差）。

    同时兼容原生 /proc/<pid>/stat 行。
    """
    rep = PerfReport()
    rounds: list[dict] = []
    cur: dict = {}
    for i, line in enumerate(text.splitlines(), 1):
        m = _RE_ROUND.match(line)
        if m:
            if cur:
                rounds.append(cur)
            cur = {}
            continue
        m = _RE_ELAPSED.match(line)
        if m:
            rep.sampled_elapsed_ms = float(m.group(1))
            continue
        m = _RE_TASK.match(line)
        if m:
            cur[int(m.group(1))] = TaskSample(
                pid=int(m.group(1)),
                comm=m.group(2),
                state=m.group(3),
                utime=int(m.group(4)),
                stime=int(m.group(5)),
            )
            continue
        # 原生 /proc/<pid>/stat
        m = _RE_PROC_STAT.match(line)
        if m:
            rest = m.group(4).split()
            # 字段：state 已单独捕获；rest 从 ppid 开始
            # utime=第14字段, stime=第15字段（1-based 全量）
            # 全量：pid(1) comm(2) state(3) ppid(4) ... utime(14) stime(15)
            # rest[0]=ppid(4) → utime 在 rest[10], stime 在 rest[11]
            if len(rest) >= 12:
                with contextlib.suppress(ValueError):
                    cur[int(m.group(1))] = TaskSample(
                        pid=int(m.group(1)),
                        comm=m.group(2),
                        state=m.group(3),
                        utime=int(rest[10]),
                        stime=int(rest[11]),
                    )
    if cur:
        rounds.append(cur)

    rep.rounds = rounds
    if rounds:
        rep.states = {}
        for s in rounds[-1].values():
            rep.states[s.state] = rep.states.get(s.state, 0) + 1
    return rep


def analyze(stat_text: str = "", report_text: str = "",
            proc_text: str = "") -> PerfReport:
    """综合三类来源，给出 CPU 消耗形态判定。"""
    rep = PerfReport()

    if stat_text:
        a = parse_stat(stat_text)
        for k, v in a.events.items():
            rep.events.setdefault(k, v)
        rep.task_clock_ms = a.task_clock_ms
        rep.cpu_util_pct = a.cpu_util_pct
        rep.elapsed_sec = a.elapsed_sec
        rep.context_switches = a.context_switches
        rep.page_faults = a.page_faults

    if report_text:
        b = parse_report(report_text)
        rep.samples = b.samples
        rep.sample_event = b.sample_event
        rep.hotspots = b.hotspots
        rep.evidence = b.evidence

    if proc_text:
        c = parse_proc_samples(proc_text)
        rep.rounds = c.rounds
        rep.sampled_elapsed_ms = c.sampled_elapsed_ms
        rep.states = c.states

    _decide(rep)
    return rep


def _decide(rep: PerfReport) -> None:
    """给出最终判定。

    判定顺序（不可换）：
      1. 有数据吗？没有 → NO_DATA
      2. 状态是 D 吗？   → IO_WAIT（不可中断睡眠，先看存储栈）
      3. CPU 占比高吗？   → CPU_BOUND（真的在算）
      4. 状态可运行且占比极低 → STARVED（**推断，待确认**）
      5. 否则 → IDLE
    """
    if not rep.has_data:
        rep.verdict = "NO_DATA"
        rep.reasons.append("没有任何 perf / 任务采样数据，无法判定 CPU 消耗形态")
        return

    util = rep.util_ratio
    states = rep.state_breakdown
    total = sum(states.values()) if states else 0
    d_count = states.get("D", 0)
    r_count = states.get("R", 0)

    # 1) D 状态：卡在不可中断 I/O
    if total and d_count and d_count >= max(1, total * 0.5):
        rep.verdict = "IO_WAIT"
        rep.reasons.append(
            f"{d_count}/{total} 个任务处于 D 状态（不可中断睡眠）—— "
            f"卡在 I/O 路径，不是抢不到 CPU，也不是在烧 CPU"
        )
        rep.reasons.append(
            "排查方向：块设备/驱动栈（看 I/O error、blk_update_request、"
            "底层设备超时），不要往调度方向查"
        )
        return

    # 2) CPU 占比高 → 烧 CPU
    if util is not None and util >= 0.5:
        rep.verdict = "CPU_BOUND"
        rep.reasons.append(
            f"CPU 时间占墙钟 {util * 100:.1f}%（≥50%）—— 进程确实在执行，"
            f"是**烧 CPU** 而不是等 CPU"
        )
        if rep.top_hotspots:
            hot = "、".join(f"{s} {p:.1f}%" for s, p, _, _ in rep.top_hotspots[:3])
            rep.reasons.append(f"热点符号: {hot}")
            rep.reasons.append(
                "排查方向：热点函数的实现（死循环 / 忙等 / 复杂度爆炸）"
            )
        return

    # 3) 状态可运行但 CPU 占比极低 → 等 CPU（推断，待确认）
    if util is not None and util < 0.1 and total and r_count:
        rep.verdict = "STARVED"
        rep.reasons.append(
            f"{r_count} 个任务状态为 R（可运行）但 CPU 时间仅占墙钟 "
            f"{util * 100:.1f}% —— 形态上像**等 CPU**"
        )
        rep.reasons.append(
            "⚠ 这是**推断**不是证明：0% CPU 也可能只是进程刚跑完。"
            "确认路径：在 guest 内采 ftrace，做 sched_wakeup→sched_switch 配对"
            "（python3 -m core.traceanalyze），看唤醒到切入的时间差"
        )
        return

    # 4) perf stat 说 CPU 占用高（没有 /proc 采样时用这个）
    if rep.cpu_util_pct is not None and rep.cpu_util_pct >= 50:
        rep.verdict = "CPU_BOUND"
        rep.reasons.append(
            f"perf stat 报告 CPU 占用 {rep.cpu_util_pct:.1f}%（≥50%）—— 烧 CPU"
        )
        if rep.top_hotspots:
            hot = "、".join(f"{s} {p:.1f}%" for s, p, _, _ in rep.top_hotspots[:3])
            rep.reasons.append(f"热点符号: {hot}")
        return

    # 5) 兜底
    if util is not None:
        rep.verdict = "IDLE"
        rep.reasons.append(
            f"CPU 时间占墙钟 {util * 100:.1f}%，既不烧 CPU 也不像被饿死"
        )
        return

    rep.verdict = "NO_DATA"
    rep.reasons.append("有采样但不足以计算 CPU 时间占比，无法判定形态")


# ---------------------------------------------------------------------------
# 渲染
# ---------------------------------------------------------------------------
def format_report(rep: PerfReport, max_evidence: int = 8) -> str:
    """把报告渲染成人类可读文本（形态判定、判定依据、热点符号与数据问题）。"""
    L: list[str] = []
    bar = "=" * 62
    L.append(bar)
    L.append(" CPU 消耗形态分析")
    L.append(bar)

    mark = {"CPU_BOUND": "🔥", "STARVED": "⏳", "IO_WAIT": "💾",
            "IDLE": "💤", "NO_DATA": "?"}.get(rep.verdict, "?")
    L.append(f" {mark} 形态判定: {rep.verdict}  ({rep.verdict_cn})")
    L.append("")

    if rep.util_ratio is not None:
        L.append(f" CPU 时间 / 墙钟 = {rep.util_ratio * 100:.2f}%")
    if rep.cpu_util_pct is not None:
        L.append(f" perf stat CPU 占用: {rep.cpu_util_pct:.2f}%")
    if rep.task_clock_ms is not None:
        L.append(f" task-clock: {rep.task_clock_ms:.2f} ms")
    if rep.elapsed_sec is not None:
        L.append(f" 墙钟时长: {rep.elapsed_sec:.3f} s")
    if rep.context_switches is not None:
        L.append(f" 上下文切换: {rep.context_switches}")
    if rep.samples is not None:
        L.append(f" 采样数: {rep.samples}  (事件: {rep.sample_event or '?'})")
    if rep.state_breakdown:
        L.append(" 任务状态分布: "
                 + "  ".join(f"{k}={v}" for k, v in sorted(rep.state_breakdown.items())))
    L.append("")

    L.append("【判定依据】")
    if not rep.reasons:
        L.append("  （无）")
    for r in rep.reasons:
        L.append(f"  · {r}")
    L.append("")

    if rep.top_hotspots:
        L.append("【热点符号】")
        for sym, pct, cnt, ln in rep.top_hotspots:
            extra = f" 样本 {cnt}" if cnt else ""
            L.append(f"  {pct:6.2f}%  {sym}{extra}   (行 {ln})")
        L.append("")

    if rep.problems:
        L.append("【数据问题】")
        for p in rep.problems:
            L.append(f"  ⚠ {p.get('kind')}: {p.get('detail')}")
        L.append("")

    L.append(bar)
    return "\n".join(L)


def to_json(rep: PerfReport) -> str:
    """把报告序列化成缩进 2 的 JSON 字符串。"""
    return json.dumps(rep.to_dict(), ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# CLI: python3 -m core.perfanalyze --stat=... --report=... --proc=...
# ---------------------------------------------------------------------------
def main(argv: Iterable[str] | None = None) -> int:
    """CLI 入口：读取 --stat/--report/--proc 三类来源后按 --json/--shell/文本输出。

    退出码：0=健康形态 1=待确认/异常 2=无数据。
    """
    import argparse
    import shlex
    import sys

    ap = argparse.ArgumentParser(description="YuchenOS CPU 消耗形态分析器")
    ap.add_argument("--stat", help="perf stat 输出文件")
    ap.add_argument("--report", help="perf report --stdio 输出文件")
    ap.add_argument("--proc", help="任务采样文件（探针产出）")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    ap.add_argument("--shell", action="store_true",
                    help="输出 shell 可 eval 的键值对")
    args = ap.parse_args(list(argv) if argv is not None else None)

    def read(p: str | None) -> str:
        if not p:
            return ""
        try:
            with open(p, encoding="utf-8", errors="replace") as f:
                return f.read()
        except OSError as e:
            print(f"读取失败: {e}", file=sys.stderr)
            return ""

    rep = analyze(read(args.stat), read(args.report), read(args.proc))

    if args.shell:
        vals = {
            "PERF_VERDICT": rep.verdict,
            "PERF_VERDICT_CN": rep.verdict_cn,
            "PERF_UTIL": (f"{rep.util_ratio:.4f}" if rep.util_ratio is not None else "-"),
            "PERF_CPU_PCT": (f"{rep.cpu_util_pct:.2f}"
                             if rep.cpu_util_pct is not None else "-"),
            "PERF_SAMPLES": (str(rep.samples) if rep.samples is not None else "-"),
            "PERF_HOTSPOTS": ",".join(s for s, _, _, _ in rep.top_hotspots) or "-",
            "PERF_STATES": ",".join(f"{k}={v}" for k, v in
                                    sorted(rep.state_breakdown.items())) or "-",
        }
        for k, v in vals.items():
            print(f"{k}={shlex.quote(v)}")
        # 退出码：0=健康形态 1=待确认/异常 2=无数据
        if rep.verdict == "NO_DATA":
            return 2
        if rep.verdict in ("STARVED", "IO_WAIT", "CPU_BOUND"):
            return 1
        return 0

    if args.json:
        print(to_json(rep))
    else:
        print(format_report(rep))

    if rep.verdict == "NO_DATA":
        return 2
    if rep.verdict in ("STARVED", "IO_WAIT", "CPU_BOUND"):
        return 1
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
