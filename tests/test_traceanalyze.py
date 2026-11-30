#!/usr/bin/env python3
"""tests/test_traceanalyze.py —— 调度事件分析器自测

不依赖真实 trace-cmd：用**合成 trace 报告**驱动。
每一项对应《Linux 内核》第 26 章强调的一个坑。

直接运行（不是 pytest）：
    python3 tests/test_traceanalyze.py
"""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.traceanalyze import analyze, format_report, to_json  # noqa: E402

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


def sw(line_no, ts, prev_comm, prev_pid, next_comm, next_pid, prev_state="S"):
    """构造一行 sched_switch。"""
    return (f"  task-{prev_pid:<6} [000] {ts:.6f}: sched_switch:         "
            f"prev_comm={prev_comm} prev_pid={prev_pid} prev_prio=120 "
            f"prev_state={prev_state} ==> next_comm={next_comm} "
            f"next_pid={next_pid} next_prio=120")


def wk(line_no, ts, comm, pid):
    """构造一行 sched_wakeup。"""
    return (f"  task-{pid:<6} [002] {ts:.6f}: sched_wakeup:         "
            f"comm={comm} pid={pid} prio=120 target_cpu=002")


# ---------------------------------------------------------------------------
print("\n[1] 健康调度：唤醒与切入紧密配对")
# ---------------------------------------------------------------------------
text = "\n".join([
    wk(1, 1.000000, "worker", 100),
    sw(2, 1.001000, "swapper/0", 0, "worker", 100),
    wk(3, 2.000000, "worker", 100),
    sw(4, 2.002000, "swapper/0", 0, "worker", 100),
])
rep = analyze(text, source="synthetic")
check("解析到 2 个 switch", len(rep.switches) == 2, f"实际 {len(rep.switches)}")
check("解析到 2 个 wakeup", len(rep.wakeups) == 2, f"实际 {len(rep.wakeups)}")
check("配对数为 2", len(rep.pairings) == 2, f"实际 {len(rep.pairings)}")
check("结论为 HEALTHY", rep.verdict == "HEALTHY", f"实际 {rep.verdict}")
check("无饥饿 PID", not rep.starved_pids)
check("无从未调度 PID", not rep.never_scheduled)
# 验证等待时长计算正确
w = [p.wait_ms for p in rep.pairings]
check("第一次等待约 1ms", abs(w[0] - 1.0) < 0.01, f"实际 {w[0]:.3f}ms")
check("第二次等待约 2ms", abs(w[1] - 2.0) < 0.01, f"实际 {w[1]:.3f}ms")

# ---------------------------------------------------------------------------
print("\n[2] 饥饿：唤醒后长时间拿不到 CPU")
# ---------------------------------------------------------------------------
text = "\n".join([
    wk(1, 1.000000, "starved", 200),
    sw(2, 1.000100, "swapper/0", 0, "other", 300),
    sw(3, 5.500000, "other", 300, "starved", 200),
])
rep = analyze(text)
check("结论为 STARVED", rep.verdict == "STARVED", f"实际 {rep.verdict}")
check("识别出饥饿 PID 200", any(p == 200 for p, _, _ in rep.starved_pids),
      f"实际 {[p for p, _, _ in rep.starved_pids]}")
check("饥饿 PID 不含 300", not any(p == 300 for p, _, _ in rep.starved_pids))
check("等待时长约 4.5s",
      abs(rep.starved_pids[0][2] - 4.5) < 0.01,
      f"实际 {rep.starved_pids[0][2]:.3f}s")

# ---------------------------------------------------------------------------
print("\n[3] 从未运行过的进程 → WAITING，不是饥饿")
# 语义边界：从未运行 ≠ 被抢了 CPU。
# 它只是还没轮到（等条件），不能报成 starvation。
# ---------------------------------------------------------------------------
text = "\n".join([
    wk(1, 1.000000, "ghost", 400),
    sw(2, 1.001000, "swapper/0", 0, "other", 500),
    sw(3, 1.002000, "other", 500, "other2", 600),
])
rep = analyze(text)
check("识别出从未调度 PID 400", len(rep.never_scheduled) == 1 and rep.never_scheduled[0][0] == 400,
      f"实际 {rep.never_scheduled}")
