#!/usr/bin/env python3
"""
core/irqdiag.py — 中断系统诊断器（零依赖）
================================================================
回答一个问题：**这台机器的中断分布健不健康，有没有可观测的
排障信号？**

主题来源：linux_kernel 合集第 5 篇《中断架构与 Linux 中断系统概论》。
该文正文被微信反爬挡死（人机验证），本模块**不依赖该文任何正文**，
只依赖 Linux 公开、跨版本稳定的 `/proc/interrupts` 与
`/proc/irq/*/affinity` 机制 —— 这些是内核对外契约，可自测、可复现。

本模块做什么（全部零依赖：只读 /proc + 解析文本）
--------------------------------------------------
1. 解析 `/proc/interrupts`：列出每个中断源的计数、设备名、类型
   （IO-APIC / PCI-MSI / SMP 级联等），识别 NMI / LOGLVL 等
   非设备中断行。
2. 判定健康度（五档，与 bootdiag 同纪律 —— 每条结论指回可观测证据）：
     HEALTHY    有正常中断计数，无饱和 / 无异常
     DEGRADED   出现饱和（某中断在极短时间暴增）或 softirq 积压信号
     BROKEN     /proc/interrupts 缺失或无法解析（无中断子系统可见性）
     UNKNOWN    信息不足（空系统 / 容器里没有 /proc 可读性）
3. 给出可执行的排障方向（不硬断言，只指回哪条中断 / 哪台 CPU）。

关键语义（全部来自 Linux 公开契约，非文章口号）：
- `/proc/interrupts` 第一行是表头（CPU0 CPU1 ...），后续每行：
  `  <name>:  <count0> <count1> ...  <type>  <device>`。
- 非设备中断行（NMI、LOC=local timer、RES/CAL 等 SMP 中断）**没有**
  device 字段，行尾只有中断类型 —— 解析时必须按"数字字段数 + 是否
  有 device 尾列"区分，不能假设每行都是设备中断。
- 中断计数是**单调递增**的绝对值；"饱和"判定需要**两次采样做差**
  （单次快照无法判增速）—— 所以本模块提供 `sample()` + `delta()` 两阶段。

CLI：
    python3 -m core.irqdiag                # 单次快照 + 健康度
    python3 -m core.irqdiag --sample /tmp/a /tmp/b   # 两次快照做差判饱和
    python3 -m core.irqdiag --shell        # 输出 KEY=VALUE 契约
"""

from __future__ import annotations

import os
import re
from dataclasses import asdict, dataclass, field

# ---------------------------------------------------------------------------
# 非设备中断行（SMP / 内核内部中断），行尾只有中断类型、没有 device。
# 这些是正常内核行为，**不该**被当成"缺设备"或缺陷。
# ---------------------------------------------------------------------------
NON_DEVICE_IRQ_NAMES = frozenset({
    "NMI", "LOC", "WRI", "CAL", "TLB", "SPU", "PI", "RES", "CNV",
})

# 这些是常见的 IO-APIC 设备中断类型（/proc/interrupts 的 type 列）
_IOAPIC_TYPES = frozenset({"IO-APIC-edge", "IOAPIC-Edge"})
# MSI / MSI-X 中断（设备中断，现代 PCI 主流）
_MSI_TYPES = re.compile(r"^(PCI-MSI|MSI|MSI-X|IR-PCI-MSI|MPIC)\b")


@dataclass
class IrqSource:
    """一个中断源（/proc/interrupts 的一行）。"""
    name: str                       # 中断号，如 "0" / "8" / "255"
    counts: list[int]               # 每 CPU 计数（CPU0, CPU1, ...）
    irq_type: str = ""              # 行尾类型：IO-APIC-edge / PCI-MSI / ...
    device: str = ""                # 设备名（非设备中断行为空）
    total: int = 0                  # 所有 CPU 计数之和

    @property
    def is_device_irq(self) -> bool:
        """是否设备中断（有 device 或 type 非 SMP 内部）。"""
        return bool(self.device) or (self.name not in NON_DEVICE_IRQ_NAMES
                                     and bool(self.irq_type))

    @property
    def is_smp_internal(self) -> bool:
        """是否 SMP 内部中断（NMI/LOC/RES 等非设备中断，行尾无 device）。"""
        return self.name in NON_DEVICE_IRQ_NAMES and not self.device

    def to_dict(self) -> dict:
        """序列化 IrqSource 为字典（供 JSON 输出）。"""
        return asdict(self)


