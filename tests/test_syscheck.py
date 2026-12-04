#!/usr/bin/env python3
"""
tests/test_syscheck.py — 系统要求预检自测
=================================================================
用合成数据驱动，不依赖真实硬件，保证 CI 与任何环境结果一致。

运行： python3 tests/test_syscheck.py
"""

from __future__ import annotations

import os
import sys
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core import syscheck


def test_check_memory_pass():
    """内存充足 → pass。"""
    with patch("builtins.open", create=True) as mock_open:
        f = mock_open.return_value.__enter__.return_value
        f.__iter__.return_value = ["MemTotal: 4194304 kB\n"]
        r = syscheck._check_memory(2.0)
    assert r.level == "pass", f"4GB 内存应 pass，实际 {r.level}"
    assert "4.0" in r.value, f"值应含 4.0，实际 {r.value}"
    print("[1] ✓ 内存充足 → pass")


def test_check_memory_warn():
    """内存不足 → warn。"""
    with patch("builtins.open", create=True) as mock_open:
        f = mock_open.return_value.__enter__.return_value
        f.__iter__.return_value = ["MemTotal: 1048576 kB\n"]
        r = syscheck._check_memory(2.0)
    assert r.level == "warn", f"1GB 内存应 warn，实际 {r.level}"
    assert "1.0" in r.value
    print("[2] ✓ 内存不足 → warn")


def test_check_arch_pass():
    """x86_64 架构 → pass。"""
    with patch("platform.machine", return_value="x86_64"):
        r = syscheck._check_arch()
    assert r.level == "pass"
    assert r.value == "x86_64"
    print("[3] ✓ x86_64 架构 → pass")


def test_check_arch_warn():
    """未知架构 → warn。"""
    with patch("platform.machine", return_value="mips"):
        r = syscheck._check_arch()
    assert r.level == "warn"
    assert "mips" in r.value
    print("[4] ✓ 未知架构 → warn")


def test_check_disk_space_pass():
    """磁盘空间充足 → pass。"""
    with patch("os.statvfs") as mock_st:
        mock_st.return_value.f_bavail = 20 * 1024 * 1024 * 1024 // 4096
        mock_st.return_value.f_frsize = 4096
        r = syscheck._check_disk_space(8.0)
    assert r.level == "pass"
    print("[5] ✓ 磁盘空间充足 → pass")


def test_check_disk_space_warn():
    """磁盘空间不足 → warn。"""
    with patch("os.statvfs") as mock_st:
        mock_st.return_value.f_bavail = 2 * 1024 * 1024 * 1024 // 4096
        mock_st.return_value.f_frsize = 4096
        r = syscheck._check_disk_space(8.0)
    assert r.level == "warn"
    print("[6] ✓ 磁盘空间不足 → warn")


def test_check_efi_pass():
    """EFI 存在 → pass。"""
    with patch("os.path.isdir", return_value=True):
        r = syscheck._check_efi()
    assert r.level == "pass"
    print("[7] ✓ EFI 存在 → pass")


def test_check_efi_info():
    """无 EFI → info。"""
    with patch("os.path.isdir", return_value=False):
        r = syscheck._check_efi()
    assert r.level == "info"
    print("[8] ✓ 无 EFI → info")


def test_check_vm_detected():
    """检测到虚拟机 → info。"""
    with patch("builtins.open", create=True) as mock_open:
        f = mock_open.return_value.__enter__.return_value
        f.read.return_value = "VMware Virtual Platform"
        r = syscheck._check_vm()
    assert r.level == "info"
    assert "VMware" in r.value
    print("[9] ✓ 检测到虚拟机 → info")


def test_check_vm_physical():
    """物理机 → pass。"""
    with patch("builtins.open", create=True) as mock_open:
        f = mock_open.return_value.__enter__.return_value
        f.read.return_value = "ThinkPad X1 Carbon"
        r = syscheck._check_vm()
    assert r.level == "pass"
    print("[10] ✓ 物理机 → pass")


def test_check_nvidia_detected():
    """检测到 NVIDIA GPU → warn。"""
    with patch("os.listdir", return_value=["0000:01:00.0"]):
        with patch("core.syscheck._read_file", return_value="0x10de"):
            r = syscheck._check_nvidia()
    assert r.level == "warn"
    assert "NVIDIA" in r.value
    print("[11] ✓ 检测到 NVIDIA GPU → warn")


def test_check_nvidia_absent():
    """无 NVIDIA → pass。"""
    with patch("os.listdir", return_value=["0000:01:00.0"]):
        with patch("core.syscheck._read_file", return_value="0x8086"):
            r = syscheck._check_nvidia()
    assert r.level == "pass"
    print("[12] ✓ 无 NVIDIA → pass")


def test_check_all():
    """全部检查汇总。"""
    report = syscheck.check_all(check_vm=True, check_gpu=True)
    assert report.pass_count > 0, "至少应有 pass 项"
    s = report.summary()
    assert s["total"] == 7, f"应有 7 项检查，实际 {s['total']}"
    print(f"[13] ✓ 全部检查：{s}")


def test_format_report():
    """报告格式化。"""
    report = syscheck.check_all()
    text = syscheck.format_report(report)
    assert "系统要求预检报告" in text
    assert "=" in text
    print("[14] ✓ 报告格式化")


if __name__ == "__main__":
    test_check_memory_pass()
    test_check_memory_warn()
    test_check_arch_pass()
    test_check_arch_warn()
    test_check_disk_space_pass()
    test_check_disk_space_warn()
    test_check_efi_pass()
    test_check_efi_info()
    test_check_vm_detected()
    test_check_vm_physical()
    test_check_nvidia_detected()
    test_check_nvidia_absent()
    test_check_all()
    test_format_report()
    print("\n=== 系统要求预检全部自测通过 ✓ ===")