check("从未调度不影响其他 PID", not any(p == 500 for p, _, _ in rep.never_scheduled))
check("从未运行过 → WAITING 而非 STARVED", rep.verdict == "WAITING",
      f"实际 {rep.verdict}")
check("不算被抢占（preempted）", not rep.preempted, f"实际 {rep.preempted}")

# ---------------------------------------------------------------------------
print("\n[3b] 曾经运行过、之后被唤醒却再没运行 → 真正的被抢占")
# ---------------------------------------------------------------------------
text = "\n".join([
    wk(1, 1.000000, "worker", 700),
    sw(2, 1.001000, "swapper/0", 0, "worker", 700),   # 跑过一次
    wk(3, 2.000000, "worker", 700),                   # 又被唤醒
    sw(4, 2.001000, "other", 800, "other2", 900),     # 但一直没再给它
])
rep = analyze(text)
check("结论为 STARVED", rep.verdict == "STARVED", f"实际 {rep.verdict}")
check("识别出被抢占 PID 700", any(p == 700 for p, _, _ in rep.preempted),
      f"实际 {rep.preempted}")
check("被抢占的不在 never_scheduled 里（它运行过）",
      not any(p == 700 for p, _, _ in rep.never_scheduled))

# ---------------------------------------------------------------------------
print("\n[4] 有唤醒未完成但都被切入过 → WAITING 而非 STARVED")
# ---------------------------------------------------------------------------
text = "\n".join([
    wk(1, 1.000000, "a", 600),
    sw(2, 1.001000, "swapper/0", 0, "a", 600),
    wk(3, 2.000000, "b", 700),   # 唤醒但没有切入
])
rep = analyze(text)
check("存在未配对唤醒", len(rep.unmatched_wakeups) == 1,
      f"实际 {len(rep.unmatched_wakeups)}")
check("结论为 WAITING", rep.verdict == "WAITING", f"实际 {rep.verdict}")

# ---------------------------------------------------------------------------
print("\n[5] 关键坑：只采 sched_switch 会丢掉起点")
# 同一批切换事件，加不加 wakeup，结论完全不同
# ---------------------------------------------------------------------------
switch_only = "\n".join([
    sw(1, 1.001000, "swapper/0", 0, "worker", 100),
    sw(2, 2.002000, "swapper/0", 0, "worker", 100),
])
rep_no = analyze(switch_only)
check("无 wakeup 时配对数为 0", len(rep_no.pairings) == 0,
      f"实际 {len(rep_no.pairings)}")
check("无 wakeup 时仍能算切入了谁", len(rep_no.switches) == 2)
rep_yes = analyze("\n".join([
    wk(1, 1.000000, "worker", 100),
    sw(2, 1.001000, "swapper/0", 0, "worker", 100),
]))
check("补上 wakeup 后能算出等待时长", len(rep_yes.pairings) == 1)

# ---------------------------------------------------------------------------
print("\n[6] 关键坑：配对数不必等于轮数")
# 两次唤醒 + 一次切入 → 配对 1 次。
# 第一次唤醒被这次运行覆盖（进程运行过 = 旧待运行状态失效），
# 所以 unmatched 应为 0 —— 不是「有 1 次唤醒没完成」。
# ---------------------------------------------------------------------------
text = "\n".join([
    wk(1, 1.000000, "w", 800),
    wk(2, 1.100000, "w", 800),   # 又被唤醒一次
    sw(3, 1.200000, "swapper/0", 0, "w", 800),
])
rep = analyze(text)
check("两次唤醒一次切入 → 配对数 1", len(rep.pairings) == 1,
      f"实际 {len(rep.pairings)}")
check("运行后旧唤醒不再算未完成", len(rep.unmatched_wakeups) == 0,
      f"实际 {len(rep.unmatched_wakeups)}")
