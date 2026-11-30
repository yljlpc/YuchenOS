#!/usr/bin/env python3
"""
tests/test_lsmcheck.py — LSM 安全配置静态检查器自测
================================================================
用**合成 cmdline 文本 + 合成 active 列表**驱动，不依赖真实
/proc/cmdline 或 /sys/kernel/security/lsm，保证 CI 与任何环境结果一致。

覆盖的六类判定（全部来自 v6.12 static-calls LSM 重构事实）：
  1. 干净 cmdline → OK，无告警
  2. lsm= 白名单混入 NON_MUTABLE（capability/ima/evm）→ warning no-op
  3. lsm= 白名单拼错模块名 → warning 静默丢弃
  4. EXCLUSIVE 互斥：同时给 selinux + apparmor → high 静默禁用
  5. active 交叉核对：白名单要求的 EXCLUSIVE 没出现在 active → high
  6. permissive=1 陷阱 → high（保护实际失效）
  + --shell 契约

运行： python3 tests/test_lsmcheck.py
"""

from __future__ import annotations

import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core import lsmcheck as L


def _kinds(rep):
    return {f["kind"] for f in rep.findings}


def test_clean_ok():
    rep = L.check("root=/dev/sda2 ro quiet")
    assert rep.ok, f"干净 cmdline 应无告警：{rep.findings}"
    assert not rep.requested
    assert not rep.findings
    print("[1] ✓ 干净 cmdline → OK 无告警")


def test_non_mutable_noop():
    rep = L.check("lsm=capability,selinux")
    assert rep.ok is False, "混入 capability 应产生告警"
    assert "non_mutable" in _kinds(rep), f"应标记 non_mutable：{rep.findings}"
    print("[2] ✓ lsm= 白名单混入 capability → warning no-op")


def test_unknown_name():
    rep = L.check("lsm=selinux,selinuX")
    assert rep.ok is False
    assert "unknown_name" in _kinds(rep), f"拼错模块名应告警：{rep.findings}"
    print("[3] ✓ lsm= 拼错模块名（selinuX）→ warning 静默丢弃")


def test_exclusive_conflict():
    rep = L.check("lsm=selinux,apparmor,smack")
    assert rep.ok is False
    assert "exclusive_conflict" in _kinds(rep), \
        f"多个 EXCLUSIVE 应告警：{rep.findings}"
    # 至少一条 high
    assert any(f["severity"] == "high" for f in rep.findings)
    print("[4] ✓ 同时给 selinux+apparmor+smack → high 静默禁用")


def test_silently_disabled_crosscheck():
    # 白名单要求 selinux，但 active 实际只有 apparmor → selinux 被互斥静默禁用
    rep = L.check("lsm=selinux,apparmor", active="capability,apparmor")
    assert rep.ok is False
    assert "silently_disabled" in _kinds(rep), \
        f"active 交叉核对应发现 selinux 被禁用：{rep.findings}"
    assert any(f["severity"] == "high" for f in rep.findings)
    print("[5] ✓ 白名单要求 selinux 但 active 只有 apparmor → high 静默禁用")


def test_permissive_trap():
    rep = L.check("lsm=selinux selinux=enforcing permissive=1")
    # 注意 permissive=1 这里单独出现 → 应报 permissive_trap
    assert rep.ok is False
    assert "permissive_trap" in _kinds(rep), \
        f"permissive=1 应报陷阱：{rep.findings}"
    assert any(f["severity"] == "high" for f in rep.findings)
    print("[6] ✓ permissive=1 → high 陷阱（保护实际失效）")


def test_override_warning():
    rep = L.check("lsm=selinux security=apparmor")
    assert "override" in _kinds(rep), \
        f"lsm= 与 security= 同时给定应告警：{rep.findings}"
    print("[7] ✓ lsm= 与 security= 同时给定 → warning 覆盖")


def test_cli_shell_contract():
    out = subprocess.run(
        [sys.executable, "-m", "core.lsmcheck", "lsm=selinux,apparmor", "--shell"],
        capture_output=True, text=True,
        cwd=os.path.join(os.path.dirname(__file__), ".."))
    # 有 high 告警 → 退出码 1
    assert out.returncode == 1, f"有 high 告警应返回 1，实际 {out.returncode}"
    env = {}
    for line in out.stdout.strip().splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            env[k] = v
    assert env.get("OK") == "0", f"OK 契约不符：{env}"
    assert "exclusive_conflict" in env.get("FINDINGS", ""), \
        f"FINDINGS 契约不符：{env}"
    assert env.get("REQUESTED", "").startswith("selinux,apparmor")
    print("[8] ✓ CLI --shell 暴露 OK / REQUESTED / FINDINGS 契约")


def test_no_false_positive():
    """回归：单一合法 lsm= 白名单不该产生任何 high。"""
    rep = L.check("lsm=landlock,selinux")
    assert rep.ok, f"单一合法白名单不应有告警：{rep.findings}"
    print("[9] ✓ 不误报：单一合法 lsm= 白名单 → OK")


if __name__ == "__main__":
    test_clean_ok()
    test_non_mutable_noop()
    test_unknown_name()
    test_exclusive_conflict()
    test_silently_disabled_crosscheck()
    test_permissive_trap()
    test_override_warning()
    test_cli_shell_contract()
    test_no_false_positive()
    print("\n=== LSM 安全配置检查器全部自测通过 ✓ ===")
