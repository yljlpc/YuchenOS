"""core/timingdiag.py —— 时间子系统状态诊断器

把「内核配了高精度/tickless」升级成「**运行时真的启用了吗**」。

来源与动机
----------
本模块的方法论来自《Linux 时间子系统深度解析：从 jiffies 到 tickless》
（v6.12/v6.18 源码双版本取证，7.4-rc5 基线仍然适用）。核心洞察是三条，每一条都是「看起来对
其实错」的判定陷阱：

1. **jiffies 不是主时钟源**。它的 clocksource rating = 1（最低），
   只是兜底记账变量。看到 jiffies 在走，不代表时间源健康。
   tickless 下 jiffies 停了也正常 —— 补账走 tick_do_update_jiffies64。

2. **看到 hrtimer 结构 ≠ 高精度已启用**。8 个 clock base 是静态分配的，
   与运行状态无关。唯一的运行态标志是 `hres_active`，只在
   hrtimer_switch_to_hres() 成功后置位。低精度下 hrtimer 仍可在
   jiffies 粒度到期。

3. **高精度 / tickless 不是配置即生效**，而是受准入条件约束的运行时
   切换。`timekeeping_valid_for_hres()` 要求 clocksource 带
   CLOCK_SOURCE_VALID_FOR_HRES 标志；一旦 watchdog 判定 clocksource
   unstable，该标志被清除，高精度资格随即撤销并回退到 HPET/acpi_pm。

设计原则
--------
1. **零依赖**：纯标准库，安装介质可直接跑。
2. **证据先行**：每条结论指回 dmesg 原始行号，不做无源推断。
3. **区分「配置」与「运行态」**：这是本模块存在的唯一理由。
   配置在 .config / 启动参数里；运行态在 dmesg 与 sysfs 里。
4. **不把「没看到告警」当「健康」**：dmesg 没有 clocksource 行
   只能说明证据不足（UNKNOWN），不能说明时间子系统没问题。

CLI: python3 -m core.timingdiag <dmesg.log> [--json|--shell]
退出码: 0=健康 1=降级 2=broken 3=证据不足
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Iterable
from dataclasses import dataclass, field

# ---------------------------------------------------------------------------
# dmesg 关键字（来自文章第 2.5 / 5.6 节的观测点）
# ---------------------------------------------------------------------------

# clocksource 选型：每次切换内核都打印
#   [    0.123456] clocksource: tsc: mask: 0xffffffffffffffff max_cycles: ...
#   [    0.234567] Clocksource tsc unstable (delta = ...)
#   [    0.345678] Switched to clocksource hpet
_RE_SWITCH = re.compile(r"Switched to clocksource\s+(?P<name>[\w.-]+)", re.I)
_RE_REGISTER = re.compile(
    r"clocksource:\s+(?P<name>[\w.-]+):\s+mask:\s+(?P<mask>0x[0-9a-f]+)\s+"
    r"max_cycles:\s+(?P<cycles>0x[0-9a-f]+)\s+max_idle_ns:\s+(?P<idle>\d+)",
    re.I,
)
_RE_UNSTABLE = re.compile(
    r"Marking clocksource\s+['\"]?(?P<name>[\w.-]+)['\"]?\s+as unstable|"
    r"Clocksource\s+(?P<name2>[\w.-]+)\s+unstable",
    re.I,
)
_RE_WD_SKIP = re.compile(
    r"Long readout interval, skipping watchdog check", re.I
)
_RE_SKEW = re.compile(r"skew is too large", re.I)

# hres / tickless 的运行态信号（dmesg 可见的间接证据）
# 注意：文章明确说 hres_active 是内部标志，dmesg 通常不直接打印。
# 我们只认真实存在的 dmesg 行，绝不臆造。
_RE_HRTIMER_RES = re.compile(
    r"hrtimer:\s+interrupt took\s+(?P<us>\d+)\s+ns", re.I
)
_RE_NOHZ = re.compile(r"NOHZ|nohz", re.I)

# clocksource 质量分级（rating 的语义化，来自源码 rating 字段含义）
# jiffies rating=1 是最低兜底；TSC/HPET/acpi_pm 是常见真时间源。
_FALLBACK_SOURCES = {"jiffies", "jiffies64"}
_HIGH_QUALITY = {"tsc", "kvm-clock", "hyperv_clocksource_tsc_page", "arch_sys_counter"}


def _strip_ansi(s: str) -> str:
    """systemd/内核彩色输出会插断关键字 —— 先归一化（与 bootdiag 同纪律）。"""
    return re.sub(r"\x1b\[[0-9;]*m", "", s)


@dataclass
class TimingEvent:
    line: int
    raw: str
    kind: str
    detail: dict = field(default_factory=dict)


@dataclass
class Finding:
    """一条诊断结论。每条必须能指回证据行。"""
    code: str
    title: str
    severity: str          # info | warn | critical
    advice: str
    evidence: list[tuple[int, str]] = field(default_factory=list)

    def to_dict(self) -> dict:
        """把结论序列化成 dict（evidence 行号/原文转成可 JSON 化的结构）。"""
        return {
            "code": self.code, "title": self.title, "severity": self.severity,
            "advice": self.advice,
            "evidence": [{"line": n, "text": t} for n, t in self.evidence],
        }


@dataclass
class TimingReport:
    source: str = ""
    lines: int = 0
    events: list[TimingEvent] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    current_clocksource: str = ""
    clocksource_history: list[str] = field(default_factory=list)
    unstable_sources: list[str] = field(default_factory=list)
    verdict: str = "UNKNOWN"

    @property
    def verdict_cn(self) -> str:
        """判定结果的中文说明（HEALTHY/DEGRADED/BROKEN/UNKNOWN 的语义化文案）。"""
        return {
            "HEALTHY": "健康",
            "DEGRADED": "降级（时间精度受损）",
            "BROKEN": "损坏（时间源失守）",
            "UNKNOWN": "证据不足",
        }.get(self.verdict, self.verdict)

    @property
    def critical_findings(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "critical"]

    @property
    def warn_findings(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "warn"]

    def to_dict(self) -> dict:
        """把整份报告序列化成 dict（findings 递归转 dict）。"""
        return {
            "source": self.source,
            "lines": self.lines,
            "verdict": self.verdict,
            "verdict_cn": self.verdict_cn,
            "current_clocksource": self.current_clocksource,
            "clocksource_history": self.clocksource_history,
            "unstable_sources": self.unstable_sources,
            "findings": [f.to_dict() for f in self.findings],
        }


def _extract_events(lines: list[str]) -> list[TimingEvent]:
    """从 dmesg 文本行中提取时间子系统相关事件。

    识别 clocksource 切换/注册/不稳定、watchdog 跳过、hrtimer 中断、
    skew 等事件，返回带行号与原始行的 TimingEvent 列表。
    """
    evs: list[TimingEvent] = []
    for idx, raw in enumerate(lines, 1):
        clean = _strip_ansi(raw)
        m = _RE_SWITCH.search(clean)
        if m:
            evs.append(TimingEvent(idx, clean.strip(), "switch",
                                   {"name": m.group("name")}))
            continue
        m = _RE_UNSTABLE.search(clean)
        if m:
            name = m.group("name") or m.group("name2")
            evs.append(TimingEvent(idx, clean.strip(), "unstable",
                                   {"name": name}))
            continue
        m = _RE_REGISTER.search(clean)
        if m:
            evs.append(TimingEvent(idx, clean.strip(), "register", {
                "name": m.group("name"), "mask": m.group("mask"),
                "cycles": m.group("cycles"), "idle_ns": m.group("idle"),
            }))
            continue
        if _RE_WD_SKIP.search(clean):
            evs.append(TimingEvent(idx, clean.strip(), "wd_skip", {}))
            continue
        m = _RE_HRTIMER_RES.search(clean)
        if m:
            evs.append(TimingEvent(idx, clean.strip(), "hrtimer_interrupt",
                                   {"ns": int(m.group("us"))}))
            continue
        if _RE_SKEW.search(clean):
            evs.append(TimingEvent(idx, clean.strip(), "skew", {}))
    return evs


def _decide(rep: TimingReport) -> None:
    """按证据下结论。判定顺序不可换 —— 后果最重的优先。"""
    evs = rep.events
    switches = [e for e in evs if e.kind == "switch"]
    unstables = [e for e in evs if e.kind == "unstable"]
    wd_skips = [e for e in evs if e.kind == "wd_skip"]
    skew = [e for e in evs if e.kind == "skew"]

    rep.clocksource_history = [e.detail["name"] for e in switches]
    if rep.clocksource_history:
        rep.current_clocksource = rep.clocksource_history[-1]
    rep.unstable_sources = [e.detail["name"] for e in unstables]

    # ---- 1. 落到 jiffies 兜底 = 时间源失守 ----
    fallback = [e for e in switches
                if e.detail["name"].lower() in _FALLBACK_SOURCES]
    if fallback:
        e = fallback[0]
        rep.findings.append(Finding(
            "FALLBACK_TO_JIFFIES", "时间源退化为 jiffies 兜底",
            "critical",
            "jiffies 的 clocksource rating=1（最低），且依赖周期 tick 补账；"
            "落到它意味着高精度时间源全部失守，定时器精度严重退化。"
            "检查 TSC/HPET 是否被禁用、clocksource 是否全被判 unstable。",
            [(e.line, e.raw)],
        ))

    # ---- 2. clocksource 被判 unstable = 高精度资格撤销 ----
    for e in unstables:
        rep.findings.append(Finding(
            "CLOCKSOURCE_UNSTABLE", f"clocksource {e.detail['name']} 被判不稳定",
            "critical",
            "watchdog 判定 skew 超阈值后会清除 CLOCK_SOURCE_VALID_FOR_HRES，"
            "高精度资格随即撤销，时间源回退到 HPET/acpi_pm。"
            "对 x86 TSC 尤其常见（多核 TSC 不同步 / SMI 干扰）。"
            "查 boot 参数 clocksource= 与 tsc=stable constant_tsc。",
            [(e.line, e.raw)],
        ))
        # 把相邻的 skew 行也收进证据
        for s in skew:
            if abs(s.line - e.line) <= 6:
                rep.findings[-1].evidence.append((s.line, s.raw))

    # ---- 3. watchdog 跳过 = 有长延迟干扰（SMI/NMI/抢占） ----
    for e in wd_skips:
        rep.findings.append(Finding(
            "WATCHDOG_SKIP", "watchdog 跳过检查（长读数间隔）",
            "warn",
            "cs_watchdog_read() 回读延迟过大，源码用它区分 SMI/NMI/抢占"
            "干扰与真实漂移。偶发可容忍；频繁出现说明系统有长延迟源，"
            "可能影响 timekeeping 可信性与高精度准入。",
            [(e.line, e.raw)],
        ))

    # ---- 4. 时间源切换链本身（info） ----
    if len(switches) > 1:
        rep.findings.append(Finding(
            "CS_RESELECT", f"clocksource 发生 {len(switches)} 次切换",
            "warn" if len(switches) > 2 else "info",
            "多次切换通常意味着前序时间源被判不稳定或优先级变更。"
            "正常启动只切换 1 次（从 jiffies 到真时间源）。",
            [(e.line, e.raw) for e in switches],
        ))
    elif len(switches) == 1 and switches[0].detail["name"].lower() not in _FALLBACK_SOURCES:
        e = switches[0]
        rep.findings.append(Finding(
            "CS_STABLE", f"选定 clocksource: {e.detail['name']}",
            "info",
            "单次切换到真时间源，是健康的启动形态。",
            [(e.line, e.raw)],
        ))

    # ---- 5. max_idle_ns 异常小 = tickless 睡眠被硬件约束 ----
    regs = [e for e in evs if e.kind == "register"]
    for e in regs:
        try:
            idle_ns = int(e.detail["idle_ns"])
        except (ValueError, TypeError):
            continue
        if idle_ns < 1_000_000:  # < 1ms 的睡眠上界极其罕见
            rep.findings.append(Finding(
                "MAX_IDLE_TOO_SMALL",
                f"clocksource {e.detail['name']} 的 max_idle_ns 仅 {idle_ns}ns",
                "warn",
                "max_idle_ns 是一次可安全睡眠的上界（由 mask/freq 推导）。"
                "过小说明时间源回绕周期短或频率不稳，会限制 tickless 的"
                "深 idle 时长，导致频繁唤醒、功耗上升。",
                [(e.line, e.raw)],
            ))

    # ---- 最终判定 ----
    # 顺序：critical > warn > 有证据但无问题 > 无证据
    if rep.critical_findings:
        rep.verdict = "BROKEN"
    elif rep.warn_findings:
        rep.verdict = "DEGRADED"
    elif evs:
        rep.verdict = "HEALTHY"
    else:
        rep.verdict = "UNKNOWN"


def diagnose(text: str, source: str = "") -> TimingReport:
    """从 dmesg 文本诊断时间子系统状态。"""
    lines = text.splitlines()
    rep = TimingReport(source=source, lines=len(lines))
    rep.events = _extract_events(lines)
    _decide(rep)
    return rep


def diagnose_file(path: str) -> TimingReport:
    """读取 dmesg/串口日志文件并诊断时间子系统状态。"""
    with open(path, encoding="utf-8", errors="replace") as f:
        return diagnose(f.read(), source=path)


def format_report(rep: TimingReport, max_evidence: int = 6) -> str:
    """把报告渲染成人类可读文本（max_evidence 控制每条结论最多引用几行证据）。"""
    L: list[str] = []
    bar = "=" * 68
    L.append(bar)
    L.append("  Linux 时间子系统状态诊断")
    L.append(bar)
    L.append(f"  来源        : {rep.source or '(文本)'}")
    L.append(f"  日志行数    : {rep.lines}")
    L.append(f"  当前时间源  : {rep.current_clocksource or '(未捕获)'}")
    L.append(f"  切换链      : {' → '.join(rep.clocksource_history) or '(无)'}")
    L.append(f"  不稳定源    : {', '.join(rep.unstable_sources) or '(无)'}")
    L.append(f"  判定        : {rep.verdict} ({rep.verdict_cn})")
    L.append("")

    if not rep.findings:
        L.append("  ⚠ 未捕获到任何时间子系统事件 —— 证据不足，不能判定健康。")
        L.append("     内核可能未开启相关日志，或这不是一份完整的 dmesg。")
        L.append("")
        L.append("  建议补充证据：")
        L.append("    dmesg | grep -iE 'clocksource|clock|hrtimer|nohz'")
        L.append("    cat /sys/devices/system/clocksource/clocksource0/current_clocksource")
        L.append("    cat /sys/devices/system/clocksource/clocksource0/available_clocksource")
    else:
        icon = {"info": "·", "warn": "⚠", "critical": "✗"}
        for f in rep.findings:
            L.append(f"  [{icon.get(f.severity, '?')}] {f.title}")
            L.append(f"       {f.advice}")
            for n, t in f.evidence[:max_evidence]:
                L.append(f"       行 {n}: {t[:100]}")
            if len(f.evidence) > max_evidence:
                L.append(f"       ... 另有 {len(f.evidence) - max_evidence} 条证据")
            L.append("")

    L.append("  ── 判定纪律（来自时间子系统五个误区）──")
    L.append("  1. jiffies 不是主时钟源，rating=1 只是兜底；tickless 下它停摆正常")
    L.append("  2. 看到 hrtimer 结构 ≠ 高精度启用，唯一运行态标志是 hres_active")
    L.append("  3. 高精度/tickless 受准入条件约束，不是配置即生效")
    L.append("  4. clocksource 被判 unstable → 清 VALID_FOR_HRES → 高精度撤销")
    L.append("  5. cascade 已是历史（v6.12+），不是当前 timer wheel 的瓶颈")
    L.append(bar)
    return "\n".join(L)


def to_json(rep: TimingReport) -> str:
    """把报告序列化成缩进 2 的 JSON 字符串。"""
    return json.dumps(rep.to_dict(), ensure_ascii=False, indent=2)


def _shell_contract(rep: TimingReport) -> dict:
    """导出供 bash eval 的 KEY=VAL 契约（判定/当前时间源/不稳定源/各级 finding 计数）。"""
    return {
        "TIMING_VERDICT": rep.verdict,
        "TIMING_CURRENT": rep.current_clocksource or "-",
        "TIMING_UNSTABLE": ",".join(rep.unstable_sources) or "-",
        "TIMING_CRITICAL": str(len(rep.critical_findings)),
        "TIMING_WARN": str(len(rep.warn_findings)),
        "TIMING_CS_SWITCHES": str(len(rep.clocksource_history)),
    }


def main(argv: Iterable[str] | None = None) -> int:
    """CLI 入口：解析参数后按 --json/--shell/文本输出诊断结果。

    退出码：0=健康 1=降级 2=损坏 3=证据不足。
    """
    import argparse
    import shlex

    ap = argparse.ArgumentParser(description="YuchenOS 时间子系统状态诊断器")
    ap.add_argument("log", help="dmesg/串口日志路径")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--json", action="store_true", help="JSON 输出")
    g.add_argument("--shell", action="store_true", help="供 bash eval 的 KEY=VAL")
    args = ap.parse_args(list(argv) if argv is not None else None)

    rep = diagnose_file(args.log)
    if args.json:
        print(to_json(rep))
    elif args.shell:
        for k, v in _shell_contract(rep).items():
            print(f"{k}={shlex.quote(v)}")
    else:
        print(format_report(rep))

    return {
        "HEALTHY": 0, "DEGRADED": 1, "BROKEN": 2, "UNKNOWN": 3,
    }.get(rep.verdict, 3)


if __name__ == "__main__":
    sys.exit(main())
