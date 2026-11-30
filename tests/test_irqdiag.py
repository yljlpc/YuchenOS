#!/usr/bin/env python3
"""
tests/test_irqdiag.py — 中断系统诊断器自测
=================================================================
用**合成 /proc/interrupts 文本**驱动，不依赖真实 /proc，保证 CI 与任何环境结果一致。

覆盖五类判定：
  1. parse_interrupts 正确解析设备中断行 / SMP 内部中断行
  2. 健康度 HEALTHY（正常中断分布）
  3. 健康度 BROKEN（空文本 / 无法解析）
  4. 健康度 DEGRADED（两次采样 delta 超阈值 = 饱和）
  5. CLI --shell 输出契约

运行： python3 tests/test_irqdiag.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core import irqdiag


# ---------------------------------------------------------------------------
# 合成 /proc/interrupts 文本（典型 2-CPU 系统）
# 格式：CPU0 CPU1 表头，然后设备中断行（有 device），SMP 内部行（无 device）
# ---------------------------------------------------------------------------
PROCTEXT_HEALTHY = """
           CPU0       CPU1
  0:        1234          0  IO-APIC-edge      timer
  1:          56          0  IO-APIC-edge      i8042
  8:          0          42  IO-APIC-edge      rtc0
  9:         999          0  IO-APIC-edge      acpi
 10:        1200        300  PCI-MSI-edge     eth0
 12:          45          0  PCI-MSI-edge     sda
NMI:          12          8
LOC:        45000      38000
WRI:         200        150
CAL:        1200        900
TLB:          50         40
SPU:           0          0
RES:        3000       2500
MIS:           0          0
"""

PROCTEXT_SATURATED_PRE = """
           CPU0       CPU1
  0:        1000          0  IO-APIC-edge      timer
 10:        5000        100  PCI-MSI-edge     eth0
 12:          10          0  PCI-MSI-edge     sda
NMI:           1          0
LOC:        20000      15000
"""

PROCTEXT_SATURATED_POST = """
           CPU0       CPU1
  0:        2000          0  IO-APIC-edge      timer
 10:       85000       900  PCI-MSI-edge     eth0
 12:          15          0  PCI-MSI-edge     sda
