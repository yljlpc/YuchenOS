#!/usr/bin/env python3
"""
core/hardware.py — 硬件探测层（安装器心脏）
==========================================

职责：
  枚举块设备 / 分区 / 文件系统 / 挂载点，供安装向导"分区"页展示。
  内置安全护栏：自动识别"系统盘"（当前 root 所在盘、挂载了 /boot/efi 的盘、
  以及安装介质所在盘），这些盘在 UI 中**禁止作为安装目标**。

数据来源（按可用性降级）：
  1. lsblk -J  (JSON, 首选)
  2. /sys/block + /sys/block/*/... (无 lsblk 时)
  3. /dev 设备节点存在性 (决定写操作是否可真执行)

纯 Python，无第三方依赖；所有函数可无头调用（GUI 测试 / CI 测试共用）。
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass, field, asdict
from typing import Optional


# ---------------------------------------------------------------------------
# 数据结构
# ---------------------------------------------------------------------------
@dataclass
class Partition:
    name: str            # 分区设备名, 如 sdb1 / nvme0n1p1
    size_bytes: int
    part_type: str = ""  # e.g. "primary"
    fs_type: str = ""    # ext4 / vfat / exfat / swap / ""
    mountpoint: str = ""
    is_system: bool = False      # 系统盘上的分区
    is_target_allowed: bool = True
    is_boot_efi: bool = False
    label: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Disk:
    name: str                 # 整盘, 如 sdb / nvme0n1
    size_bytes: int
    is_removable: bool = False
    removable_reason: str = ""
    fs_types: list = field(default_factory=list)   # 该盘各分区的 fstype
    mountpoints: list = field(default_factory=list)
    is_system_disk: bool = False          # 护栏: 系统盘禁止写入
    is_media_disk: bool = False           # 护栏: 安装介质盘
    is_in_use: bool = False               # 护栏: 盘上有活动挂载点（非系统盘）
    guardrail: str = ""                   # 命中护栏的原因（供 UI 展示）
    partitions: list = field(default_factory=list)

    def usable(self) -> bool:
        """是否允许作为安装目标（未被护栏拦截）。"""
        return not (self.is_system_disk or self.is_media_disk or self.is_in_use)

    def to_dict(self) -> dict:
        return asdict(self)


# ---------------------------------------------------------------------------
# 探测实现
# ---------------------------------------------------------------------------
def _run(cmd: list[str], timeout: int = 20) -> Optional[str]:
    try:
        r = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout, check=False
        )
        return r.stdout if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def _lsblk() -> list:
    """返回 lsblk JSON 的 blockdevices 数组；不可用返回 []。

    不同发行版 lsblk 列名不一（openKylin 无 ROTATION/REMOVE 列），故只取
    基础安全列 NAME,SIZE,TYPE,FSTYPE,MOUNTPOINT,MODEL，键名为
    name/size/type/fstype/model/mountpoint。可移动性走 /sys 回退。
    """
    out = _run(["lsblk", "-J", "-b", "-n",
                "-o", "NAME,SIZE,TYPE,FSTYPE,MOUNTPOINT,MODEL"])
    if not out:
        return []
    try:
        data = json.loads(out)
        return data.get("blockdevices", [])
    except json.JSONDecodeError:
        return []


def _sys_removable(name: str) -> bool:
    """无 lsblk 可移动列时，用 /sys 判定 USB/可移动盘。"""
    base = f"/sys/block/{name}"
    try:
        with open(f"{base}/removable") as f:
            return f.read().strip() == "1"
    except OSError:
        pass
    try:
        # 非旋转（HDD=1 旋转，SSD=0）；USB SSD 也可能 0，仅作参考
        with open(f"{base}/queue/rotational") as f:
            return f.read().strip() == "0"
    except OSError:
        return False


def _blockdev_bytes(name: str) -> int:
    """整块设备大小（字节）；无设备节点时回退 /sys。"""
    dev = f"/dev/{name}"
    if os.path.exists(dev):
        try:
            return os.path.getsize(dev)
        except OSError:
            pass
    # /sys 回退
    try:
        with open(f"/sys/block/{name}/size") as f:
            return int(f.read().strip()) * 512
    except (OSError, ValueError):
        return 0


def _mounted_roots() -> set[str]:
    """当前根文件系统所在的设备名集合（护栏：识别系统盘）。"""
    roots = set()
    try:
        with open("/proc/mounts") as f:
            for line in f:
                parts = line.split()
                if len(parts) >= 2 and parts[1] in ("/", "/boot", "/boot/efi", "/sysroot"):
                    roots.add(os.path.basename(parts[0]))
    except OSError:
        pass
    # 整盘名（去掉分区号）
    whole = set()
    for r in roots:
        if r[:3] in ("sda", "sdb", "sdc", "sr", "md", "dm") or r.startswith("nvme"):
            # nvme0n1p3 -> nvme0n1 ; sda1 -> sda
            import re
            m = re.match(r"^(nvme\d+n\d+|sd[a-z]|md\d+|dm\d+)(\d+)?", r)
            whole.add(m.group(1) if m else r)
    return whole


def detect() -> list[Disk]:
    """枚举所有整盘 + 分区，并打上护栏标记。"""
    disks: list[Disk] = []
    system_roots = _mounted_roots()

    raw = _lsblk()
    for blk in raw:
        if blk.get("type") != "disk":
            continue
        d = Disk(
            name=blk["name"],
            size_bytes=int(blk.get("size", 0) or 0) or _blockdev_bytes(blk["name"]),
            is_removable=_sys_removable(blk["name"]),
            removable_reason=blk.get("model", ""),
        )
        children = blk.get("children", []) or []
        d.fs_types = sorted({p.get("fstype", "") for p in children if p.get("fstype")})
        d.mountpoints = [p.get("mountpoint", "") for p in children if p.get("mountpoint")]
        for p in children:
            par = Partition(
                name=p["name"],
                size_bytes=int(p.get("size", 0) or 0),
                fs_type=p.get("fstype", ""),
                mountpoint=p.get("mountpoint", "") or "",
                is_boot_efi=(p.get("fstype") in ("vfat", "efi", "fat32")
                              and (p.get("mountpoint") or "").startswith("/boot/efi")),
            )
            d.partitions.append(par)
        disks.append(d)

    # ---- 护栏标记 ----
    # 精确识别"根挂载点"：只有 / 、/boot、/boot/efi、/sysroot 命中才算系统盘。
    # （不能用 startswith("/")，否则 /run/media/... 等任意路径都误判）
    SYS_MOUNTS = {"/", "/boot", "/boot/efi", "/sysroot"}
    for d in disks:
        hit = sorted({mp for mp in d.mountpoints if mp in SYS_MOUNTS})
        if d.name in system_roots or hit:
            d.is_system_disk = True
            d.guardrail = (
                f"系统盘（挂载了 {'、'.join(hit) or '/'}），禁止写入"
            )
        # Ventoy 介质识别：挂载点含 ventoy/vtoy 即为介质。
        # 注意：Ventoy 数据盘常为 SATA 内置盘（removable=0），
        # 不能以 is_removable 作门控，否则 465G 的数据盘会被误判可写。
        ventoy_mp = [mp for mp in d.mountpoints
                     if "ventoy" in mp.lower() or "vtoy" in mp.lower()]
        if ventoy_mp:
            d.is_media_disk = True
            d.guardrail = d.guardrail or "安装介质（Ventoy），禁止写入"
        # In-use 识别：非系统盘且非介质盘，但仍有活动挂载点 → 禁止写入。
        # 兜底防护，防止未识别的介质类型被误当目标盘。
        if not d.is_system_disk and not d.is_media_disk and d.mountpoints:
            d.is_in_use = True
            d.guardrail = (d.guardrail or
                f"盘上有活动挂载点（{', '.join(d.mountpoints)}），禁止写入")
    return disks


def format_size(n: int) -> str:
    """字节 → 人类可读。"""
    if n <= 0:
        return "未知"
    for unit in ("B", "K", "M", "G", "T"):
        if n < 1024:
            return f"{n:.0f}{unit}" if unit == "B" else f"{n:.1f}{unit}"
        n /= 1024
    return f"{n:.1f}P"
