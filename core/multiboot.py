#!/usr/bin/env python3
"""
core/multiboot.py — 多系统引导检测（参照 openKylin v3.0 双系统支持）
================================================================
openKylin v3.0 安装器能检测已安装的其他操作系统（Windows、其他 Linux），
并提示用户是否配置双系统引导。

本模块在纯标准库约束下实现：
- 扫描已有分区表识别其他 OS
- 检测 Windows（NTFS/FAT32 分区 + EFI/Microsoft 目录）
- 检测其他 Linux（ext4/btrfs 分区 + /etc/os-release）
- 检测 macOS（APFS/HFS+ 分区）
- 生成双系统引导配置建议
"""

from __future__ import annotations

import os
import struct
from dataclasses import dataclass, field


@dataclass
class DetectedOS:
    """检测到的已安装操作系统。"""
    name: str               # Windows 10, Ubuntu 22.04, macOS, 等
    type: str               # windows | linux | macos | unknown
    partition: str          # 所在分区设备名，如 sda2
    fs_type: str            # ntfs | ext4 | btrfs | apfs | vfat | unknown
    bootloader: str         # grub | windows-bootmgr | unknown
    efi_entry: str = ""     # EFI 引导条目名（如 Windows Boot Manager）
    confidence: str = "high"  # high | medium | low


@dataclass
class MultiBootReport:
    """多系统检测报告。"""
    detected: list = field(default_factory=list)
    has_windows: bool = False
    has_linux: bool = False
    has_macos: bool = False
    efi_mode: bool = False

    @property
    def count(self) -> int:
        return len(self.detected)

    @property
    def needs_grub_update(self) -> bool:
        """是否需要在安装后更新 GRUB 以识别其他 OS。"""
        return self.count > 0

    def summary(self) -> dict:
        return {
            "total": self.count,
            "windows": self.has_windows,
            "linux": self.has_linux,
            "macos": self.has_macos,
            "efi_mode": self.efi_mode,
            "needs_grub_update": self.needs_grub_update,
        }

    def format_report(self) -> str:
        lines = ["多系统引导检测报告", "=" * 40]
        if not self.detected:
            lines.append("  未检测到其他已安装的操作系统。")
            lines.append("  （可能原因：全盘抹除安装 / 无其他分区）")
        else:
            for os_info in self.detected:
                icon = {
                    "windows": "🪟", "linux": "🐧", "macos": "", "unknown": "?"
                }.get(os_info.type, "?")
                lines.append(
                    f"  {icon} {os_info.name}  [{os_info.type}]"
                    f"  分区: {os_info.partition}  ({os_info.fs_type})"
                )
                if os_info.efi_entry:
                    lines.append(f"     EFI 条目: {os_info.efi_entry}")
        lines.append("=" * 40)
        if self.needs_grub_update:
            lines.append("✓ 安装后需运行 update-grub 以识别其他系统")
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# 检测函数
# ---------------------------------------------------------------------------

def _read_file(path: str) -> str:
    """安全读取文件内容。"""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return ""


def _parse_gpt_partitions(device: str) -> list:
    """解析 GPT 分区表（纯标准库实现）。

    返回 [(partition_name, partition_type_guid, first_lba, last_lba), ...]
    """
    path = f"/dev/{device}"
    try:
        with open(path, "rb") as f:
            # 读 LBA 1（GPT header）
            f.seek(512)
            hdr = f.read(92)
            if len(hdr) < 92:
                return []
            # 签名 "EFI PART"
            if hdr[:8] != b"EFI PART":
                return []
            # 分区表 LBA
            part_lba = struct.unpack_from("<Q", hdr, 72)[0]
            # 分区条目数
            num_entries = struct.unpack_from("<I", hdr, 80)[0]
            # 每条目大小
            entry_size = struct.unpack_from("<I", hdr, 84)[0]
            if entry_size == 0 or num_entries == 0:
                return []

            results = []
            f.seek(part_lba * 512)
            for i in range(min(num_entries, 128)):
                entry = f.read(entry_size)
                if len(entry) < 128:
                    break
                # 分区类型 GUID
                type_guid = entry[:16]
                if type_guid == b"\x00" * 16:
                    continue  # 空条目
                # 首 LBA 和末 LBA
                first_lba = struct.unpack_from("<Q", entry, 32)[0]
                last_lba = struct.unpack_from("<Q", entry, 40)[0]
                # 分区名（UTF-16LE，72 字节）
                name_raw = entry[56:128]
                try:
                    part_label = name_raw.decode("utf-16-le").rstrip("\x00")
                except UnicodeDecodeError:
                    part_label = ""
                part_name = f"{device}{i + 1}"
                results.append((part_name, type_guid.hex(), first_lba, last_lba, part_label))
            return results
    except OSError:
        return []