NMI:           1          0
LOC:        60000      50000
"""

EMPTY_TEXT = ""


# ---------------------------------------------------------------------------
# 测试 1：parse_interrupts 正确解析设备中断行
# ---------------------------------------------------------------------------
def test_parse_device_irqs():
    srcs = irqdiag.parse_interrupts(PROCTEXT_HEALTHY)
    assert srcs, "应解析出至少 1 个中断源"

    # 找 timer 中断（IRQ 0）
    timer = next((s for s in srcs if s.name == "0"), None)
    assert timer is not None, "应解析出 IRQ 0 (timer)"
    assert timer.counts == [1234, 0], f"IRQ 0 计数应为 [1234, 0]，实际 {timer.counts}"
    assert timer.total == 1234, f"IRQ 0 total 应为 1234，实际 {timer.total}"
    assert timer.irq_type == "IO-APIC-edge", f"IRQ 0 type 应为 IO-APIC-edge，实际 '{timer.irq_type}'"
    assert timer.device == "timer", f"IRQ 0 device 应为 'timer'，实际 '{timer.device}'"
    assert timer.is_device_irq, "IRQ 0 应为设备中断"
    assert not timer.is_smp_internal, "IRQ 0 不是 SMP 内部中断"
    print("  ✓ test_parse_device_irqs passed")


# ---------------------------------------------------------------------------
# 测试 2：parse_interrupts 正确解析 SMP 内部中断行（无 device）
# ---------------------------------------------------------------------------
def test_parse_smp_internal_irqs():
    srcs = irqdiag.parse_interrupts(PROCTEXT_HEALTHY)
    nmi = next((s for s in srcs if s.name == "NMI"), None)
    assert nmi is not None, "应解析出 NMI"
    assert nmi.counts == [12, 8], f"NMI 计数应为 [12, 8]，实际 {nmi.counts}"
    assert nmi.total == 20
    # NMI 是 SMP 内部中断，无 device
    assert nmi.is_smp_internal, "NMI 应为 SMP 内部中断"
    assert not nmi.is_device_irq, "NMI 不是设备中断"
    assert nmi.device == "", f"NMI device 应为空，实际 '{nmi.device}'"

    loc = next((s for s in srcs if s.name == "LOC"), None)
    assert loc is not None, "应解析出 LOC"
    assert loc.is_smp_internal
    print("  ✓ test_parse_smp_internal_irqs passed")


# ---------------------------------------------------------------------------
# 测试 3：健康度 HEALTHY
# ---------------------------------------------------------------------------
def test_healthy_verdict():
    rep = irqdiag.diagnose(text=PROCTEXT_HEALTHY)
    assert rep.verdict == "HEALTHY", f"正常文本应判 HEALTHY，实际 {rep.verdict}"
    assert rep.n_sources > 0, "应有中断源"
    assert rep.n_smp_internal > 0, "应识别出 SMP 内部中断"
    print(f"  ✓ test_healthy_verdict passed (sources={rep.n_sources}, smp={rep.n_smp_internal})")


# ---------------------------------------------------------------------------
# 测试 4：健康度 BROKEN（空文本）
# ---------------------------------------------------------------------------
def test_broken_verdict():
    rep = irqdiag.diagnose(text=EMPTY_TEXT)
    assert rep.verdict in ("BROKEN", "UNKNOWN"), f"空文本应判 BROKEN/UNKNOWN，实际 {rep.verdict}"
    print(f"  ✓ test_broken_verdict passed (verdict={rep.verdict})")


# ---------------------------------------------------------------------------
# 测试 5：delta 两次采样判饱和
# ---------------------------------------------------------------------------
def test_delta_saturated():
    # 模拟两次采样
    prev = {"text": PROCTEXT_SATURATED_PRE}
    curr = {"text": PROCTEXT_SATURATED_POST}
    ds = irqdiag.delta(prev, curr, elapsed_s=5.0)

    # eth0（IRQ 10）delta 应为 85000 - 5000 = 80000（CPU0）+ 900 - 100 = 800（CPU1）= 80800
    busy = {name: d for name, d, _ in ds.busy}
    assert "10" in busy, "IRQ 10 (eth0) 应在饱和列表中"
    assert busy["10"] >= 80000, f"IRQ 10 delta 应≥80000，实际 {busy['10']}"
    print(f"  ✓ test_delta_saturated passed (irq10_delta={busy['10']})")


# ---------------------------------------------------------------------------
# 测试 6：DEGRADED（饱和 → DEGRADED）
# ---------------------------------------------------------------------------
def test_degraded_on_saturation():
    prev = {"text": PROCTEXT_SATURATED_PRE}
    curr = {"text": PROCTEXT_SATURATED_POST}
    ds = irqdiag.delta(prev, curr, elapsed_s=5.0)
    # 用低阈值让 eth0 触发饱和
    rep = irqdiag.diagnose(text=PROCTEXT_SATURATED_POST, delta_sample=ds,
                           saturation_threshold=50000)
    assert rep.verdict == "DEGRADED", f"饱和时应判 DEGRADED，实际 {rep.verdict}"
    assert any("饱和" in e or "风暴" in e for e in rep.evidence), \
        f"evidence 应含饱和/风暴说明，实际 {rep.evidence}"
    print(f"  ✓ test_degraded_on_saturation passed")


# ---------------------------------------------------------------------------
# 测试 7：CLI --shell 输出契约
# ---------------------------------------------------------------------------
def test_cli_shell_contract():
    import tempfile
    with tempfile.NamedTemporaryFile(mode="w", suffix=".int", delete=False) as f:
        f.write(PROCTEXT_HEALTHY)
        path = f.name
    try:
        r = subprocess.run(
            [sys.executable, "-m", "core.irqdiag", path, "--shell"],
            capture_output=True, text=True,
            cwd=os.path.join(os.path.dirname(__file__), ".."),
            timeout=10,
        )
        assert r.returncode == 0, f"CLI 退出码应为 0，实际 {r.returncode}，stderr={r.stderr[:200]}"
        out = r.stdout
        assert "VERDICT=" in out, f"应输出 VERDICT=，实际:\n{out[:200]}"
        assert "N_SOURCES=" in out, "应输出 N_SOURCES="
        # 解析 KEY=VALUE
        kv = {}
        for ln in out.splitlines():
            if "=" in ln and not ln.startswith("EVIDENCE_LINE="):
                k, _, v = ln.partition("=")
                kv[k] = v
        assert kv.get("VERDICT") in ("HEALTHY", "DEGRADED", "BROKEN", "UNKNOWN"), \
            f"VERDICT 应为合法值，实际 {kv.get('VERDICT')}"
        print(f"  ✓ test_cli_shell_contract passed (verdict={kv.get('VERDICT')})")
    finally:
        os.unlink(path)


# ---------------------------------------------------------------------------
# 测试 8：delta 两次快照为空 → 不崩溃
# ---------------------------------------------------------------------------
def test_delta_empty():
    ds = irqdiag.delta({}, {}, elapsed_s=1.0)
    assert ds.busy == [], "空快照应返回空 busy 列表"
    print("  ✓ test_delta_empty passed")


# ---------------------------------------------------------------------------
# 测试 9：diagnose 不传 text 且 path 不存在 → BROKEN
# ---------------------------------------------------------------------------
def test_broken_missing_path():
    rep = irqdiag.diagnose(path="/nonexistent/path/that/does/not/exist")
    assert rep.verdict == "BROKEN", f"路径不存在应判 BROKEN，实际 {rep.verdict}"
    assert any("无法读取" in e for e in rep.evidence), "evidence 应含无法读取说明"
    print(f"  ✓ test_broken_missing_path passed")


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def main():
    tests = [
        test_parse_device_irqs,
        test_parse_smp_internal_irqs,
        test_healthy_verdict,
        test_broken_verdict,
        test_delta_saturated,
        test_degraded_on_saturation,
        test_cli_shell_contract,
        test_delta_empty,
        test_broken_missing_path,
    ]
    print(f"Running {len(tests)} irqdiag tests...\n")
    failed = 0
    for t in tests:
        try:
            t()
        except AssertionError as e:
            print(f"  ✗ {t.__name__} FAILED: {e}")
            failed += 1
        except Exception as e:
            print(f"  ✗ {t.__name__} ERROR: {type(e).__name__}: {e}")
            failed += 1
    print(f"\n{'='*40}")
    if failed:
        print(f"  {failed}/{len(tests)} tests FAILED")
        sys.exit(1)
    else:
        print(f"  All {len(tests)} tests passed ✓")
        sys.exit(0)


if __name__ == "__main__":
    main()
