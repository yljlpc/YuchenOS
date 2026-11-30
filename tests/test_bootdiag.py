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
    rep = _diag(_log_starvation())
    cats = [d.category for d in rep.diagnoses]
    assert "STARVATION" in cats, f"未识别出调度停滞：{cats}"
    d = next(x for x in rep.diagnoses if x.category == "STARVATION")
    assert d.nature == "starvation", f"性质应为 starvation，实际 {d.nature}"
    assert rep.health == "BROKEN", f"未到用户空间且有硬失败 → BROKEN，实际 {rep.health}"
    print("[4] ✓ 调度停滞：分类为「抢不到 CPU」（区别于等条件）")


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


if __name__ == "__main__":
    test_healthy()
    test_media_overrun_and_degraded()
    test_ansi_normalization()
    test_starvation()
    test_panic()
    test_stage_stall()
    test_switch_root_not_false_stall()
    test_no_progress()
    test_empty_and_unreadable()
    test_cli_shell_contract()
    test_real_log_regression()
    print("\n=== 启动阶段诊断器全部自测通过 ✓ ===")
