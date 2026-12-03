#!/usr/bin/env python3
"""
tests/test_diskhealth.py — 磁盘健康检测自测

运行： python3 tests/test_diskhealth.py
"""

from __future__ import annotations

import os
import sys
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core import diskhealth


def test_check_disk_ok():
    """SMART 状态 ok。"""
    with patch("core.diskhealth._read_file", side_effect=lambda p: {
        "/sys/block/sda/device/model": "Samsung SSD 980",
        "/sys/block/sda/size": "976773168",  # ~512GB in sectors
        "/sys/block/sda/device/health": "ok",
    }.get(p, "")):
        h = diskhealth.check_disk("sda")
    assert h.health == "ok"
    assert h.smart_available is True
    assert "Samsung" in h.model
    assert h.size_bytes > 0
    print("[1] ✓ SMART ok → health=ok")


def test_check_disk_warning():
    """SMART 状态 warning。"""
    with patch("core.diskhealth._read_file", side_effect=lambda p: {
        "/sys/block/sdb/device/model": "WD Blue",
        "/sys/block/sdb/size": "976773168",
        "/sys/block/sdb/device/health": "pre-fail",
    }.get(p, "")):
        h = diskhealth.check_disk("sdb")
    assert h.health == "warning"
    print("[2] ✓ SMART pre-fail → health=warning")


def test_check_disk_fail():
    """SMART 状态 fail。"""
    with patch("core.diskhealth._read_file", side_effect=lambda p: {
        "/sys/block/sdc/device/model": "Seagate",
        "/sys/block/sdc/size": "976773168",
        "/sys/block/sdc/device/health": "failed",
    }.get(p, "")):
        h = diskhealth.check_disk("sdc")
    assert h.health == "fail"
    print("[3] ✓ SMART failed → health=fail")


def test_check_disk_no_smart():
    """无 SMART 数据 → unknown。"""
    with patch("core.diskhealth._read_file", side_effect=lambda p: {
        "/sys/block/sdd/device/model": "Unknown Disk",
        "/sys/block/sdd/size": "976773168",
    }.get(p, "")):
        h = diskhealth.check_disk("sdd")
    assert h.health == "unknown"
    assert h.smart_available is False
    print("[4] ✓ 无 SMART → health=unknown")


def test_check_all():
    """全部磁盘检测。"""
    with patch("os.listdir", return_value=["sda", "sdb", "loop0", "ram0"]):
        with patch("core.diskhealth._read_file", side_effect=lambda p: {
            "/sys/block/sda/device/model": "Samsung",
            "/sys/block/sda/size": "976773168",
            "/sys/block/sda/device/health": "ok",
            "/sys/block/sdb/device/model": "WD",
            "/sys/block/sdb/size": "976773168",
            "/sys/block/sdb/device/health": "pre-fail",
        }.get(p, "")):
            report = diskhealth.check_all()
    assert len(report.results) == 2  # loop0/ram0 filtered
    assert report.ok_count == 1
    assert report.warning_count == 1
    assert report.has_warning is True
    print(f"[5] ✓ 全部检测：{report.summary()}")


def test_summary():
    """汇总统计。"""
    report = diskhealth.DiskHealthReport()
    report.results.append(diskhealth.DiskHealth(device="sda", health="ok"))
    report.results.append(diskhealth.DiskHealth(device="sdb", health="warning"))
    s = report.summary()
    assert s["total"] == 2
    assert s["ok"] == 1
    assert s["warning"] == 1
    assert s["has_warning"] is True
    print(f"[6] ✓ 汇总：{s}")


def test_format_report():
    """报告格式化。"""
    report = diskhealth.DiskHealthReport()
    report.results.append(diskhealth.DiskHealth(
        device="sda", model="Samsung 980", size_bytes=512 * 1024**3,
        health="ok", smart_available=True, detail="SMART 状态：ok",
    ))
    text = diskhealth.format_report(report)
    assert "磁盘健康检测报告" in text
    assert "Samsung" in text
    print("[7] ✓ 报告格式化")


if __name__ == "__main__":
    test_check_disk_ok()
    test_check_disk_warning()
    test_check_disk_fail()
    test_check_disk_no_smart()
    test_check_all()
    test_summary()
    test_format_report()
    print("\n=== 磁盘健康检测全部自测通过 ✓ ===")