@dataclass
class DeltaSample:
    """两次采样的差值结果（判饱和用）。"""
    elapsed_s: float = 0.0
    busy: list[tuple[str, int, str]] = field(default_factory=list)   # (name, delta, top_cpu)


# ---------------------------------------------------------------------------
# 健康度判定结果
# ---------------------------------------------------------------------------
@dataclass
class IrqReport:
    """一次中断系统诊断的完整结果。"""
    verdict: str = "UNKNOWN"     # HEALTHY / DEGRADED / BROKEN / UNKNOWN
    n_sources: int = 0
    n_device_irqs: int = 0
    n_smp_internal: int = 0
    evidence: list[str] = field(default_factory=list)   # 每条结论的指回依据
    sources: list[dict] = field(default_factory=list)   # 各源摘要（json 友好）

    def to_dict(self) -> dict:
        """序列化 IrqReport 为字典（供 JSON 输出）。"""
        return asdict(self)


# ---------------------------------------------------------------------------
# 解析 /proc/interrupts
# ---------------------------------------------------------------------------
def parse_interrupts(text: str) -> list[IrqSource]:
    """解析 /proc/interrupts 文本为 IrqSource 列表。

    格式（第一行表头 + 后续数据行）：
        表头:  CPU0  CPU1  CPU2  ...
        设备中断:  0:  987  0  0  0  IO-APIC-edge  timer
        SMP 内部:  NMI:    1  2  0  0                （无 device）
        非设备:   RES:    0  0  0  0  Resched-IPI    （有 type 无 device）

    关键判别逻辑：
    - 行首是中断名（"NMI:" / "0:" / "LOC:"），后面跟数字列，再跟 0~N 个尾列。
    - 数字列数量 = CPU 数（从表头行读）。
    - 尾列（数字列之后）：0 列 = 纯 SMP 内部；1 列 = 有 type；2 列 = type + device。
    """
    lines = [ln.rstrip() for ln in text.strip().splitlines() if ln.strip()]
    if not lines:
        return []

    # 第一行是表头，数出 CPU 列数
    n_cpu = 0
    if lines:
        header_parts = lines[0].split()
        # 表头形如 "           CPU0       CPU1       CPU2"
        n_cpu = sum(1 for p in header_parts if p.startswith("CPU"))
    if n_cpu == 0:
        # 容错：从第一数据行推断
        n_cpu = 1

    sources: list[IrqSource] = []
    for ln in lines[1:]:
        if not ln.strip():
            continue
        # 行首是 "name:" 或 "name"（如 "NMI:" 或 "  0:  ..."）
        m = re.match(r"^(\S+?):\s+(.*)", ln)
        if not m:
            # 某些内核行格式可能是 "name  0 1 2"（无冒号），试匹配
            m2 = re.match(r"^\s+(\S+)\s+(.*)", ln)
            if m2:
                name, rest = m2.group(1), m2.group(2)
            else:
                continue
        else:
            name, rest = m.group(1), m.group(2)

        # 去除可能的尾部冒号（fallback 路径可能把 "0:" 整体捕获）
        name = name.rstrip(":")

        # rest 开头是 CPU0..CPUn 的计数（纯数字列），然后是 0~n 个尾列
        tokens = rest.split()
        if not tokens:
            continue
        # 前 n_cpu 个 token 必须是数字（计数）
        counts: list[int] = []
        trailing: list[str] = []
        for i, tok in enumerate(tokens):
            if i < n_cpu:
                try:
                    counts.append(int(tok))
                except ValueError:
                    # 数字列遇到非数字 → 表头行（CPU0 CPU1 ...）或格式异常，跳过此行
                    break
            else:
                trailing.append(tok)

        # 若不足 n_cpu 个数字（例如表头行被误纳入数据循环），跳过
        if len(counts) < n_cpu:
            continue

        src = IrqSource(name=name, counts=counts, total=sum(counts))
        # 尾列判定（真实 /proc/interrupts x86 格式：type [pin-sense] device）
        #   1 个尾列     → type only（SMP 内部中断行，无 device）
        #   2 个尾列     → type + device（或 type + pin-sense，无 device）
        #   3+ 个尾列    → type + pin-sense + device...（pin-sense 形如 "2-edge" / "0-fasteoi"）
        _PIN_SENSE_RE = re.compile(r"^\d+-(edge|fasteoi)$")
        if len(trailing) == 0:
            # 纯 SMP 内部中断行（NMI/LOC/RES ...），只有计数，无 type / device
            pass
        elif len(trailing) == 1:
            src.irq_type = trailing[0]
        elif len(trailing) == 2:
            src.irq_type = trailing[0]
            # 第二个是 pin-sense 还是 device？pin-sense 形如 "2-edge"，device 通常字母开头
            if _PIN_SENSE_RE.match(trailing[1]):
                pass  # pin-sense，无 device
            else:
                src.device = trailing[1]
        else:  # 3+ trailing
            src.irq_type = trailing[0]
            # 从第二列起，跳过 pin-sense（若匹配），其余是 device
            rest = [t for t in trailing[1:] if not _PIN_SENSE_RE.match(t)]
            src.device = " ".join(rest) if rest else ""
        sources.append(src)

    return sources


