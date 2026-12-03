"""core/traceanalyze.py —— 运行时调度证据分析器

把「日志说卡住了」升级成「**证据说谁在等谁**」。

来源与动机
----------
本模块的方法论来自《Linux 内核》系列教程第 26 章（ftrace 与 trace-cmd）：
从切换事件读时间线。核心洞察是：

    只采 sched_switch 会丢掉从可运行到真正运行之间的起点。
    必须把 sched_wakeup（唤醒 = 变为可运行）与 sched_switch（切入 = 真正运行）
    按 PID 配对，才能还原「谁在等谁」。

对应实验仓 `courses/26/guest.sh` 的做法：
    trace-cmd record -o /tmp/course-trace.dat -e sched:sched_switch sleep 1
    trace-cmd report -i /tmp/course-trace.dat > /tmp/trace-report.txt

设计原则
--------
1. **零依赖**：只用标准库。安装介质环境没有 trace-cmd，本模块负责**消费**
   已经采到的 trace-cmd 报告文本，而不是去采集。
2. **证据先行**：每条结论指回 trace 报告的原始行号。
3. **配对优先于计数**：单独统计 sched_switch 次数没有意义 ——
   必须看「唤醒后多久被切入」「有没有唤醒但一直没切入」。
4. **区分两种卡**：
   - **饥饿（starvation）**：被唤醒过，但长时间没被切入 → CPU 抢不到
   - **等待（waiting）**：连唤醒都没有 → 在等条件（设备/依赖）

这与 `core/bootdiag.py` 的失败性质分类（waiting / starvation）严格对齐：
bootdiag 从**串口日志**判断性质，traceanalyze 从**调度事件**给出证据。
两者互补：日志说「可能是 starvation」，trace 报告说「确实是 starvation，
且是 PID 1234 在等」。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

# ---------------------------------------------------------------------------
# trace-cmd report 的行格式（实测 trace-cmd 2.x）
#
#   <任务名>-<pid>  [cpu]  <时间戳>: <事件>: <字段> ...
#   systemd-1     [000]  12345.678901: sched_switch:         prev_comm=systemd prev_pid=1 prev_prio=120 prev_state=S ==> next_comm=swapper/0 next_pid=0 next_prio=120
#   <...>-1234    [002]  12346.000000: sched_wakeup:         comm=foo pid=1234 prio=120 target_cpu=002
#
# 注意两点（踩过的坑）：
#   ① 事件名后面是冒号再空格，不是空格。
#   ② 时间戳是「自启动以来的秒数」，浮点。
# ---------------------------------------------------------------------------

_RE_TASK = re.compile(
    r"^\s*(?P<comm>[-\w.\[\]()]+?)-(?P<pid>\d+)\s+"
    r"\[(?P<cpu>\d+)\]\s+"
    r"(?P<ts>\d+\.\d+):\s+"
    r"(?P<event>[\w:]+):\s*(?P<rest>.*)$"
)

# sched_switch 的 prev/next 字段
# 注意 comm 里可能含 '/'（如 swapper/0、kworker/0:1）或 ':'（如 kworker/u8:0）
_RE_SWITCH = re.compile(
    r"prev_comm=(?P<prev_comm>\S+)\s+"
    r"prev_pid=(?P<prev_pid>\d+)\s+"
    r"prev_prio=(?P<prev_prio>\d+)\s+"
    r"prev_state=(?P<prev_state>\S+)\s+"
    r"==>\s+"
    r"next_comm=(?P<next_comm>\S+)\s+"
    r"next_pid=(?P<next_pid>\d+)\s+"
    r"next_prio=(?P<next_prio>\d+)"
)

# sched_wakeup / sched_wakeup_new 的字段
_RE_WAKEUP = re.compile(
    r"comm=(?P<comm>\S+)\s+"
    r"pid=(?P<pid>\d+)\s+"
    r"prio=(?P<prio>\d+)"
)


@dataclass
class TraceEvent:
    """一条调度事件。"""
    kind: str        # "switch" | "wakeup"
    line_no: int     # 1-based 行号（在 trace 报告里）
    timestamp: float
    cpu: int
    pid: int         # 事件主体 PID
    comm: str
    # switch 专用
    prev_pid: int = 0
    next_pid: int = 0
    prev_state: str = ""

    @property
    def ts_str(self) -> str:
        """时间戳的展示格式（保留 6 位小数 + s 后缀）。"""
        return f"{self.timestamp:.6f}s"


@dataclass
class Pairing:
    """一次「唤醒 → 切入」配对。"""
    pid: int
    comm: str
    wakeup_line: int
    switch_line: int
    wakeup_ts: float
    switch_ts: float
    wait_seconds: float      # 从唤醒到真正运行的等待时长

    @property
    def wait_ms(self) -> float:
        """等待时长换算成毫秒（wait_seconds × 1000）。"""
        return self.wait_seconds * 1000.0


@dataclass
class TraceReport:
    """一次调度事件分析的完整结果。"""
    source: str = ""
    total_lines: int = 0
    parsed_lines: int = 0
    switches: list[TraceEvent] = field(default_factory=list)
    wakeups: list[TraceEvent] = field(default_factory=list)
    pairings: list[Pairing] = field(default_factory=list)
    unmatched_wakeups: list[TraceEvent] = field(default_factory=list)
    problems: list[dict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    # -- 便捷属性 ---------------------------------------------------------
    @property
    def starved_pids(self) -> list[tuple[int, str, float]]:
        """被唤醒但长时间没被切入的 PID（饥饿嫌疑）。

        返回 [(pid, comm, 最长等待秒数)]
        """
        agg: dict[int, tuple[str, float]] = {}
        for p in self.pairings:
            if p.wait_seconds < _STARVE_THRESHOLD:
                continue
            cur = agg.get(p.pid)
            if cur is None or p.wait_seconds > cur[1]:
                agg[p.pid] = (p.comm, p.wait_seconds)
        return [(pid, comm, w) for pid, (comm, w) in sorted(agg.items(), key=lambda x: -x[1][1])]

    @property
    def never_scheduled(self) -> list[tuple[int, str, float]]:
        """被唤醒过但**从未**被切入的 PID。

        语义边界（重要，别误用）：
        ─────────────────────────────────────────────────────────────
        这**不等于**「被抢了 CPU」。

        - 被唤醒 → 从未切入 → 说明它可运行了却一次都没拿到 CPU。
          这是**饥饿**（starvation）的硬证据。
        - 但如果这个进程**本来就还没轮到**（采样窗口太短、它排在队尾），
          也可能是正常的排队。

        所以：出现在这里 → 一定「可运行但未运行」；
        是否构成饥饿，要结合 starved_pids 的等待时长一起看。
        一个 PID 若**曾经**运行过、之后被唤醒却再没运行，
        那才是真正的「被抢占」。

        返回 [(pid, comm, 唤醒时间戳)]
        """
        switched = {e.next_pid for e in self.switches} | {e.prev_pid for e in self.switches}
        out = []
        seen = set()
        for w in self.wakeups:
            if w.pid in switched or w.pid in seen:
                continue
            seen.add(w.pid)
            out.append((w.pid, w.comm, w.timestamp))
        return out

    @property
    def preempted(self) -> list[tuple[int, str, float]]:
        """**曾经运行过**，之后被唤醒却再没被切入的 PID。

        这是最硬的饥饿证据 —— 它证明了这个进程本来能跑，
        现在被别的东西压住了。与 never_scheduled 的区别就在
        「之前是否运行过」。

        返回 [(pid, comm, 最后一次唤醒时间戳)]
        """
        ever_ran = {e.next_pid for e in self.switches} | {e.prev_pid for e in self.switches}
        last_wake: dict[int, TraceEvent] = {}
        for w in self.wakeups:
            last_wake[w.pid] = w
        out = []
        for pid, w in last_wake.items():
            if pid not in ever_ran:
                continue          # 从没运行过 → 不算被抢占
            # 唤醒时间晚于它最后一次被切入的时间 → 唤醒后一直没再跑
            ran_ts = [e.timestamp for e in self.switches
                      if e.next_pid == pid or e.prev_pid == pid]
            if ran_ts and w.timestamp > max(ran_ts):
                out.append((pid, w.comm, w.timestamp))
        out.sort(key=lambda x: x[2])
        return out

    @property
    def has_evidence(self) -> bool:
        """是否有足够的调度证据可支撑结论。"""
        return bool(self.switches or self.wakeups)

    @property
    def verdict(self) -> str:
        """调度层面的结论。

        HEALTHY    —— 调度正常，配对完整，无长等待
        STARVED    —— 存在明确的调度饥饿证据
        WAITING    —— 有唤醒但没切入，且不构成饥饿（可能是等条件）
        NO_DATA    —— 证据不足，不能下结论
        """
        if not self.has_evidence:
            return "NO_DATA"
        # 判定顺序很重要：
        # 1) 先看「曾经运行过、之后被唤醒却再没运行」—— 这是被抢占的硬证据
        if self.preempted:
            return "STARVED"
        # 2) 再看等待时长超阈值
        if self.starved_pids:
            return "STARVED"
        # 3) 从未运行过 + 从未被唤醒 → 单纯的等条件（设备没就绪等）
        if self.unmatched_wakeups:
            return "WAITING"
        return "HEALTHY"

    @property
    def verdict_cn(self) -> str:
        """判定结论的中文说明（HEALTHY/STARVED/WAITING/NO_DATA 的语义化文案）。"""
        return {
            "HEALTHY": "调度正常",
            "STARVED": "存在调度饥饿",
            "WAITING": "有等待未完成",
            "NO_DATA": "证据不足",
        }.get(self.verdict, self.verdict)

    def to_dict(self) -> dict:
        """把报告序列化成 dict（starved_pids/never_scheduled/pairings 均转成可 JSON 化的结构）。"""
        return {
            "source": self.source,
            "total_lines": self.total_lines,
            "parsed_lines": self.parsed_lines,
            "verdict": self.verdict,
            "verdict_cn": self.verdict_cn,
            "switch_count": len(self.switches),
            "wakeup_count": len(self.wakeups),
            "paired_count": len(self.pairings),
            "unmatched_wakeups": len(self.unmatched_wakeups),
            "starved_pids": [
                {"pid": pid, "comm": comm, "max_wait_seconds": round(w, 6)}
                for pid, comm, w in self.starved_pids
            ],
            "never_scheduled": [
                {"pid": pid, "comm": comm, "wakeup_ts": ts}
                for pid, comm, ts in self.never_scheduled
            ],
            "pairings": [
                {
                    "pid": p.pid,
                    "comm": p.comm,
                    "wakeup_line": p.wakeup_line,
                    "switch_line": p.switch_line,
                    "wait_seconds": round(p.wait_seconds, 6),
                }
                for p in self.pairings
            ],
            "problems": self.problems,
            "notes": self.notes,
        }


# 判定「长等待」的阈值（秒）。
# 依据：正常调度延迟在毫秒级；系统负载下的合理排队也可达数十毫秒。
# 超过 1 秒基本可以认为不是正常调度延迟。
_STARVE_THRESHOLD = 1.0


def _parse_line(raw: str, line_no: int) -> TraceEvent | None:
    """解析一行 trace-cmd report，命中调度事件则返回 TraceEvent。"""
    m = _RE_TASK.match(raw)
    if not m:
        return None
    event = m.group("event")
    rest = m.group("rest")

    if event == "sched_switch":
        sw = _RE_SWITCH.search(rest)
        if not sw:
            return None
        return TraceEvent(
            kind="switch",
            line_no=line_no,
            timestamp=float(m.group("ts")),
            cpu=int(m.group("cpu")),
            pid=int(sw.group("next_pid")),
            comm=sw.group("next_comm"),
            prev_pid=int(sw.group("prev_pid")),
            next_pid=int(sw.group("next_pid")),
            prev_state=sw.group("prev_state"),
        )

    if event in ("sched_wakeup", "sched_wakeup_new"):
        wk = _RE_WAKEUP.search(rest)
        if not wk:
            return None
        return TraceEvent(
            kind="wakeup",
            line_no=line_no,
            timestamp=float(m.group("ts")),
            cpu=int(m.group("cpu")),
            pid=int(wk.group("pid")),
            comm=wk.group("comm"),
        )

    return None


def analyze(trace_text: str, source: str = "") -> TraceReport:
    """分析 trace-cmd report 文本。

    参数
    ----
    trace_text : trace-cmd report 的输出文本（或 ftrace 的 trace 输出）
    source    : 来源标识（一般是文件路径），写进报告便于追溯
    """
    rep = TraceReport(source=source)
    lines = trace_text.splitlines()
    rep.total_lines = len(lines)

    for idx, raw in enumerate(lines, 1):
        ev = _parse_line(raw, idx)
        if ev is None:
            continue
        rep.parsed_lines += 1
        if ev.kind == "switch":
            rep.switches.append(ev)
        else:
            rep.wakeups.append(ev)

    if not rep.has_evidence:
        rep.notes.append(
            "未解析到 sched_switch / sched_wakeup 事件 —— "
            "要么 trace 报告格式不同，要么采集时没有打开这两个事件。"
        )
        return rep

    _pair_wakeups(rep)

    # 证据自检：配对数不必等于唤醒数（这是教程 26 明确指出的点）
    if rep.unmatched_wakeups:
        rep.notes.append(
            f"{len(rep.unmatched_wakeups)} 次唤醒没有对应的切入记录。"
            "配对数不必等于轮数 —— 被唤醒后可能先被别的任务抢占，"
            "或切换发生在采样窗口之外。"
        )

    return rep


def _pair_wakeups(rep: TraceReport) -> None:
    """按 PID 配对 sched_wakeup → sched_switch。

    配对规则（来自教程 26 的做法）：
    对每个 PID，取**它被唤醒的时刻**与**它被切入的时刻**，就近配对。

    实现要点（踩过的坑）：
    ─────────────────────────────────────────────────────────────
    **不能只用「最近一次未配对唤醒」**。
    考虑这一串事件（同一个 PID 100）：

        1.000  sched_wakeup  pid=100      ← 第一次唤醒
        1.001  sched_switch  next_pid=100 ← 第一次切入（配对成功）
        2.000  sched_wakeup  pid=100      ← 第二次唤醒
        2.002  sched_switch  next_pid=100 ← 第二次切入（配对成功）

    如果只按「栈顶」取，第二次切入时栈顶是 2.000 的唤醒（正确），
    但如果**第一次切入之前**有多次唤醒，就会把最早的误配给最早的切入，
    产生虚假的长等待。

    正确做法：按**时间顺序**遍历事件，维护「该 PID 最近一次唤醒时刻」。
    遇到切入事件时：
      - 若该 PID 在此之前**有尚未被消费的唤醒**，取其中**最接近**本次切入的那个
        （即最近的），并把该唤醒之前的所有更早唤醒一并作废 ——
         因为进程一旦运行过，之前的「待运行」状态就失效了。
      - 若该 PID 从未被唤醒过（进程一直在运行），不产生配对。
    ─────────────────────────────────────────────────────────────
    """
    # 按时间顺序合并两类事件
    events: list[TraceEvent] = sorted(
        rep.wakeups + rep.switches, key=lambda e: (e.timestamp, e.line_no)
    )

    # 每个 PID 的未消费唤醒队列（按时间升序）
    pending: dict[int, list[TraceEvent]] = {}
    # 记录每个 PID 是否已经被消费过唤醒（用于判定 unmatched 的归属）
    consumed: dict[int, int] = {}

    for ev in events:
        if ev.kind == "wakeup":
            pending.setdefault(ev.pid, []).append(ev)
            continue

        # ev 是 sched_switch —— next_pid 是被切入的进程
        pid = ev.next_pid
        lst = pending.get(pid)
        if not lst:
            # 该进程没有待配对的唤醒（可能一直在运行），不产生配对
            continue

        # 取最近的未消费唤醒
        wk = lst.pop()
        # 该唤醒之前的所有更早唤醒一并作废（进程运行过 = 旧状态失效）
        pending[pid] = []
        consumed[pid] = consumed.get(pid, 0) + 1

        if wk.timestamp > ev.timestamp:
            rep.problems.append({
                "kind": "OUT_OF_ORDER",
                "pid": pid,
                "line": ev.line_no,
                "detail": (f"唤醒时间戳 {wk.timestamp:.6f} 晚于切入 "
                           f"{ev.timestamp:.6f}，配对不可信"),
            })
            continue

        rep.pairings.append(Pairing(
            pid=pid,
            comm=ev.comm,
            wakeup_line=wk.line_no,
            switch_line=ev.line_no,
            wakeup_ts=wk.timestamp,
            switch_ts=ev.timestamp,
            wait_seconds=ev.timestamp - wk.timestamp,
        ))

    # 剩下的都是没被切入的唤醒
    # 注意：只有「最后那次唤醒之后进程再没运行过」才算真正未完成。
    # 如果进程在最后一次唤醒之后又运行了，那次唤醒已被后续切换覆盖，不算未完成。
    last_run_ts: dict[int, float] = {}
    for e in rep.switches:
        for p in (e.next_pid, e.prev_pid):
            last_run_ts[p] = max(last_run_ts.get(p, 0.0), e.timestamp)
    for pid, lst in pending.items():
        for wk in lst:
            if wk.timestamp > last_run_ts.get(pid, -1.0):
                rep.unmatched_wakeups.append(wk)

    rep.pairings.sort(key=lambda p: p.switch_ts)


def format_report(rep: TraceReport, max_rows: int = 15) -> str:
    """渲染成人类可读报告。"""
    L: list[str] = []
    bar = "=" * 62
    L.append(bar)
    L.append("  调度事件分析报告")
    L.append(bar)
    L.append(f" 来源: {rep.source or '(内存文本)'}")
    L.append(f" 总行数: {rep.total_lines}   命中调度事件: {rep.parsed_lines}")
    L.append(f" sched_switch: {len(rep.switches)}   sched_wakeup: {len(rep.wakeups)}"
             f"   已配对: {len(rep.pairings)}")
    L.append("")

    L.append("【调度结论】")
    mark = {"HEALTHY": "✓", "STARVED": "✗", "WAITING": "⚠", "NO_DATA": "?"}
    L.append(f"  {mark.get(rep.verdict, '?')} {rep.verdict}  ({rep.verdict_cn})")
    for n in rep.notes:
        L.append(f"     · {n}")
    L.append("")

    starved = rep.starved_pids
    never = rep.never_scheduled
    if never:
        L.append("【从未被切入的进程（最硬的饥饿证据）】")
        for pid, comm, ts in never[:max_rows]:
            L.append(f"  ✗ PID {pid:<8} {comm:<20} 于 {ts:.6f}s 被唤醒，此后从未运行")
        L.append("")

    if starved:
        L.append("【长等待进程（唤醒后迟迟拿不到 CPU）】")
        L.append(f"  阈值: {_STARVE_THRESHOLD:.1f}s")
        for pid, comm, w in starved[:max_rows]:
            L.append(f"  ✗ PID {pid:<8} {comm:<20} 最长等待 {w:.3f}s")
        L.append("")

    if rep.pairings:
        L.append("【配对明细（唤醒 → 切入）】")
        L.append(f"  {'PID':<9} {'进程':<18} {'等待':>10}   行号")
        for p in rep.pairings[:max_rows]:
            L.append(f"  {p.pid:<9} {p.comm[:18]:<18} {p.wait_ms:>8.3f}ms"
                     f"   {p.wakeup_line} → {p.switch_line}")
        if len(rep.pairings) > max_rows:
            L.append(f"  …… 另有 {len(rep.pairings) - max_rows} 条配对")
        L.append("")

    if rep.problems:
        L.append("【证据问题】")
        for p in rep.problems[:max_rows]:
            L.append(f"  ⚠ [{p['kind']}] PID {p.get('pid')} 行 {p.get('line')}: {p.get('detail')}")
        L.append("")

    L.append(bar)
    return "\n".join(L)


def to_json(rep: TraceReport) -> str:
    """把报告序列化成缩进 2 的 JSON 字符串。"""
    return json.dumps(rep.to_dict(), ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# CLI: python3 -m core.traceanalyze <trace-report.txt>
# ---------------------------------------------------------------------------
def main(argv=None) -> int:
    """CLI 入口：解析参数后按 --json/--shell/文本输出调度分析结果。

    退出码：0=健康 1=有等待 2=有饥饿 3=无数据。
    """
    import argparse
    import os
    import sys

    ap = argparse.ArgumentParser(description="YuchenOS 调度事件分析器")
    ap.add_argument("trace", help="trace-cmd report 文本文件路径")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    ap.add_argument("--shell", action="store_true", help="输出 shell 可 eval 的键值对")
    ap.add_argument("--rows", type=int, default=15, help="明细最多显示几行")
    args = ap.parse_args(list(argv) if argv is not None else None)

    path = args.trace
    if not os.path.isfile(path):
        sys.stderr.write(f"文件不存在: {path}\n")
        return 3
    with open(path, encoding="utf-8", errors="replace") as f:
        text = f.read()

    rep = analyze(text, source=path)

    if args.shell:
        import shlex
        vals = {
            "TRACE_VERDICT": rep.verdict,
            "TRACE_VERDICT_CN": rep.verdict_cn,
            "TRACE_SWITCHES": str(len(rep.switches)),
            "TRACE_WAKEUPS": str(len(rep.wakeups)),
            "TRACE_PAIRED": str(len(rep.pairings)),
            "TRACE_NEVER_SCHED": ",".join(str(p) for p, _, _ in rep.never_scheduled) or "-",
            "TRACE_STARVED": ",".join(f"{p}:{w:.3f}" for p, _, w in rep.starved_pids) or "-",
        }
        for k, v in vals.items():
            print(f"{k}={shlex.quote(v)}")
        # 退出码：0 健康 / 1 有等待 / 2 有饥饿 / 3 无数据
        return {"HEALTHY": 0, "WAITING": 1, "STARVED": 2, "NO_DATA": 3}.get(rep.verdict, 3)

    if args.json:
        print(to_json(rep))
    else:
        print(format_report(rep, max_rows=args.rows))

    return {"HEALTHY": 0, "WAITING": 1, "STARVED": 2, "NO_DATA": 3}.get(rep.verdict, 3)


if __name__ == "__main__":
    import sys
    sys.exit(main())
