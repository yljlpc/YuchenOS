#!/usr/bin/env python3
"""
tests/test_shirudo.py — Shirudo 就绪度检查器自测
=================================================================
用**合成 ProbeResult**驱动 assess() 纯判定逻辑，不依赖真实 TPM / 打补丁内核 /
rootfs，保证 CI 与任何环境结果一致。

覆盖七类：
  1. NOT_SHIPPED（工具没进 rootfs）
  2. NO_TPM（工具在、没 TPM）
  3. NO_PATCHED_KERNEL（工具在、TPM 在、eBPF 能力不足）
  4. PARTIAL（前三腿齐、initrd guard 钩子没挂）
  5. READY（全部齐 + 两条不可验证项人工确认）
  6. PARTIAL（可探齐了但两条不可验证项没确认 —— 不假装 READY）
  7. CLI --shell 契约 + 退出码

运行： python3 tests/test_shirudo.py
"""

from __future__ import annotations

import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core import shirudo


def _full_ready() -> shirudo.ProbeResult:
    """四条可探腿全齐的 ProbeResult。"""
    return shirudo.ProbeResult(
        tpm_present=True, tpm_version="2.0",
        tpm_evidence="tpm0/tpm_version=2.0",
        ebpf_lsm=True, ebpf_lsm_evidence="lsm=bpf",
        bpffs_mountable=True,
        tool_shipped=True, tool_paths=["/usr/bin/shirudo"],
        guard_hook=True, guard_evidence="init.d/shirudo",
    )


# ---------------------------------------------------------------------------
# 测试 1：NOT_SHIPPED
# ---------------------------------------------------------------------------
def test_not_shipped():
    p = shirudo.ProbeResult(tool_shipped=False)  # 工具没进 rootfs
    rep = shirudo.assess(p)
    assert rep.verdict == "NOT_SHIPPED", f"工具缺失应判 NOT_SHIPPED，实际 {rep.verdict}"
    assert rep.is_hard_gap, "NOT_SHIPPED 是硬缺口"
    assert "tool" in rep.missing
    print("  ✓ test_not_shipped passed")


# ---------------------------------------------------------------------------
# 测试 2：NO_TPM（工具在、没 TPM）
# ---------------------------------------------------------------------------
def test_no_tpm():
    p = shirudo.ProbeResult(tool_shipped=True, tool_paths=["/usr/bin/shirudo"])
    rep = shirudo.assess(p)
    assert rep.verdict == "NO_TPM", f"无 TPM 应判 NO_TPM，实际 {rep.verdict}"
    assert "tpm" in rep.missing
    print("  ✓ test_no_tpm passed")


# ---------------------------------------------------------------------------
# 测试 3：NO_PATCHED_KERNEL（工具+TPM 在，eBPF 不足）
# ---------------------------------------------------------------------------
def test_no_patched_kernel():
    p = shirudo.ProbeResult(
        tpm_present=True, tpm_version="2.0",
        tool_shipped=True, tool_paths=["/usr/bin/shirudo"],
        ebpf_lsm=False, bpffs_mountable=False,  # eBPF 能力全缺
    )
    rep = shirudo.assess(p)
    assert rep.verdict == "NO_PATCHED_KERNEL", \
        f"eBPF 不足应判 NO_PATCHED_KERNEL，实际 {rep.verdict}"
    assert "patched_kernel" in rep.missing, "应列 patched_kernel 缺失"
    print("  ✓ test_no_patched_kernel passed")


# ---------------------------------------------------------------------------
# 测试 4：PARTIAL（前三腿齐、guard 钩子没挂）
# ---------------------------------------------------------------------------
def test_partial_no_guard():
    p = shirudo.ProbeResult(
        tpm_present=True, tpm_version="2.0",
        ebpf_lsm=True, tool_shipped=True, tool_paths=["/usr/bin/shirudo"],
        guard_hook=False,  # initrd guard 没挂
    )
    rep = shirudo.assess(p)
    assert rep.verdict == "PARTIAL", f"缺 guard 钩子应判 PARTIAL，实际 {rep.verdict}"
    assert "guard_hook" in rep.missing
    print("  ✓ test_partial_no_guard passed")


# ---------------------------------------------------------------------------
# 测试 5：READY（全部齐 + 两条不可验证项确认）
# ---------------------------------------------------------------------------
def test_ready():
    p = _full_ready()
    p.patched_kernel_confirmed = True
    p.sigkey_confirmed = True
    rep = shirudo.assess(p)
    assert rep.verdict == "READY", f"全齐+确认 应判 READY，实际 {rep.verdict}"
    assert not rep.is_hard_gap
    # 确认了 → needs_manual_confirm 应清空
    assert rep.needs_manual_confirm == [], \
        f"已确认项不应再列需确认，实际 {rep.needs_manual_confirm}"
    print("  ✓ test_ready passed")


# ---------------------------------------------------------------------------
# 测试 6：PARTIAL（可探齐了但两条不可验证项没确认 → 不假装 READY）
# ---------------------------------------------------------------------------
def test_partial_awaiting_manual_confirm():
    p = _full_ready()  # 可探全齐，但 patched_kernel_confirmed / sigkey_confirmed 都是 False
    rep = shirudo.assess(p)
    assert rep.verdict == "PARTIAL", \
        f"可探齐但不可验证项未确认 应判 PARTIAL（不假装 READY），实际 {rep.verdict}"
    assert "patched_kernel" in rep.needs_manual_confirm
    assert "sigkey" in rep.needs_manual_confirm
    # 诚实标注：证据里必须点出这两条介质上验证不了
    assert any("无法在介质上直接验证" in e or "需 operator 侧确认" in e
               for e in rep.evidence), \
        "需人工确认项必须在证据里显式标注"
    print("  ✓ test_partial_awaiting_manual_confirm passed")


# ---------------------------------------------------------------------------
# 测试 7：CLI --shell 契约 + 退出码
# ---------------------------------------------------------------------------
def test_cli_shell_contract():
    # 当前运行系统（大概率 NOT_SHIPPED / NO_TPM / NO_PATCHED_KERNEL，退出码 1）
    r = subprocess.run(
        [sys.executable, "-m", "core.shirudo", "--shell"],
        capture_output=True, text=True,
        cwd=os.path.join(os.path.dirname(__file__), ".."),
        timeout=10,
    )
    # 退出码应为 0 或 1（取决于环境），不应是 2（不可读）
    assert r.returncode in (0, 1), f"退出码应 0/1，实际 {r.returncode}，stderr={r.stderr[:200]}"
    out = r.stdout
    for key in ("SHIRUDO_VERDICT", "SHIRUDO_IS_HARD_GAP", "SHIRUDO_MISSING"):
        assert f"{key}=" in out, f"--shell 应含 {key}，实际:\n{out[:200]}"
    # verdict 值必须合法
    import re
    m = re.search(r"^SHIRUDO_VERDICT=(\S+)", out, re.M)
    assert m and m.group(1) in (
        "NOT_SHIPPED", "NO_TPM", "NO_PATCHED_KERNEL", "PARTIAL", "READY"), \
        f"verdict 非法：{m.group(1) if m else '无'}"
    print(f"  ✓ test_cli_shell_contract passed (rc={r.returncode}, verdict={m.group(1)})")


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def main():
    tests = [
        test_not_shipped,
        test_no_tpm,
        test_no_patched_kernel,
        test_partial_no_guard,
        test_ready,
        test_partial_awaiting_manual_confirm,
        test_cli_shell_contract,
    ]
    print(f"Running {len(tests)} shirudo tests...\n")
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