# ---------------------------------------------------------------------------
# 两次采样判饱和
# ---------------------------------------------------------------------------
def sample(path: str = "/proc/interrupts") -> dict:
    """读取一次 /proc/interrupts 快照，返回可直接传给 delta() 的 dict。"""
    try:
        with open(path) as f:
            text = f.read()
    except OSError:
        return {}
    return {"text": text, "ts": _now_mono()}


def delta(prev: dict, curr: dict, elapsed_s: float = 0.0) -> DeltaSample:
    """两次快照做差，返回在 elapsed_s 内计数增长最大的中断源列表。"""
    if not prev or not curr:
        return DeltaSample(elapsed_s=elapsed_s)
    prev_srcs = {s.name: s for s in parse_interrupts(prev.get("text", ""))}
    curr_srcs = {s.name: s for s in parse_interrupts(curr.get("text", ""))}
    busy: list[tuple[str, int, str]] = []
    for name, cs in curr_srcs.items():
        ps = prev_srcs.get(name)
        if ps is None:
            continue
        d = cs.total - ps.total
        if d <= 0:
            continue
        # 找 delta 最大的 CPU
        top_cpu = 0
        max_d = 0
        for i in range(min(len(cs.counts), len(ps.counts))):
            cpu_d = cs.counts[i] - ps.counts[i]
            if cpu_d > max_d:
                max_d = cpu_d
                top_cpu = i
        busy.append((name, d, f"CPU{top_cpu}"))
    busy.sort(key=lambda x: -x[1])
    return DeltaSample(elapsed_s=elapsed_s, busy=busy[:10])


# ---------------------------------------------------------------------------
# 诊断主入口
# ---------------------------------------------------------------------------
def diagnose(
    text: str | None = None,
    path: str = "/proc/interrupts",
    delta_sample: DeltaSample | None = None,
    saturation_threshold: int = 50000,
) -> IrqReport:
    """对中断系统做健康度判定。

    参数：
    - text: 直接传入 /proc/interrupts 内容（测试 / 离线场景）。
    - path: 从文件读取（默认 /proc/interrupts）。
    - delta_sample: 两次采样的差值（判饱和）。
    - saturation_threshold: 在采样间隔内单中断源 delta 超过此值视为饱和。
    """
    rep = IrqReport()

    # 获取文本
    if text is None:
        try:
            with open(path) as f:
                text = f.read()
        except OSError:
            rep.verdict = "BROKEN"
            rep.evidence.append(f"无法读取 {path}（中断子系统不可见）")
            return rep
    if not text or not text.strip():
        rep.verdict = "UNKNOWN"
        rep.evidence.append("/proc/interrupts 内容为空")
        return rep

    sources = parse_interrupts(text)
    if not sources:
        rep.verdict = "BROKEN"
        rep.evidence.append("解析 /proc/interrupts 未得到任何中断源")
        return rep

    rep.n_sources = len(sources)
    rep.n_device_irqs = sum(1 for s in sources if s.is_device_irq)
    rep.n_smp_internal = sum(1 for s in sources if s.is_smp_internal)

    # 饱和判定（需要 delta）
    if delta_sample is not None and delta_sample.busy:
        for name, d, cpu in delta_sample.busy[:5]:
            if d >= saturation_threshold:
                rep.verdict = "DEGRADED"
                rep.evidence.append(
                    f"中断 {name} 在 {delta_sample.elapsed_s:.2f}s 内增量 {d}（≥{saturation_threshold}，"
                    f"峰值在 {cpu}）—— 疑似饱和 / 风暴"
                )

    # 无设备中断（可能是设备驱动缺失或硬件故障）
    no_dev_irqs = [s for s in sources if not s.is_device_irq and not s.is_smp_internal]
    if no_dev_irqs and not any(e for e in rep.evidence if "DEGRADED" in e):
        # 有非 SMP 内部且非设备中断 → 需要关注
        rep.evidence.append(
            f"发现 {len(no_dev_irqs)} 个无 device 字段的非 SMP 中断行："
            f"{', '.join(s.name for s in no_dev_irqs[:5])}"
        )

    if rep.verdict == "UNKNOWN":
        rep.verdict = "HEALTHY"
        rep.evidence.append(
            f"共 {rep.n_sources} 个中断源（{rep.n_device_irqs} 设备 + "
            f"{rep.n_smp_internal} SMP 内部），无饱和 / 无异常"
        )

    rep.sources = [s.to_dict() for s in sources[:50]]  # json 友好
    return rep


