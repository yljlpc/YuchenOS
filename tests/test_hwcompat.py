#!/usr/bin/env python3
"""
tests/test_hwcompat.py — 硬件兼容性列表自测

运行： python3 tests/test_hwcompat.py
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core import hwcompat


def test_query_nvidia_gpu():
    """查询 NVIDIA GPU → verified。"""
    r = hwcompat.query("10de", "1f06")
    assert r.verified >= 1, "NVIDIA GTX 1660 应命中兼容列表"
    assert any("GTX 1660" in d.name for d in r.details)
    print("[1] ✓ NVIDIA GPU → verified")


def test_query_intel_gpu():
    """查询 Intel GPU → verified。"""
    r = hwcompat.query("8086", "9a49")
    assert r.verified >= 1
    assert any("Intel" in d.name for d in r.details)
    print("[2] ✓ Intel GPU → verified")


def test_query_logitech_mouse():
    """查询 Logitech 鼠标 → verified。"""
    r = hwcompat.query("046d", "c077")
    assert r.verified >= 1
    assert any("Logitech" in d.name for d in r.details)
    print("[3] ✓ Logitech 鼠标 → verified")


def test_query_broadcom_wifi():
    """查询 Broadcom WiFi → experimental。"""
    r = hwcompat.query("14e4", "165f")
    assert r.experimental >= 1
    assert any("Broadcom" in d.name for d in r.details)
    print("[4] ✓ Broadcom WiFi → experimental")


def test_query_unknown():
    """查询未知设备 → unknown。"""
    r = hwcompat.query("ffff", "ffff")
    assert r.unknown >= 1
    assert any("未知" in d.name for d in r.details)
    print("[5] ✓ 未知设备 → unknown")


def test_query_wildcard():
    """通配 device_id（空）→ 匹配 vendor 所有设备。"""
    r = hwcompat.query("8086")
    assert r.total >= 2, "Intel vendor 应匹配多个设备"
    print(f"[6] ✓ Intel vendor 通配匹配 {r.total} 个设备")


def test_query_aarch64():
    """aarch64 架构过滤。"""
    r = hwcompat.query("046d", "c077", arch="aarch64")
    assert r.verified >= 1, "USB 设备 arch=both 应在 aarch64 命中"
    print("[7] ✓ aarch64 架构 USB 设备匹配")


def test_summary():
    """汇总统计。"""
    r = hwcompat.query("10de", "1f06")
    s = r.summary()
    assert s["total"] > 0
    assert s["verified"] > 0
    print(f"[8] ✓ 汇总：{s}")


def test_format_report():
    """报告格式化。"""
    r = hwcompat.query("8086", "9a49")
    text = hwcompat.format_report(r)
    assert "硬件兼容性报告" in text
    assert "Intel" in text
    print("[9] ✓ 报告格式化")


if __name__ == "__main__":
    test_query_nvidia_gpu()
    test_query_intel_gpu()
    test_query_logitech_mouse()
    test_query_broadcom_wifi()
    test_query_unknown()
    test_query_wildcard()
    test_query_aarch64()
    test_summary()
    test_format_report()
    print("\n=== 硬件兼容性列表全部自测通过 ✓ ===")
