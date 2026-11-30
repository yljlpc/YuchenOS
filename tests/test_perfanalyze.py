#!/usr/bin/env python3
"""tests/test_perfanalyze.py — CPU 消耗形态分析器自测

覆盖第 27 章的核心方法论：区分「等 CPU」与「烧 CPU」。
关键洞察：task-clock 与 cpu-clock 的范围不同 —— 单看 perf 数字会误判，
必须结合 wall-clock 与任务状态。
"""
import os
import sys
import json
import tempfile
import subprocess

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import perfanalyze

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


def main():
    print("\n[1] 无数据 → NO_DATA")
    rep = perfanalyze.analyze()
    check("判定 NO_DATA", rep.verdict == "NO_DATA", rep.verdict)

    print("\n[2] 烧 CPU：task-clock 接近 wall-clock")
    # 4.0 sec task-clock / 4.2 sec elapsed → 95% → CPU_BOUND
    stat = """
 Performance counter stats for 'system-wide':

      4,000.00 msec task-clock:u              #    0.952 CPUs utilized
         1,234 context-switches
        20,000 page-faults

       4.200000 seconds elapsed
"""
    rep = perfanalyze.analyze(stat_text=stat)
    check("task-clock 解析", rep.task_clock_ms is not None,
          f"tc={rep.task_clock_ms}")
    check("CPU 占比 ≈95%", rep.util_ratio is not None and rep.util_ratio > 0.9,
          f"util={rep.util_ratio}")
    check("判定 CPU_BOUND", rep.verdict == "CPU_BOUND", rep.verdict)
    check("理由含'烧 CPU'", any("烧 CPU" in r for r in rep.reasons), rep.reasons)

    print("\n[3] 等 CPU（STARVED）：状态 R 但 CPU 占比极低")
    # 两轮采样：utime/stime 几乎不变，但状态是 R（可运行）
    proc = """
ROUND=1
TASK pid=100 comm=worker state=R utime=10 stime=5
ROUND=2
ELAPSED_MS=1000
TASK pid=100 comm=worker state=R utime=10 stime=5
"""
    rep = perfanalyze.analyze(proc_text=proc)
    check("解析到两轮采样", len(rep.rounds) == 2, str(len(rep.rounds)))
    check("判定 STARVED", rep.verdict == "STARVED", rep.verdict)
    check("理由是推断不是证明",
          any("推断" in r and "证明" in r for r in rep.reasons), rep.reasons)
    check("给出 ftrace 确认路径",
          any("traceanalyze" in r or "ftrace" in r for r in rep.reasons))

    print("\n[4] 等 I/O（IO_WAIT）：状态 D 占多数")
    proc = """
ROUND=1
TASK pid=200 comm=reader state=D utime=1 stime=1
TASK pid=201 comm=helper state=S utime=1 stime=1
TASK pid=202 comm=worker state=D utime=1 stime=1
ELAPSED_MS=1000
"""
    rep = perfanalyze.analyze(proc_text=proc)
    check("状态分布含 D=2", rep.state_breakdown.get("D") == 2,
          str(rep.state_breakdown))
    check("判定 IO_WAIT", rep.verdict == "IO_WAIT", rep.verdict)
    check("理由指向存储栈",
          any("存储" in r or "I/O" in r or "块设备" in r for r in rep.reasons))

    print("\n[5] 反证：D 状态不能判成 STARVED")
    # 即使 CPU 占比低，只要多数是 D，就该是 IO_WAIT 而非 STARVED
    check("IO_WAIT 不是 STARVED", rep.verdict != "STARVED")

    print("\n[6] perf stat CPU% 兜底路径（无 /proc 采样）")
    stat = """
      100.00 msec task-clock:u
        10.00% CPU
       0.100000 seconds elapsed
"""
    rep = perfanalyze.analyze(stat_text=stat)
    # util_ratio = 100ms / 100ms = 1.0 → CPU_BOUND 走第2条
    check("有 CPU% 时判 CPU_BOUND", rep.verdict == "CPU_BOUND", rep.verdict)

    print("\n[7] task-clock vs cpu-clock 范围不同（第27章关键）")
    # task-clock 是本进程任务时钟，cpu-clock 是 CPU 时钟；
    # 解析器必须把它们分开存，不能混为一个事件。
    stat = """
      1,000.00 msec task-clock
      1,500.00 msec cpu-clock
       2.000000 seconds elapsed
"""
    rep = perfanalyze.analyze(stat_text=stat)
    check("task-clock 单独存", rep.task_clock_ms == 1000.0,
          f"tc={rep.task_clock_ms}")
    check("cpu-clock 不覆盖 task-clock", rep.events.get("cpu-clock-ms") == 1500.0,
          f"events={rep.events}")
    check("util 用 task-clock 算", abs(rep.util_ratio - 0.5) < 0.01,
          f"util={rep.util_ratio}")

    print("\n[8] 热点符号解析")
    report = """
# Samples: 1K of event 'cpu-clock'
# Event count (approx.): 1000

# Overhead  Command  Shared Object  Symbol
# ........  .......  .............  ......
#
    60.00%  worker   libc.so.6      [.] busy_loop
    25.00%  worker   libc.so.6      [.] memcpy
    15.00%  worker   [kernel]       [k] schedule
"""
    rep = perfanalyze.analyze(report_text=report)
    check("解析到热点", len(rep.hotspots) >= 3, str(rep.hotspots))
    check("top1 是 busy_loop",
          rep.top_hotspots and rep.top_hotspots[0][0] == "busy_loop",
          str(rep.top_hotspots[:2]))

    print("\n[9] CLI 契约")
    tmp = tempfile.mkdtemp(prefix="perfanalyze_")
    p = os.path.join(tmp, "proc.txt")
    with open(p, "w") as f:
        f.write("ROUND=1\nTASK pid=1 comm=w state=R utime=1 stime=1\n"
                "ROUND=2\nELAPSED_MS=1000\nTASK pid=1 comm=w state=R utime=1 stime=1\n")
    r = subprocess.run([sys.executable, "-m", "core.perfanalyze", "--proc", p, "--shell"],
                       capture_output=True, text=True)
    env = dict(line.split("=", 1) for line in r.stdout.strip().splitlines() if "=" in line)
    check("shell 退出码 1（STARVED）", r.returncode == 1, str(r.returncode))
    check("PERF_VERDICT=STARVED", env.get("PERF_VERDICT") == "STARVED", str(env))
    r = subprocess.run([sys.executable, "-m", "core.perfanalyze", "--proc", p, "--json"],
                       capture_output=True, text=True)
    try:
        j = json.loads(r.stdout)
        check("JSON 可解析", True)
        check("JSON verdict 正确", j["verdict"] == "STARVED", j["verdict"])
    except Exception as e:
        check("JSON 可解析", False, str(e))
    os.unlink(p)
    os.rmdir(tmp)

    print(f"\n=== CPU 消耗形态分析器自测 {'通过' if FAIL == 0 else '失败'} "
          f"({PASS}/{PASS + FAIL}) ===")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
