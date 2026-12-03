#!/usr/bin/env python3
"""
tests/test_bootdiag.py — 启动阶段诊断器自测
=================================================================
用**合成串口日志**驱动，不依赖真实 QEMU / ISO 产物，保证 CI 与任何环境结果一致。

覆盖的六类判定：
  1. 阶段识别与时间线（含 ANSI 归一化、时间戳优先）
  2. 失败分类（硬失败 / 等条件 / 抢不到 CPU / 无进展）
  3. 健康度（HEALTHY / DEGRADED / BROKEN / UNHEALTHY）—— 核心
  4. 阶段卡住检测（含 switch_root 假阳性回归）
  5. 容量越界量化（跨行找 sector/limit）
  6. CLI --shell 输出契约

运行： python3 tests/test_bootdiag.py
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core import bootdiag


# ---------------------------------------------------------------------------
# 合成日志片段
# ---------------------------------------------------------------------------
def _log_healthy() -> str:
    """完全健康的启动：走到 multi-user.target，无任何失败特征。"""
    return "\n".join([
        "SeaBIOS (version 1.17.0-debian-1.17.0-ok1)",
        "iPXE (https://ipxe.org) 00:03.0 CA00 PCI2.10 PnP PMM+7EFCBE00",
        "Booting the kernel (entry_offset: 0x000000000247f7c0).",
        "[    0.000000] Linux version 7.4.0-rc2-yuchen (gcc 15.2.0) #5 SMP",
        "[    1.771973] Freeing unused kernel image (initmem) memory: 3008K",
        "[    2.433233] stage: 00-mount-proc-sys-dev ok",
        "[    2.462731] stage: 10-modules ok",
        "[    2.905138] stage: 60-switch-root starting (exec as PID 1)",
        "yuchen-init[60]: switch_root to /newroot with /sbin/init (path on real root)",
        "[    4.055797] systemd[1]: systemd 257.13 running in system mode",
        "[    5.661125] systemd[1]: Reached target paths.target - Path Units.",
        "[    9.100000] systemd[1]: Reached target multi-user.target - Multi-User System.",
        "[    9.200000] systemd[1]: Started Serial Getty on ttyS0.",
        "yuchenOS login: ",
    ])


def _log_media_overrun() -> str:
    """介质容量越界：引导链路走完了，但 rootfs 所在介质差 88 MiB。

    这是实测 YuchenOS-7.4.0-rc4 的真实形态：
      - systemd 用 ANSI 转义序列插断了 "Reached target multi-user.target"，
        裸 grep 匹配不到 → 旧判定逻辑会误判为 PASS；
      - 存在硬失败特征 → 健康度应为 DEGRADED。
    """
    return "\n".join([
        "SeaBIOS (version 1.17.0-debian-1.17.0-ok1)",
        "[    0.000000] Linux version 7.4.0-rc2-yuchen",
        "[    1.771973] Freeing unused kernel image (initmem) memory: 3008K",
        "[    2.433233] stage: 00-mount-proc-sys-dev ok",
        "[    2.905138] stage: 60-switch-root starting (exec as PID 1)",
        "yuchen-init[60]: switch_root to /newroot with /sbin/init",
        "[    4.055797] systemd[1]: systemd 257.13 running in system mode",
        "[    4.446394] kworker/u8:0: attempt to access beyond end of device",
        "[    4.446394] sr0: rw=8912896, sector=3559948, nr_sectors = 8 limit=3379200",
        "[    4.454495] I/O error, dev loop0, sector 3518336 op 0x0:(READ) flags 0x88",
        "[    4.462303] Buffer I/O error on dev loop0, logical block 439792",
        "[    4.468322] systemd-gpt-auto-generator[151]: /dev/loop0: Cannot dissect image",
        # systemd 彩色输出：ANSI 序列插在 target 名之前
        "[\x1b[0;32m  OK  \x1b[0m] Reached target \x1b[0;1;39mmulti-user.target\x1b[0m - Multi-User System.",
        "[    7.424380] [FAILED] Failed to start systemd-remount-fs.service - Remount Root.",
    ])


def _log_starvation() -> str:
    """调度停滞：进程抢不到 CPU。"""
    return "\n".join([
        "SeaBIOS (version 1.17.0)",
        "[    0.000000] Linux version 7.4.0-rc2-yuchen",
        "[    2.433233] stage: 00-mount-proc-sys-dev ok",
        "[   30.000000] BUG: soft lockup - CPU#0 stuck for 22s!",
        "[   45.000000] INFO: task kworker/0:1:123 blocked for more than 30 seconds.",
        "[   46.000000] rcu: INFO: rcu_sched detected stalls on CPUs/tasks: 0-1/0",
    ])


def _log_panic() -> str:
    """内核 panic。"""
    return "\n".join([
        "SeaBIOS (version 1.17.0)",
        "[    0.000000] Linux version 7.4.0-rc2-yuchen",
        "[    2.433233] stage: 00-mount-proc-sys-dev ok",
        "[    3.000000] Kernel panic - not syncing: VFS: Unable to mount root fs",
        "[    3.001000] CPU: 0 PID: 1 Comm: systemd Not tainted",
    ])


def _log_stage_stall() -> str:
    """某个 init 阶段起了步但没完成 —— 卡在等条件。"""
    return "\n".join([
        "SeaBIOS (version 1.17.0)",
        "[    0.000000] Linux version 7.4.0-rc2-yuchen",
        "[    2.433233] stage: 00-mount-proc-sys-dev ok",
        "[    2.506328] stage: 30-luks starting",
        "[    2.900000] yuchen-init[30]: waiting for LUKS slot to unlock",
        "[    9.900000] yuchen-init[30]: still waiting for LUKS slot to unlock",
    ])


def _log_warn_soft() -> str:
    """内核 WARN 软告警：系统照样走到 multi-user.target，但内核报告了缺陷。

    这是第 24 章的核心形态 —— WARN 不中断启动。
    只看「是否到达用户空间」会判成 PASS，必须被识别为 DEGRADED。
    """
    return "\n".join([
        "SeaBIOS (version 1.17.0-debian-1.17.0-ok1)",
        "[    0.000000] Linux version 7.4.0-rc4-yuchen (gcc 15.2.0) #7 SMP",
        "[    1.771973] Freeing unused kernel image (initmem) memory: 3008K",
        "[    2.433233] stage: 00-mount-proc-sys-dev ok",
        "[    2.905138] stage: 60-switch-root starting (exec as PID 1)",
        "yuchen-init[60]: switch_root to /newroot with /sbin/init",
        "[    4.055797] systemd[1]: systemd 257.13 running in system mode",
        # ---- WARN 告警 + 调用栈 ----
        "[   12.345678] WARNING: CPU: 0 PID: 1234 at kernel/sched/core.c:1234 warn_smp_preempt+0x73/0x100",
        "[   12.345679] Modules linked in: yuchen_drm xhci_hcd",
        "[   12.345680] CPU: 0 PID: 1234 Comm: yuchen-install Tainted: G        W  OE 5.15.0-rc",
        "[   12.345681] Call Trace:",
        "[   12.345682]  <TASK>",
        "[   12.345683]  dump_stack_lvl+0x48/0x60",
        "[   12.345684]  ? __warn+0x91/0x100",
        "[   12.345685]  warn_smp_preempt+0x73/0x100",
        "[   12.345686]  ? __pfx___warn+0x10/0x10",
        "[   12.345687]  preempt_schedule+0x38/0xc0",
        "[   12.345688]  ? schedule+0x2a1/0x830",
        "[   12.345689]  schedule_timeout+0x75/0x140",
        "[   12.345690]  wait_for_completion+0x2c/0x50",
        "[   12.345691]  yuchen_probe_device+0x142/0x3a0",
        "[   12.345692]  do_one_initcall+0x63/0x340",
        # ---- 引导链路照常走完 ----
        "[    5.661125] systemd[1]: Reached target paths.target - Path Units.",
        "[    9.100000] systemd[1]: Reached target multi-user.target - Multi-User System.",
        "[    9.200000] systemd[1]: Started Serial Getty on ttyS0.",
        "yuchenOS login: ",
    ])


def _log_oops_soft() -> str:
    """Oops：进程级异常，未必整机崩溃。"""
    return "\n".join([
        "SeaBIOS (version 1.17.0)",
        "[    0.000000] Linux version 7.4.0-rc4-yuchen",
        "[    2.433233] stage: 00-mount-proc-sys-dev ok",
        "[    3.100000] Oops: 0002 [#1] SMP PTI",
        "[    3.100500] CPU: 0 PID: 99 Comm: yuchen-probe Not tainted",
        "[    3.101000] Call Trace:",
        "[    3.101100]  ? yuchen_probe_device+0x142/0x3a0",
        "[    3.101200]  do_one_initcall+0x63/0x340",
        "[    9.100000] systemd[1]: Reached target multi-user.target - Multi-User System.",
    ])


def _log_warn_before_userspace() -> str:
    """WARN 出现在到达用户空间之前 → UNHEALTHY（不是 BROKEN）。"""
    return "\n".join([
        "SeaBIOS (version 1.17.0)",
        "[    0.000000] Linux version 7.4.0-rc4-yuchen",
        "[    2.433233] stage: 00-mount-proc-sys-dev ok",
        "[    3.000000] WARNING: CPU: 0 PID: 1 at kernel/printk/printk.c:2102 vprintk_emit+0x1a/0x20",
        "[    3.100000] Call Trace:",
        "[    3.101000]  ? __warn+0x91/0x100",
    ])


def _log_oom_soft() -> str:
    """OOM killer + fork 失败：内存耗尽，系统继续跑但已降级。"""
    return "\n".join([
        "SeaBIOS (version 1.17.0)",
        "[    0.000000] Linux version 7.4.0-rc4-yuchen",
        "[    2.433233] stage: 00-mount-proc-sys-dev ok",
        # OOM 行（新旧内核两种措辞）
        "[    8.000000] Out of memory: Killed process 512 (yuchen-gui) total-vm:2097152kB",
        "[    8.000100] oom-kill:constraint=CONSTRAINT_NONE,totalpages=131071",
        # 下游：fork 资源不足
        "[    8.500000] fork: Can't allocate task",
        "[    8.500100] bash: fork: retry: Resource temporarily unavailable",
        # 引导链路照常走完 → 看着绿了其实烂着
        "[    9.100000] systemd[1]: Reached target multi-user.target - Multi-User System.",
        "yuchenOS login: ",
    ])


def _log_no_false_oom() -> str:
    """回归：正常日志里 systemd 的 memory limit 措辞不该误判成 OOM。

    'out of memory' 这个短语在 systemd 的 MemoryLimit 报错里很常见，
    但内核 OOM killer 的明确措辞是 `Out of memory: Killed process` 或
    `oom-kill:constraint=` —— 规则必须要求这个特征，避免误判。
    """
    return "\n".join([
        "SeaBIOS (version 1.17.0)",
        "[    0.000000] Linux version 7.4.0-rc4-yuchen",
        "[    4.055797] systemd[1]: systemd 257.13 running in system mode",
        # 用户空间/服务层的内存超限措辞（不是内核 OOM killer）
        "[    6.000000] yuchen-svc[800]: Memory cgroup limit reached, will retry",
        "[    9.100000] systemd[1]: Reached target multi-user.target - Multi-User System.",
        "yuchenOS login: ",
    ])


def _write(text: str, suffix: str = ".log") -> str:
    fd, path = tempfile.mkstemp(suffix=suffix, prefix="bootdiag_")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def _diag(text: str) -> bootdiag.BootReport:
    path = _write(text)
    try:
        return bootdiag.diagnose(path)
    finally:
        os.unlink(path)


# ---------------------------------------------------------------------------
# 用例
# ---------------------------------------------------------------------------
def test_healthy():
    rep = _diag(_log_healthy())
    assert rep.health == "HEALTHY", f"健康日志应判 HEALTHY，实际 {rep.health}"
    assert rep.reached_userspace
    assert not rep.diagnoses, f"健康日志不应有失败特征：{rep.diagnoses}"
    names = [h.stage.name for h in rep.hits]
    assert "KERNEL" in names and "SYSTEMD" in names, f"阶段识别不全：{names}"
    assert "TARGET-USER" in names, f"未识别到 multi-user.target：{names}"
    # 时间戳必须被解析到（否则无法算阶段耗时）
    kernel = next(h for h in rep.hits if h.stage.name == "KERNEL")
    assert kernel.timestamp == 0.0, f"KERNEL 阶段时间戳应为 0.0，实际 {kernel.timestamp}"
    print("[1] ✓ 健康启动：阶段识别完整 + 无失败特征 + 时间戳正确")


def test_media_overrun_and_degraded():
    rep = _diag(_log_media_overrun())
    cats = [d.category for d in rep.diagnoses]
    assert "MEDIA_OVERRUN" in cats, f"未识别出介质越界：{cats}"
    assert "IO_ERROR" in cats, f"未识别出 I/O 错误：{cats}"
    assert "GEN_FAILURE" in cats, f"未识别出生成器失败：{cats}"
    # 核心断言：引导走完了（到达 multi-user）但系统不健康 → DEGRADED
    assert rep.reached_userspace, "应识别出已到达 multi-user.target"
    assert rep.health == "DEGRADED", \
        f"引导完成但有硬失败 → 应为 DEGRADED，实际 {rep.health}"
    # 量化：sector/limit 在**下一行**，必须跨行找到
    d = next(x for x in rep.diagnoses if x.category == "MEDIA_OVERRUN")
    assert "3559948" in d.detail and "3379200" in d.detail, \
        f"容量越界量化错误：{d.detail}"
    assert "88.3" in d.detail, f"未算出超出字节数：{d.detail}"
    print("[2] ✓ 介质越界：识别 + 跨行量化 + DEGRADED 判定")


def test_ansi_normalization():
    """回归：systemd 彩色输出用 ANSI 序列插断字符串，裸 grep 匹配不到。"""
    rep = _diag(_log_media_overrun())
    names = [h.stage.name for h in rep.hits]
    assert "TARGET-USER" in names, \
        f"ANSI 序列插断后仍应识别到 multi-user.target，实际阶段：{names}"
    assert rep.reached_userspace, "ANSI 归一化后应判定已到达用户空间"

    # 反证：不做 ANSI 归一化就匹配不到
    raw = _log_media_overrun()
    assert "Reached target multi-user.target" not in raw, \
        "夹具前提失效：本应无法被裸 grep 匹配到"
    import re
    assert not re.search(r"Reached target (multi-user|graphical)\.target", raw), \
        "夹具前提失效：裸正则不应匹配到"
    print("[3] ✓ ANSI 归一化：裸 grep 漏掉的 multi-user.target 能被识别")


def test_starvation():
    """锁死三型分型（萃取自「Linux日志」专辑）：soft lockup / hung task 各自归类。"""
    rep = _diag(_log_starvation())
    cats = [d.category for d in rep.diagnoses]
    assert "SOFT_LOCKUP" in cats, f"未识别出 soft lockup：{cats}"
    assert "HUNG_TASK" in cats, f"未识别出 hung task：{cats}"
    d = next(x for x in rep.diagnoses if x.category == "SOFT_LOCKUP")
    assert d.nature == "starvation", f"性质应为 starvation，实际 {d.nature}"
    h = next(x for x in rep.diagnoses if x.category == "HUNG_TASK")
    assert h.nature == "waiting", f"hung task 性质应为 waiting，实际 {h.nature}"
    print("[4] ✓ 锁死三型：soft lockup=starvation / hung task=waiting 分开归类")


def test_lockup_quantify():
    """锁死量化：CPU/时长/线程/PID 解析 + 六类成因自动推断。"""
    # kswapd 线程 → 应推断 ④ 内存回收抖动
    rep = _diag("\n".join([
        "[   30.000000] NMI watchdog: BUG: soft lockup - CPU#0 stuck for 22s! [kswapd/0:123]",
        "[   30.001000] INFO: task kswapd/0:123 blocked for more than 30 seconds.",
    ]))
    d = next(x for x in rep.diagnoses if x.category == "SOFT_LOCKUP")
    assert "CPU#0" in d.detail, f"应解析 CPU#0：{d.detail}"
    assert "22s" in d.detail, f"应解析 22s：{d.detail}"
    assert "kswapd" in d.detail, f"应解析线程名：{d.detail}"
    assert "④" in d.detail, f"kswapd 应推断 ④ 内存回收：{d.detail}"
    h = next(x for x in rep.diagnoses if x.category == "HUNG_TASK")
    assert "kswapd" in h.detail, f"hung task 应解析进程名：{h.detail}"
    print("[4b] ✓ 锁死量化：CPU/时长/线程解析 + kswapd→④ 成因推断")


def test_lockup_triage():
    """六类成因自动推断：不同线程名+Call Trace命中不同成因。"""
    cases = [
        ("kswapd", "④"),
        ("kcompactd", "④"),
        ("migration/0:68", "①"),
        ("msgr-worker-1", "⑤"),
        ("kworker/u8:4", "①"),
    ]
    for thread, expected in cases:
        rep = _diag(f"[   30.000000] NMI watchdog: BUG: soft lockup - CPU#0 stuck for 22s! [{thread}:123]")
        d = next(x for x in rep.diagnoses if x.category == "SOFT_LOCKUP")
        assert expected in d.detail, f"线程 {thread} 应推断 {expected}，实际：{d.detail}"
    print("[4c] ✓ 六类成因自动推断：kswapd→④ / migration→① / msgr→⑤ / kworker→①")


def test_lockup_calltrace_triage():
    """Call Trace 栈帧模式优先于线程名（融入开源系统修复经验）。

    native_queued_spin_lock_slowpath → ② spinlock contention
    stop_machine → ④ cgroup 内存超限
    __schedule → ① 调度器异常
    """
    # ② spinlock contention：线程名是 kworker，但 Call Trace 命中自旋锁
    rep = _diag("\n".join([
        "[   30.000000] NMI watchdog: BUG: soft lockup - CPU#3 stuck for 23s! [kworker/3:1:412]",
        "[   30.001000] Modules linked in: nf_conntrack",
        "[   30.002000] CPU: 3 PID: 412 Comm: kworker/3:1 Tainted: G O",
        "[   30.003000] Call Trace:",
        "[   30.004000]  native_queued_spin_lock_slowpath+0x1a0/0x1e0",
        "[   30.005000]  _raw_spin_lock+0x1c/0x30",
    ]))
    d = next(x for x in rep.diagnoses if x.category == "SOFT_LOCKUP")
    assert "②" in d.detail, f"Call Trace 命中 spinlock 应推断 ②，实际：{d.detail}"
    assert "Tainted" in d.detail, f"应检测 Tainted 标志，实际：{d.detail}"
    assert "native_queued_spin_lock_slowpath" in d.detail, \
        f"应提取 Call Trace 首帧，实际：{d.detail}"
    print("[4d] ✓ Call Trace 栈帧模式：spinlock→② + Tainted 检测")


def test_panic():
    rep = _diag(_log_panic())
    cats = [d.category for d in rep.diagnoses]
    assert "PANIC" in cats, f"未识别出 kernel panic：{cats}"
    assert rep.health == "BROKEN"
    print("[5] ✓ Kernel panic：识别为硬失败")


def test_stage_stall():
    rep = _diag(_log_stage_stall())
    stalls = rep.stage_stalls
    assert stalls, "应检测出卡住的阶段"
    names = [s[0] for s in stalls]
    assert "30-luks" in names, f"应识别出 30-luks 卡住：{names}"
    assert "00-mount-proc-sys-dev" not in names, \
        f"已 ok 的阶段不应被判为卡住：{names}"
    print("[6] ✓ 阶段卡住：只报未完成的阶段")


def test_switch_root_not_false_stall():
    """回归：switch_root 成功后 init 进程 exec 掉了，不会再打印 ok。

    历史上把 60-switch-root 判成「卡住」是假阳性。
    """
    rep = _diag(_log_media_overrun())
    names = [s[0] for s in rep.stage_stalls]
    assert "60-switch-root" not in names, \
        f"switch_root 成功后不应判为卡住：{names}"
    print("[7] ✓ switch_root 不再被误判为卡住（假阳性回归）")


def test_no_progress():
    rep = _diag("SeaBIOS (version 1.17.0)\nsome garbage without kernel markers\n")
    assert rep.health == "UNKNOWN", f"无任何特征时应为 UNKNOWN，实际 {rep.health}"
    cats = [d.category for d in rep.diagnoses]
    assert "NO_PROGRESS" in cats, f"应给出无进展结论：{cats}"
    d = next(x for x in rep.diagnoses if x.category == "NO_PROGRESS")
    assert "ftrace" in d.advice, "无进展时应提示用 ftrace 配对分析"
    print("[8] ✓ 无进展：给出 UNKNOWN + ftrace 排查指引")


def test_empty_and_unreadable():
    rep = _diag("")
    assert rep.total_lines == 0
    assert rep.health == "UNKNOWN"

    rep2 = bootdiag.diagnose("/nonexistent/path/to/serial.log")
    cats = [d.category for d in rep2.diagnoses]
    assert "LOG_UNREADABLE" in cats, f"日志不可读应报错：{cats}"
    print("[9] ✓ 空日志 / 不可读日志：均安全降级，不抛异常")


def test_cli_shell_contract():
    """CLI --shell 输出必须是 shell 可 eval 的键值对。"""
    path = _write(_log_media_overrun())
    try:
        out = subprocess.run(
            [sys.executable, "-m", "core.bootdiag", path, "--shell"],
            capture_output=True, text=True,
            cwd=os.path.join(os.path.dirname(__file__), ".."),
        )
        assert out.returncode == 2, f"有硬失败应返回 2，实际 {out.returncode}"
        env = {}
        for line in out.stdout.strip().splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                env[k] = v.strip("'")
        assert env.get("HEALTH") == "DEGRADED", f"HEALTH 契约不符：{env}"
        assert "MEDIA_OVERRUN" in env.get("HARD", ""), f"HARD 契约不符：{env}"
        assert env.get("REACHED_USERSPACE") == "1", f"契约不符：{env}"
    finally:
        os.unlink(path)
    print("[10] ✓ CLI --shell 输出契约正确（HEALTH / HARD / REACHED_USERSPACE）")


def test_real_log_regression():
    """用仓库里真实的实测日志做端到端回归（文件不存在则跳过）。"""
    here = os.path.join(os.path.dirname(__file__), "..")
    path = os.path.join(here, "docs", "reports", "qemu-boot.serial.log")
    if not os.path.exists(path):
        print("[11] - 跳过：仓库内无实测日志")
        return
    rep = bootdiag.diagnose(path)
    assert rep.health == "DEGRADED", \
        f"实测日志应为 DEGRADED，实际 {rep.health}"
    assert rep.reached_userspace, "实测日志应已到达用户空间目标"
    cats = [d.category for d in rep.diagnoses]
    assert "MEDIA_OVERRUN" in cats, f"实测日志应命中介质越界：{cats}"
    d = next(x for x in rep.diagnoses if x.category == "MEDIA_OVERRUN")
    assert "MiB" in d.detail, f"实测日志应算出超出量：{d.detail}"
    print(f"[11] ✓ 实测日志端到端回归通过（{d.detail}）")


def test_warn_soft_degrades_healthy():
    """核心断言：WARN 不中断启动，但必须把 HEALTHY 降级为 DEGRADED。"""
    rep = _diag(_log_warn_soft())
    cats = [d.category for d in rep.diagnoses]
    assert "WARN_ON" in cats, f"未识别出 WARN 告警：{cats}"

    d = next(x for x in rep.diagnoses if x.category == "WARN_ON")
    assert d.nature == "soft", f"WARN 性质应为 soft，实际 {d.nature}"

    # 引导链路照常走完了
    assert rep.reached_userspace, "应识别出已到达 multi-user.target"
    # 但内核报告了缺陷 → 不能判 HEALTHY
    assert rep.health == "DEGRADED", \
        f"WARN 软告警应降级为 DEGRADED，实际 {rep.health}"

    # 硬失败集合不应包含软告警
    assert not rep.hard_failures, \
        f"软告警不应混入硬失败：{[x.category for x in rep.hard_failures]}"
    assert rep.soft_failures, "应能单独取到软告警集合"
    print("[12] ✓ WARN 软告警：识别 + 降级 DEGRADED（不误判为 HEALTHY）")


def test_warn_coordinate_and_call_trace():
    """第 24 章：WARN 坐标（文件:行号 + 符号 + 偏移）+ Call Trace 栈。"""
    rep = _diag(_log_warn_soft())

    coords = rep.warn_coordinates
    assert coords, "应解出 WARN 告警坐标"
    c = coords[0]
    assert c["file"] == "kernel/sched/core.c", f"文件解析错误：{c}"
    assert c["line"] == 1234, f"行号解析错误：{c}"
    assert c["sym"] == "warn_smp_preempt", f"符号解析错误：{c}"
    assert c["off"] == "0x73", f"偏移解析错误：{c}"
    assert c.get("cpu") == 0 and c.get("pid") == 1234, f"CPU/PID 解析错误：{c}"

    # 调用栈应被提取到（注意内核会插若干行，栈不在告警行的下一行）
    d = next(x for x in rep.diagnoses if x.category == "WARN_ON")
    assert "调用栈" in d.detail, f"详情应含调用栈：{d.detail}"
    # 关键：内核按「内层在前」打印栈，业务帧在栈底。
    # 必须跳过内核样板帧（dump_stack_lvl/__warn/__pfx_*）与通用入口帧
    # （do_one_initcall），直接指出调用入口帧 —— 那才是问题所在。
    assert "调用入口帧" in d.detail, f"详情应指出调用入口帧：{d.detail}"
    assert "yuchen_probe_device" in d.detail, \
        f"应指向业务函数而非样板帧：{d.detail}"
    assert "调用入口帧 dump_stack_lvl" not in d.detail, \
        f"样板帧不应被当成入口帧：{d.detail}"
    assert "调用入口帧 do_one_initcall" not in d.detail, \
        f"通用内核入口不应被当成入口帧：{d.detail}"

    # 栈帧应作为补充证据行指回原文
    frame_lines = [n for n, _ in d.evidence]
    assert any(n > 8 for n in frame_lines), \
        f"应收集到告警行之后的栈帧行：{d.evidence}"
    print("[13] ✓ WARN 坐标 + Call Trace：文件/行号/符号/偏移全部解出")


def test_oops_is_soft_not_hard():
    """Oops 是进程级异常 → 软告警，不是硬失败。"""
    rep = _diag(_log_oops_soft())
    cats = [d.category for d in rep.diagnoses]
    assert "KERNEL_OOPS" in cats, f"未识别出 Oops：{cats}"
    assert "PANIC" not in cats, f"Oops 不应被当成整机 panic：{cats}"
    d = next(x for x in rep.diagnoses if x.category == "KERNEL_OOPS")
    assert d.nature == "soft", f"Oops 性质应为 soft，实际 {d.nature}"
    assert rep.health == "DEGRADED", f"实际 {rep.health}"
    print("[14] ✓ Oops 归为软告警（与 Kernel panic 区分）")


def test_panic_still_hard():
    """回归：Kernel panic 仍是硬失败，不能被新规则吞掉。"""
    rep = _diag(_log_panic())
    cats = [d.category for d in rep.diagnoses]
    assert "PANIC" in cats, f"panic 仍应识别：{cats}"
    assert rep.hard_failures, "panic 应计入硬失败"
    assert rep.health == "BROKEN", f"实际 {rep.health}"
    print("[15] ✓ Kernel panic 仍为硬失败（软告警规则未误伤）")


def test_warn_before_userspace_unhealthy():
    """WARN 但没到用户空间 → UNHEALTHY（不是 BROKEN，因为没有硬失败）。"""
    rep = _diag(_log_warn_before_userspace())
    assert not rep.reached_userspace
    assert rep.health == "UNHEALTHY", f"实际 {rep.health}"
    print("[16] ✓ WARN（未到用户空间）→ UNHEALTHY")


def test_cli_shell_soft_contract():
    """CLI --shell 必须暴露软告警与告警坐标。"""
    path = _write(_log_warn_soft())
    try:
        out = subprocess.run(
            [sys.executable, "-m", "core.bootdiag", path, "--shell"],
            capture_output=True, text=True,
            cwd=os.path.join(os.path.dirname(__file__), ".."),
        )
        # 软告警 = 非致命 → 退出码 1
        assert out.returncode == 1, f"软告警应返回 1，实际 {out.returncode}"
        env = {}
        for line in out.stdout.strip().splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                env[k] = v.strip("'")
        assert env.get("HEALTH") == "DEGRADED", f"HEALTH 契约不符：{env}"
        assert "WARN_ON" in env.get("SOFT", ""), f"SOFT 契约不符：{env}"
        assert env.get("HARD") == "-", f"软告警不应进 HARD：{env}"
        assert env.get("WARN_COORD") == "kernel/sched/core.c:1234", \
            f"WARN_COORD 契约不符：{env}"
    finally:
        os.unlink(path)
    print("[17] ✓ CLI --shell 暴露 SOFT / WARN_COORD 契约")


def test_oom_and_fork_soft_degrades_healthy():
    """OOM killer + fork 失败：走到了 multi-user.target，但已降级。"""
    rep = _diag(_log_oom_soft())
    cats = [d.category for d in rep.diagnoses]
    assert "OOM_KILL" in cats, f"应识别 OOM_KILL：{cats}"
    assert "FORK_FAIL" in cats, f"应识别 FORK_FAIL：{cats}"
    d = next(x for x in rep.diagnoses if x.category == "OOM_KILL")
    assert d.nature == "soft", f"OOM 性质应为 soft，实际 {d.nature}"
    # 走到了用户空间但有软失败 → DEGRADED，不是 HEALTHY
    assert rep.reached_userspace, "应已到达用户空间"
    assert rep.health == "DEGRADED", f"实际 {rep.health}"
    print("[19] ✓ OOM_KILL + FORK_FAIL → DEGRADED（看着绿了其实烂着）")


def test_no_false_positive_on_oom_wording():
    """回归：服务层 memory cgroup limit 措辞不该误判成内核 OOM。"""
    rep = _diag(_log_no_false_oom())
    cats = [d.category for d in rep.diagnoses]
    assert "OOM_KILL" not in cats, \
        f"服务层 memory limit 措辞不应触发内核 OOM 规则：{cats}"
    assert rep.health == "HEALTHY", f"实际 {rep.health}"
    print("[20] ✓ 不误判：memory cgroup limit（服务层）不触发内核 OOM 规则")


def test_no_false_positive_on_healthy_log():
    """回归：正常日志里 systemd 的措辞不能被误判成 WARN。

    'WARNING' 这个词在 systemd/用户空间日志里很常见，
    但内核 WARN 的格式是 `at 文件:行号` —— 规则必须要求这个坐标。
    """
    log = "\n".join([
        "SeaBIOS (version 1.17.0)",
        "[    0.000000] Linux version 7.4.0-rc4-yuchen",
        "[    4.055797] systemd[1]: systemd 257.13 running in system mode",
        "systemd[1]: WARNING: The unit file, source configuration file or drop-in of foo.service changed on disk.",
        "yuchen-installer[1200]: WARNING: disk /dev/sdb looks busy, please check manually",
        "[    9.100000] systemd[1]: Reached target multi-user.target - Multi-User System.",
    ])
    rep = _diag(log)
    cats = [d.category for d in rep.diagnoses]
    assert "WARN_ON" not in cats, \
        f"用户空间的 WARNING 措辞不应被当成内核 WARN：{cats}"
    assert rep.health == "HEALTHY", f"实际 {rep.health}"
    print("[18] ✓ 不误判：用户空间 WARNING 措辞不触发内核告警规则")


if __name__ == "__main__":
    test_healthy()
    test_media_overrun_and_degraded()
    test_ansi_normalization()
    test_starvation()
    test_lockup_quantify()
    test_lockup_triage()
    test_lockup_calltrace_triage()
    test_panic()
    test_stage_stall()
    test_switch_root_not_false_stall()
    test_no_progress()
    test_empty_and_unreadable()
    test_cli_shell_contract()
    test_real_log_regression()
    test_warn_soft_degrades_healthy()
    test_warn_coordinate_and_call_trace()
    test_oops_is_soft_not_hard()
    test_panic_still_hard()
    test_warn_before_userspace_unhealthy()
    test_cli_shell_soft_contract()
    test_oom_and_fork_soft_degrades_healthy()
    test_no_false_positive_on_oom_wording()
    test_no_false_positive_on_healthy_log()
    print("\n=== 启动阶段诊断器全部自测通过 ✓ ===")