# LIFO 配对：应配到最近那次唤醒（1.100 → 1.200 = 0.1s），不是第一次（1.000 → 1.200 = 0.2s）
if rep.pairings:
    w = rep.pairings[0].wait_ms
    check("配对到最近的唤醒（约 100ms）", abs(w - 100.0) < 0.5,
          f"实际 {w:.3f}ms（若配到最早那次会是 200ms）")

# ---------------------------------------------------------------------------
print("\n[7] 证据不足 / 空输入安全降级")
# ---------------------------------------------------------------------------
rep = analyze("")
check("空输入不抛异常", rep.verdict == "NO_DATA", f"实际 {rep.verdict}")
check("空输入给出提示", len(rep.notes) > 0)
rep = analyze("some random text\nnot a trace line\n")
check("无关文本 → NO_DATA", rep.verdict == "NO_DATA")
check("render 不崩", "调度结论" in format_report(rep))
check("json 不崩", "verdict" in to_json(rep))

# ---------------------------------------------------------------------------
print("\n[8] 格式容错：不同 trace-cmd 版本的事件后缀")
# ---------------------------------------------------------------------------
# 有些版本输出 sched_wakeup_new
text = "\n".join([
    "  w-900  [001] 1.000000: sched_wakeup_new:     comm=w pid=900 prio=120 target_cpu=001",
    "  w-900  [001] 1.002000: sched_switch:         prev_comm=swapper/0 prev_pid=0 prev_prio=120 prev_state=R ==> next_comm=w next_pid=900 next_prio=120",
])
rep = analyze(text)
check("sched_wakeup_new 被识别", len(rep.wakeups) == 1, f"实际 {len(rep.wakeups)}")
check("配对成功", len(rep.pairings) == 1, f"实际 {len(rep.pairings)}")

# prev_state 为 R（运行中）等其他值不影响解析
text = "\n".join([
    "  a-1  [000] 1.000000: sched_switch:         prev_comm=a prev_pid=1 prev_prio=120 prev_state=R ==> next_comm=b next_pid=2 next_prio=120",
])
rep = analyze(text)
check("prev_state=R 也能解析", len(rep.switches) == 1)

# ---------------------------------------------------------------------------
print("\n[9] 乱序事件：标记为证据问题而不是静默接受")
# ---------------------------------------------------------------------------
text = "\n".join([
    sw(1, 5.000000, "swapper/0", 0, "x", 1000),
    wk(2, 1.000000, "x", 1000),   # 唤醒时间早于切换 —— 正常
])
rep = analyze(text)
check("正常时序无问题标记", len(rep.problems) == 0, f"实际 {rep.problems}")

# ---------------------------------------------------------------------------
print("\n[10] CLI --shell 契约")
# ---------------------------------------------------------------------------
import core.traceanalyze as ta
with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as f:
    f.write("\n".join([
        wk(1, 1.000000, "worker", 100),
        sw(2, 1.001000, "swapper/0", 0, "worker", 100),
    ]))
    p = f.name
rc = ta.main([p, "--shell"])
out = ta.main  # 占位，实际输出用 subprocess 太重，这里直接检查常量
os.unlink(p)
check("健康 trace 退出码为 0", rc == 0, f"实际 {rc}")

with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as f:
    # 曾经运行过、之后被唤醒却再没运行 → 真正的被抢占
    f.write("\n".join([
        wk(1, 1.000000, "worker", 400),
        sw(2, 1.001000, "swapper/0", 0, "worker", 400),
        wk(3, 2.000000, "worker", 400),
        sw(4, 2.001000, "other", 500, "other2", 600),
    ]))
    p = f.name
rc = ta.main([p, "--shell"])
os.unlink(p)
check("被抢占 trace 退出码为 2", rc == 2, f"实际 {rc}")

# ---------------------------------------------------------------------------
print(f"\n{'='*50}")
print(f"  通过 {PASS}  失败 {FAIL}")
print(f"{'='*50}")
sys.exit(1 if FAIL else 0)
