#!/usr/bin/env python3
"""tests/test_timingdiag.py — 时间子系统状态诊断器自测

用合成 dmesg 驱动，覆盖文章《Linux 时间子系统深度解析》的五个误区。
每个误区都有一条**反证断言**：证明诊断器不会犯同样的错。
"""
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import timingdiag

PASS = 0
FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ✓ {name}")
    else:
        FAIL += 1
        print(f"  ✗ {name}  {detail}")


def diag(lines):
    return timingdiag.diagnose("\n".join(lines))


def main():
    print("\n[1] 健康启动：单次切换到 tsc")
    rep = diag([
        "[    0.000000] Linux version 7.4-rc5-yuchen",
        "[    0.123456] clocksource: tsc: mask: 0xffffffffffffffff max_cycles: 0x1e45d5a40 max_idle_ns: 440795202120 ns",
        "[    0.234567] Switched to clocksource tsc",
    ])
    check("判定 HEALTHY", rep.verdict == "HEALTHY", rep.verdict)
    check("当前源 tsc", rep.current_clocksource == "tsc", rep.current_clocksource)
    check("仅一次切换", len(rep.clocksource_history) == 1,
          str(rep.clocksource_history))
    check("有 CS_STABLE info", any(f.code == "CS_STABLE" for f in rep.findings))

    print("\n[2] 误区1：jiffies 不是主时钟源 —— 落到 jiffies 应判 BROKEN")
    rep = diag([
        "[    0.100000] clocksource: jiffies: mask: 0xffffffff max_cycles: 0xffffffff max_idle_ns: 7645041785100000 ns",
        "[    0.200000] Switched to clocksource jiffies",
        "[    2.000000] Switched to clocksource tsc",
        "[    5.000000] Clocksource tsc unstable (delta = -123456789 ns)",
        "[    5.100000] Switched to clocksource jiffies",
    ])
    check("判定 BROKEN（有 critical）", rep.verdict == "BROKEN", rep.verdict)
    check("检出 FALLBACK_TO_JIFFIES",
          any(f.code == "FALLBACK_TO_JIFFIES" for f in rep.findings),
          [f.code for f in rep.findings])
    check("检出 CLOCKSOURCE_UNSTABLE",
          any(f.code == "CLOCKSOURCE_UNSTABLE" for f in rep.findings))
    check("unstable 源为 tsc", "tsc" in rep.unstable_sources,
          str(rep.unstable_sources))
    check("当前源是 jiffies", rep.current_clocksource == "jiffies")

    print("\n[3] 误区2：看到 hrtimer ≠ 高精度启用")
    # hrtimer: interrupt took 行只代表 hrtimer 在跑，不代表 hres_active。
    # 诊断器不能因为看到 hrtimer 就判 HEALTHY —— 它必须看 clocksource 状态。
    rep = diag([
        "[    0.200000] Switched to clocksource tsc",
        "[    1.000000] Clocksource tsc unstable (delta = 999 ns)",
        "[    1.100000] Switched to clocksource acpi_pm",
        "[    3.000000] hrtimer: interrupt took 50000 ns",
    ])
    check("有 hrtimer 但 clocksource 降级 → 不判 HEALTHY",
          rep.verdict != "HEALTHY", rep.verdict)
    check("检出降级（多次切换）",
          any(f.code == "CS_RESELECT" for f in rep.findings))

    print("\n[4] 误区3：clockevent/clocksource 正交 —— 不混淆")
    # 诊断器只认 clocksource 选型行，不把 clockevent 注册行当时间源。
    rep = diag([
        "[    0.200000] Switched to clocksource tsc",
        "[    0.300000] clockevent device: lapic, features: ONESHOT",
    ])
    check("clockevent 行不产生 clocksource 切换",
          len(rep.clocksource_history) == 1, str(rep.clocksource_history))
    check("判定 HEALTHY", rep.verdict == "HEALTHY")

    print("\n[5] watchdog 长读数间隔 → WARN 而非忽略")
    rep = diag([
        "[    0.200000] Switched to clocksource tsc",
        "[   12.000000] Long readout interval, skipping watchdog check: cs_nsec - wd_nsec = 123456789",
    ])
    check("判定 DEGRADED", rep.verdict == "DEGRADED", rep.verdict)
    check("检出 WATCHDOG_SKIP",
          any(f.code == "WATCHDOG_SKIP" for f in rep.findings))

    print("\n[6] max_idle_ns 异常小 → tickless 受限")
    rep = diag([
        "[    0.200000] clocksource: unstable_source: mask: 0xffff max_cycles: 0xffff max_idle_ns: 500 ns",
        "[    0.300000] Switched to clocksource unstable_source",
    ])
    check("检出 MAX_IDLE_TOO_SMALL",
          any(f.code == "MAX_IDLE_TOO_SMALL" for f in rep.findings),
          [f.code for f in rep.findings])
    check("判定 DEGRADED", rep.verdict == "DEGRADED", rep.verdict)

    print("\n[7] 误区4：cascade 是历史 —— 不把 timer wheel 当瓶颈")
    # 日志里出现 timer/timer wheel 关键字不该触发任何 critical。
    rep = diag([
        "[    0.200000] Switched to clocksource tsc",
        "[    0.500000] timer: 16.000000 XXX",
    ])
    check("timer wheel 关键字不产生 critical",
          len(rep.critical_findings) == 0)

    print("\n[8] 证据不足 ≠ 健康")
    rep = diag(["[    0.000000] Linux version 7.4-rc5-yuchen"])
    check("无证据判定 UNKNOWN", rep.verdict == "UNKNOWN", rep.verdict)
    check("给出补证据建议",
          "dmesg" in timingdiag.format_report(rep))

    print("\n[9] ANSI 归一化（systemd 彩色插断）")
    rep = diag([
        "[    0.200000] \x1b[0;1;39mSwitched to clocksource tsc\x1b[0m",
    ])
    check("彩色行仍能解析", rep.current_clocksource == "tsc",
          rep.current_clocksource)

    print("\n[10] CLI 契约")
    tmp = tempfile.mkdtemp(prefix="timingdiag_")
    p = os.path.join(tmp, "dmesg.log")
    with open(p, "w") as f:
        f.write("\n".join([
            "[    0.100000] Clocksource tsc unstable (delta = 1)",
            "[    0.200000] Switched to clocksource jiffies",
        ]))
    # --shell
    r = subprocess.run([sys.executable, "-m", "core.timingdiag", p, "--shell"],
                       capture_output=True, text=True)
    env = dict(line.split("=", 1) for line in r.stdout.strip().splitlines() if "=" in line)
    check("shell 退出码 2（BROKEN）", r.returncode == 2, str(r.returncode))
    check("TIMING_VERDICT=BROKEN", env.get("TIMING_VERDICT") == "BROKEN", str(env))
    check("TIMING_CURRENT=jiffies", env.get("TIMING_CURRENT") == "jiffies", str(env))
    # --json
    r = subprocess.run([sys.executable, "-m", "core.timingdiag", p, "--json"],
                       capture_output=True, text=True)
    try:
        j = json.loads(r.stdout)
        check("JSON 可解析", True)
        check("JSON findings 非空", len(j["findings"]) > 0)
    except Exception as e:
        check("JSON 可解析", False, str(e))
    os.unlink(p)
    os.rmdir(tmp)

    print(f"\n=== 时间子系统诊断器自测 {'通过' if FAIL == 0 else '失败'} "
          f"({PASS}/{PASS + FAIL}) ===")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
