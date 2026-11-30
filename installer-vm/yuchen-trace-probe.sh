#!/bin/sh
# ============================================================================
# yuchen-trace-probe.sh — guest 侧调度事件采集探针
#
# 目的：
#   为 core/traceanalyze.py 提供**真实的**运行时调度证据。
#   bootdiag 从串口日志判断「可能是 starvation」，本探针给出「确实是 starvation，
#   而且是 PID xxxx 在等」。
#
# 为什么必须在 guest 内采集：
#   tracefs 挂载在内核自己的 /sys/kernel/tracing 或 /sys/kernel/debug/tracing。
#   宿主侧看到的是**宿主内核**的 tracefs，不是实验内核的 —— 采到的数据
#   与被测系统毫无关系。必须在被测内核自己的上下文里采。
#
# 采集内容（对应《Linux 内核》第 26 章）：
#   sched_wakeup    —— 进程从不可运行变为可运行（起点）
#   sched_switch    —— 进程真正拿到 CPU（终点）
#   只采 sched_switch 会丢掉起点，导致无法算出「等了多久」。
#
# 依赖：
#   trace-cmd（推荐）→ 用 trace-cmd record/report
#   或纯 ftrace（/sys/kernel/tracing）→ 直接读 trace 文件
#   两者都没有 → 明确报告不可用，不伪造数据
#
# 输出：
#   纯文本 trace 报告写到 stdout（由调用方重定向到文件）
#   末尾附加一行元数据：YUCHEN_TRACE_META=...
#
# 用法（guest 内）：sh /yuchen-trace-probe.sh [秒数]
# ============================================================================
set -u

DURATION="${1:-3}"
META="YUCHEN_TRACE_META=unavailable"

# ---------- 定位 tracefs ----------
TRACEFS=""
for d in /sys/kernel/tracing /sys/kernel/debug/tracing /sys/kernel/debug; do
    if [ -d "$d" ] && [ -w "$d" ]; then TRACEFS="$d"; break; fi
done

if [ -z "$TRACEFS" ]; then
    echo "YUCHEN-TRACE-PROBE: tracefs 不可用（未挂载或不可写）"
    echo "$META"
    exit 1
fi

# ---------- 首选 trace-cmd ----------
if command -v trace-cmd >/dev/null 2>&1; then
    OUT="/tmp/yuchen-trace.dat"
    REPORT="/tmp/yuchen-trace-report.txt"
    # 同时采 wakeup 与 switch —— 只采 switch 会丢掉起点
    if trace-cmd record -o "$OUT" \
         -e sched:sched_wakeup -e sched:sched_wakeup_new \
         -e sched:sched_switch \
         sleep "$DURATION" >/dev/null 2>&1 \
       && trace-cmd report -i "$OUT" > "$REPORT" 2>/dev/null \
       && [ -s "$REPORT" ]; then
        cat "$REPORT"
        SW=$(grep -c 'sched_switch:' "$REPORT" 2>/dev/null || echo 0)
        WK=$(grep -c 'sched_wakeup' "$REPORT" 2>/dev/null || echo 0)
        echo "YUCHEN-TRACE-PROBE: trace-cmd 采集完成"
        echo "YUCHEN_TRACE_META=tool=trace-cmd switches=$SW wakeups=$WK duration=${DURATION}s"
        exit 0
    fi
    echo "YUCHEN-TRACE-PROBE: trace-cmd 采集失败，回退到 ftrace"
fi

# ---------- 回退：纯 ftrace ----------
TRACE_FILE="$TRACEFS/trace"
if [ ! -w "$TRACE_FILE" ]; then
    echo "YUCHEN-TRACE-PROBE: trace 文件不可写（$TRACE_FILE）"
    echo "$META"
    exit 1
fi

EVENTS_DIR="$TRACEFS/events/sched"
if [ ! -d "$EVENTS_DIR" ]; then
    echo "YUCHEN-TRACE-PROBE: sched 事件目录不存在（内核未开 sched tracepoints）"
    echo "$META"
    exit 1
fi

# 清 buffer 并使能事件
: > "$TRACE_FILE" 2>/dev/null || true
for ev in sched_wakeup sched_wakeup_new sched_switch; do
    [ -f "$EVENTS_DIR/$ev/enable" ] && echo 1 > "$EVENTS_DIR/$ev/enable" 2>/dev/null
done
[ -f "$EVENTS_DIR/sched/enable" ] && echo 1 > "$EVENTS_DIR/sched/enable" 2>/dev/null
[ -w "$TRACEFS/tracing_on" ] && echo 1 > "$TRACEFS/tracing_on" 2>/dev/null

sleep "$DURATION"

# 停止采集
[ -w "$TRACEFS/tracing_on" ] && echo 0 > "$TRACEFS/tracing_on" 2>/dev/null

if [ ! -s "$TRACE_FILE" ]; then
    echo "YUCHEN-TRACE-PROBE: ftrace buffer 为空"
    echo "$META"
    exit 1
fi

cat "$TRACE_FILE"

SW=$(grep -c 'sched_switch:' "$TRACE_FILE" 2>/dev/null || echo 0)
WK=$(grep -c 'sched_wakeup' "$TRACE_FILE" 2>/dev/null || echo 0)
echo "YUCHEN-TRACE-PROBE: ftrace 采集完成"
echo "YUCHEN_TRACE_META=tool=ftrace switches=$SW wakeups=$WK duration=${DURATION}s"
exit 0