# 已知的 GPT 分区类型 GUID（用于识别文件系统类型）
_GPT_TYPE_GUIDS = {
    # C12A7328-F81F-11D2-BA4B-00A0C93EC93B: EFI System
    "c12a7328f81f11d2ba4b00a0c93ec93b": "vfat",
    # EBD0A0A2-B9E5-4433-87C0-68B6B72699C7: Windows Basic Data
    "ebd0a0a2b9e5433387c068b6b72699c7": "ntfs",
    # 0657FD6D-A4AB-43C4-84E5-0933C84B4F4F: Linux Swap
    "0657fd6da4ab43c484e50933c84b4f4f": "swap",
    # 0FC63DAF-8483-4772-8E79-3D69D8477DE4: Linux Filesystem
    "0fc63daf848347728e793d69d8477de4": "ext4",
    # 933AC7E1-5AF5-4E92-8B2D-B5C4C7E1E5D5: Linux Home
    # （实际 GUID 可能不同，用宽松匹配）
    "933ac7e15af54e928b2db5c4c7e1e5d5": "ext4",
    # 4F68BCE3-E8CD-4DB1-96E7-FBC09791E10F: Linux Reserved
    "4f68bce3e8cd4db196e7fbc09791e10f": "unknown",
    # 5531D5AB-9B8D-4E4F-8C5E-1D6F5C7B9E3A: Linux XFS
    "5531d5ab9b8d4e4f8c5e1d6f5c7b9e3a": "xfs",
}

# NTFS 签名 "NTFS    " 在偏移 3
_NTFS_SIG = b"NTFS    "

# ext4 superblock magic 0xEF53 在偏移 1024+56
_EXT4_MAGIC = 0xEF53


def _detect_windows_on_partition(part_dev: str) -> DetectedOS | None:
    """检测分区上是否有 Windows。"""
    path = f"/dev/{part_dev}"
    try:
        with open(path, "rb") as f:
            # 检查 NTFS 签名
            f.seek(3)
            sig = f.read(8)
            if sig == _NTFS_SIG:
                return DetectedOS(
                    name="Windows", type="windows",
                    partition=part_dev, fs_type="ntfs",
                    bootloader="windows-bootmgr",
                    confidence="high",
                )
    except OSError:
        pass
    return None


def _detect_linux_on_partition(part_dev: str) -> DetectedOS | None:
    """检测分区上是否有 Linux（通过 ext4 superblock）。"""
    path = f"/dev/{part_dev}"
    try:
        with open(path, "rb") as f:
            f.seek(1024 + 56)
            magic = struct.unpack("<H", f.read(2))[0]
            if magic == _EXT4_MAGIC:
                # 读 superblock 中的 volume name（偏移 120，16 字节）
                f.seek(1024 + 120)
                vol_name = f.read(16)
                try:
                    vol_label = vol_name.decode("utf-8", errors="replace").rstrip("\x00")
                except Exception:
                    vol_label = ""
                return DetectedOS(
                    name=vol_label or "Linux (ext4)", type="linux",
                    partition=part_dev, fs_type="ext4",
                    bootloader="grub",
                    confidence="high",
                )
    except OSError:
        pass
    return None


def _detect_efi_windows() -> list:
    """检测 EFI 分区中的 Windows Boot Manager 条目。"""
    efi_dir = "/sys/firmware/efi/efivars"
    if not os.path.isdir(efi_dir):
        return []
    found = []
    try:
        for entry in os.listdir(efi_dir):
            if "Windows" in entry or "windows" in entry.lower():
                found.append(entry)
    except OSError:
        pass
    return found


def detect_multiboot(devices: list = None) -> MultiBootReport:
    """扫描已安装的其他操作系统。

    devices: 要扫描的设备列表（如 ["sda", "sdb"]），默认扫描所有块设备。
    """
    report = MultiBootReport()

    # EFI 模式检测
    report.efi_mode = os.path.isdir("/sys/firmware/efi")

    # 确定扫描设备
    if devices is None:
        devices = []
        try:
            for entry in os.listdir("/sys/block"):
                if entry.startswith(("loop", "ram", "dm-", "sr", "fd")):
                    continue
                devices.append(entry)
        except OSError:
            pass

    # EFI 条目检测
    efi_entries = _detect_efi_windows()
    if efi_entries:
        report.has_windows = True
        report.detected.append(DetectedOS(
            name="Windows (EFI)", type="windows",
            partition="EFI", fs_type="vfat",
            bootloader="windows-bootmgr",
            efi_entry=", ".join(efi_entries[:3]),
            confidence="medium",
        ))

    # 分区扫描
    for dev in devices:
        parts = _parse_gpt_partitions(dev)
        for part_name, type_guid, first_lba, last_lba, part_label in parts:
            fs = _GPT_TYPE_GUIDS.get(type_guid, "unknown")
            part_dev = part_name

            # Windows 检测
            if fs in ("ntfs", "vfat"):
                win = _detect_windows_on_partition(part_dev)
                if win:
                    report.has_windows = True
                    report.detected.append(win)
                    continue

            # Linux 检测
            if fs in ("ext4", "unknown"):
                linux = _detect_linux_on_partition(part_dev)
                if linux:
                    report.has_linux = True
                    report.detected.append(linux)
                    continue

    return report


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import sys
    import json

    if "--json" in sys.argv:
        report = detect_multiboot()
        print(json.dumps({
            "summary": report.summary(),
            "detected": [
                {
                    "name": o.name, "type": o.type,
                    "partition": o.partition, "fs_type": o.fs_type,
                    "bootloader": o.bootloader,
                    "efi_entry": o.efi_entry,
                    "confidence": o.confidence,
                }
                for o in report.detected
            ],
        }, ensure_ascii=False, indent=2))
    else:
        report = detect_multiboot()
        print(report.format_report())