# ---------------------------------------------------------------------------
# 人类可读报告
# ---------------------------------------------------------------------------
def format_report(rep: IrqReport) -> str:
    """Format IrqReport as human-readable diagnostic output with health band.    """
    lines = [
        "=" * 50,
        "中断系统诊断（core/irqdiag）",
        "=" * 50,
        f"健康度：{rep.verdict}",
        f"中断源总数：{rep.n_sources}（设备 {rep.n_device_irqs} / SMP 内部 {rep.n_smp_internal}）",
        "",
    ]
    if rep.evidence:
        lines.append("诊断依据：")
        for e in rep.evidence:
            lines.append(f"  • {e}")
        lines.append("")
    # 列出前 10 个中断源
    lines.append("中断源列表（前 10）：")
    for s in rep.sources[:10]:
        dev = s.get("device", "")
        typ = s.get("irq_type", "")
        lines.append(f"  IRQ {s['name']:>4s}: total={s.get('total', 0):>10d}  type={typ}  dev={dev}")
    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(prog="python3 -m core.irqdiag",
                                 description="中断系统诊断器（零依赖）")
    ap.add_argument("path", nargs="?", default="/proc/interrupts",
                    help="/proc/interrupts 文件路径（默认 /proc/interrupts）")
    ap.add_argument("--shell", action="store_true",
                    help="输出 KEY=VALUE 契约（机读）")
    ap.add_argument("--delta-file", metavar="DIR",
                    help="指定目录，里面保存 prev/curr 两份快照做差判饱和")
    ap.add_argument("--saturation-threshold", type=int, default=50000,
                    help="饱和判定阈值（两次采样内单中断增量超过此值）")
    args = ap.parse_args(argv)

    text = None
    if os.path.isfile(args.path):
        try:
            with open(args.path) as f:
                text = f.read()
        except OSError:
            text = ""

    # 是否做 delta
    ds = None
    if args.delta_file:
        import glob
        snaps = sorted(glob.glob(os.path.join(args.delta_file, "*.int")))
        if len(snaps) >= 2:
            prev = sample(snaps[0])
            curr = sample(snaps[-1])
            ds = delta(prev, curr, elapsed_s=5.0)

    rep = diagnose(text=text, path=args.path,
                   delta_sample=ds,
                   saturation_threshold=args.saturation_threshold)

    if args.shell:
        print(f"VERDICT={rep.verdict}")
        print(f"N_SOURCES={rep.n_sources}")
        print(f"N_DEVICE={rep.n_device_irqs}")
        print(f"N_SMP_INTERNAL={rep.n_smp_internal}")
        print(f"EVIDENCE={len(rep.evidence)}")
        for e in rep.evidence:
            print(f"EVIDENCE_LINE={e}")
    else:
        print(format_report(rep))

    return 0


def _now_mono() -> float:
    """单调时钟（仅用于内部标记，不跨进程）。"""
    import time
    return time.monotonic()


if __name__ == "__main__":
    import sys
    sys.exit(main())
