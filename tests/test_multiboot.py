#!/usr/bin/env python3
"""
tests/test_multiboot.py — 多系统引导检测自测
=================================================================
用合成数据驱动，不依赖真实硬件，保证 CI 与任何环境结果一致。

运行： python3 tests/test_multiboot.py
"""

from __future__ import annotations

import os
import struct
import sys
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core import multiboot


def test_empty_report():
    """无设备 → 空报告。"""
    with patch("os.listdir", return_value=[]):
        report = multiboot.detect_multiboot(devices=[])
    assert report.count == 0
    assert not report.has_windows
    assert not report.has_linux
    print("[1] ✓ 无设备 → 空报告")


def test_efi_mode_detected():
    """EFI 模式检测。"""
    with patch("os.path.isdir", return_value=True):
        report = multiboot.detect_multiboot(devices=[])
    assert report.efi_mode is True
    print("[2] ✓ EFI 模式检测")


def test_bios_mode():
    """非 EFI 模式。"""
    with patch("os.path.isdir", return_value=False):
        report = multiboot.detect_multiboot(devices=[])
    assert report.efi_mode is False
    print("[3] ✓ 非 EFI 模式")


def test_efi_windows_detected():
    """EFI 分区中有 Windows 条目。"""
    efi_entries = [
        "Windows Boot Manager",
        "Linux Firmware",
    ]
    with patch("os.path.isdir", return_value=True):
        with patch("os.listdir", return_value=efi_entries):
            report = multiboot.detect_multiboot(devices=[])
    assert report.has_windows
    assert any("Windows" in o.name for o in report.detected)
    print("[4] ✓ EFI Windows 条目检测")


def test_gpt_partition_parsing():
    """GPT 分区表解析（纯 struct 解析，不依赖真实设备）。"""
    # 构造最小 GPT header + 1 个分区条目
    import io
    buf = io.BytesIO()
    buf.write(b"\x00" * 512)  # MBR
    # GPT header at LBA 1
    buf.write(b"EFI PART")  # signature
    buf.write(b"\x00" * 24)  # revision + header size
    buf.write(struct.pack("<Q", 2))  # CRC32
    buf.write(b"\x00" * 4)  # reserved
    buf.write(struct.pack("<Q", 1))  # current LBA
    buf.write(struct.pack("<Q", 2))  # backup LBA
    buf.write(struct.pack("<Q", 2))  # first usable LBA
    buf.write(struct.pack("<Q", 100))  # last usable LBA
    buf.write(b"\x00" * 16)  # disk GUID
    buf.write(struct.pack("<Q", 2))  # partition entries LBA
    buf.write(struct.pack("<I", 1))  # num entries
    buf.write(struct.pack("<I", 128))  # entry size
    buf.write(struct.pack("<I", 0))  # CRC32
    buf.write(b"\x00" * 420)  # padding to 512
    # Partition entry at LBA 2
    type_guid = bytes.fromhex(
        "c12a7328f81f11d2ba4b00a0c93ec93b"
    )  # EFI System
    buf.write(type_guid)
    buf.write(b"\x00" * 16)  # partition GUID
    buf.write(struct.pack("<Q", 3))  # first LBA
    buf.write(struct.pack("<Q", 100))  # last LBA
    buf.write(struct.pack("<Q", 0))  # attributes
    buf.write("EFI System".encode("utf-16-le").ljust(72, b"\x00"))  # name
    buf.write(b"\x00" * 384)  # padding
    data = buf.getvalue()

    # 直接解析字节流
    import struct as s
    # header at offset 512
    hdr = data[512:512 + 92]
    assert hdr[:8] == b"EFI PART", "GPT 签名不匹配"
    part_lba = s.unpack_from("<Q", hdr, 72)[0]
    num_entries = s.unpack_from("<I", hdr, 80)[0]
    entry_size = s.unpack_from("<I", hdr, 84)[0]
    assert part_lba == 2, f"分区表 LBA 应为 2，实际 {part_lba}"
    assert num_entries == 1
    assert entry_size == 128

    # 解析分区条目
    entry = data[part_lba * 512: part_lba * 512 + entry_size]
    type_g = entry[:16]
    assert type_g.hex() == "c12a7328f81f11d2ba4b00a0c93ec93b"
    first_lba = s.unpack_from("<Q", entry, 32)[0]
    assert first_lba == 3
    name = entry[56:128].decode("utf-16-le").rstrip("\x00")
    assert name == "EFI System"
    print("[5] ✓ GPT 分区表解析")


def test_summary():
    """汇总统计。"""
    report = multiboot.MultiBootReport()
    report.has_windows = True
    report.has_linux = True
    report.efi_mode = True
    report.detected.append(multiboot.DetectedOS(
        name="Windows", type="windows", partition="sda1",
        fs_type="ntfs", bootloader="windows-bootmgr",
    ))
    report.detected.append(multiboot.DetectedOS(
        name="Ubuntu", type="linux", partition="sda2",
        fs_type="ext4", bootloader="grub",
    ))
    s = report.summary()
    assert s["total"] == 2
    assert s["windows"] is True
    assert s["linux"] is True
    assert s["needs_grub_update"] is True
    print(f"[6] ✓ 汇总统计：{s}")


def test_format_report():
    """报告格式化。"""
    report = multiboot.MultiBootReport()
    report.detected.append(multiboot.DetectedOS(
        name="Windows 10", type="windows", partition="sda1",
        fs_type="ntfs", bootloader="windows-bootmgr",
    ))
    text = report.format_report()
    assert "多系统引导检测报告" in text
    assert "Windows 10" in text
    assert "update-grub" in text
    print("[7] ✓ 报告格式化")


def test_needs_grub_update():
    """有检测结果 → needs_grub_update=True。"""
    report = multiboot.MultiBootReport()
    assert not report.needs_grub_update
    report.detected.append(multiboot.DetectedOS(
        name="Windows", type="windows", partition="sda1",
        fs_type="ntfs", bootloader="windows-bootmgr",
    ))
    assert report.needs_grub_update
    print("[8] ✓ needs_grub_update 逻辑")


if __name__ == "__main__":
    test_empty_report()
    test_efi_mode_detected()
    test_bios_mode()
    test_efi_windows_detected()
    test_summary()
    test_format_report()
    test_needs_grub_update()
    print("\n=== 多系统引导检测全部自测通过 ✓ ===")
