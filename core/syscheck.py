#!/usr/bin/env python3
"""
core/syscheck.py — 系统要求预检（参照 deepin v25 硬件检测）
================================================================
deepin v25 安装器在安装前检查：内存、磁盘空间、EFI、CPU 架构、
虚拟机环境、NVIDIA GPU 警告等。openKylin v3.0 按架构提供兼容性列表。

本模块在纯标准库约束下实现可检测项：
- 内存（/proc/meminfo）
- CPU 架构（platform.machine）
- 磁盘空间（os.statvfs on / and target mount）
- EFI 变量（/sys/firmware/efi）
- 虚拟机检测（/sys/class/dmi/product_name）
- NVIDIA GPU 检测（lspci 不可用时用 /sys/bus/pci）
"""

from __future__ import annotations

import os
import platform
from dataclasses import dataclass, field

from .sysfsutil import read_sysfs as _read_file  # 公共 sysfs 读取（审计收敛）


@dataclass
class SysCheckResult:
    """单项检查结果。"""
    name: str
    category: str          # memory | cpu | disk | efi | vm | gpu
    level: str             # pass | warn | fail | info
    value: str
    detail: str = ""
    suggestion: str = ""


@dataclass
class SysCheckReport:
    """系统要求预检报告。"""
    results: list = field(default_factory=list)

    @property
    def has_fail(self) -> bool:
        return any(r.level == "fail" for r in self.results)

    @property
    def has_warn(self) -> bool:
        return any(r.level == "warn" for r in self.results)

    @property
    def pass_count(self) -> int:
        return sum(1 for r in self.results if r.level == "pass")

    @property
    def warn_count(self) -> int:
        return sum(1 for r in self.results if r.level == "warn")

    @property
    def fail_count(self) -> int:
        return sum(1 for r in self.results if r.level == "fail")

    def summary(self) -> dict:
        return {
            "total": len(self.results),
            "pass": self.pass_count,
            "warn": self.warn_count,
            "fail": self.fail_count,
            "has_fail": self.has_fail,
            "has_warn": self.has_warn,
        }

    def format_report(self) -> str:
        lines = ["系统要求预检报告", "=" * 40]
        for r in self.results:
            icon = {"pass": "✓", "warn": "⚠", "fail": "✗", "info": "○"}.get(r.level, "?")
            lines.append(f"  {icon} [{r.category}] {r.name}: {r.value}")
            if r.detail:
                lines.append(f"     {r.detail}")
            if r.suggestion:
                lines.append(f"     → {r.suggestion}")
        lines.append("=" * 40)
        s = self.summary()
        lines.append(f"通过 {s['pass']} | 警告 {s['warn']} | 失败 {s['fail']}")
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# 检查函数
# ---------------------------------------------------------------------------

def _check_memory(min_gb: float = 2.0) -> SysCheckResult:
    """检查可用内存（deepin 要求 ≥2GB）。"""
    try:
        with open("/proc/meminfo", "r", encoding="utf-8") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    kb = int(line.split()[1])
                    gb = kb / (1024 * 1024)
                    if gb >= min_gb:
                        return SysCheckResult(
                            name="内存", category="memory", level="pass",
                            value=f"{gb:.1f} GB",
                            detail=f"可用内存 {gb:.1f} GB（最低要求 {min_gb} GB）",
                        )
                    return SysCheckResult(
                        name="内存", category="memory", level="warn",
                        value=f"{gb:.1f} GB",
                        detail=f"可用内存 {gb:.1f} GB，低于推荐值 {min_gb} GB",
                        suggestion="建议至少 2 GB 内存以保证流畅运行",
                    )
    except OSError:
        pass
    return SysCheckResult(
        name="内存", category="memory", level="info",
        value="未知", detail="无法读取 /proc/meminfo",
    )


def _check_arch(supported: tuple = ("x86_64", "aarch64", "loongarch64", "riscv64")) -> SysCheckResult:
    """检查 CPU 架构是否在支持列表内。"""
    arch = platform.machine() or "unknown"
    if arch in supported:
        return SysCheckResult(
            name="CPU 架构", category="cpu", level="pass",
            value=arch, detail=f"架构 {arch} 在支持列表内",
        )
    return SysCheckResult(
        name="CPU 架构", category="cpu", level="warn",
        value=arch,
        detail=f"架构 {arch} 不在已知支持列表 {supported}",
        suggestion="该架构可能不受支持，请确认 YuchenOS 是否提供对应构建",
    )


def _check_disk_space(min_gb: float = 8.0, path: str = "/") -> SysCheckResult:
    """检查根分区可用空间。"""
    try:
        st = os.statvfs(path)
        avail_gb = st.f_bavail * st.f_frsize / (1024 ** 3)
        if avail_gb >= min_gb:
            return SysCheckResult(
                name="磁盘空间", category="disk", level="pass",
                value=f"{avail_gb:.1f} GB 可用",
                detail=f"{path} 可用 {avail_gb:.1f} GB（最低要求 {min_gb} GB）",
            )
        return SysCheckResult(
            name="磁盘空间", category="disk", level="warn",
            value=f"{avail_gb:.1f} GB 可用",
            detail=f"{path} 可用 {avail_gb:.1f} GB，低于推荐值 {min_gb} GB",
            suggestion="安装介质至少需要 8 GB 可用空间",
        )
    except OSError:
        pass
    return SysCheckResult(
        name="磁盘空间", category="disk", level="info",
        value="未知", detail=f"无法读取 {path} 的磁盘空间",
    )


def _check_efi() -> SysCheckResult:
    """检查 EFI 固件是否存在（UEFI 引导前提）。"""
    if os.path.isdir("/sys/firmware/efi"):
        return SysCheckResult(
            name="EFI 固件", category="efi", level="pass",
            value="已检测到 EFI",
            detail="/sys/firmware/efi 存在，支持 UEFI 引导",
        )
    return SysCheckResult(
        name="EFI 固件", category="efi", level="info",
        value="未检测到 EFI",
        detail="/sys/firmware/efi 不存在，将使用传统 BIOS 引导",
        suggestion="如目标机器支持 UEFI，建议在 BIOS 中开启",
    )


def _check_vm() -> SysCheckResult:
    """检测是否在虚拟机中运行。"""
    vm_keywords = {
        "VMware", "VirtualBox", "KVM", "QEMU", "Xen",
        "Bochs", "Parallels", "Hyper-V", "Bareflank",
    }
    try:
        with open("/sys/class/dmi/product_name", "r", encoding="utf-8") as f:
            name = f.read().strip()
        for kw in vm_keywords:
            if kw.lower() in name.lower():
                return SysCheckResult(
                    name="运行环境", category="vm", level="info",
                    value=f"检测到虚拟机：{name}",
                    detail=f"DMI 产品名: {name}",
                    suggestion="虚拟机中安装可能遇到驱动兼容问题",
                )
    except OSError:
        pass
    return SysCheckResult(
        name="运行环境", category="vm", level="pass",
        value="物理机",
        detail="未检测到虚拟机标识",
    )


def _check_nvidia() -> SysCheckResult:
    """检测 NVIDIA GPU（闭源驱动兼容性提示）。"""
    try:
        for entry in os.listdir("/sys/bus/pci/devices"):
            base = os.path.join("/sys/bus/pci/devices", entry)
            vendor = _read_file(os.path.join(base, "vendor"))
            if vendor and "10de" in vendor.strip().lower():
                return SysCheckResult(
                    name="GPU", category="gpu", level="warn",
                    value="检测到 NVIDIA GPU",
                    detail=f"PCI vendor 10de（NVIDIA）设备: {entry}",
                    suggestion="NVIDIA 闭源驱动需手动安装；开源 nouveau 可能性能不足",
                )
    except OSError:
        pass
    return SysCheckResult(
        name="GPU", category="gpu", level="pass",
        value="未检测到 NVIDIA GPU 或无 PCI 设备",
        detail="无需额外 GPU 驱动配置",
    )


def _check_secure_boot() -> SysCheckResult:
    """检测 Secure Boot 状态（参照 deepin v25 安装前提示）。

    deepin v25 安装指南建议关闭 Secure Boot，否则可能出现：
    - 无法从 U 盘启动
    - 核外驱动加载失败
    - 系统休眠异常
    """
    efi_dir = "/sys/firmware/efi"
    if not os.path.isdir(efi_dir):
        return SysCheckResult(
            name="Secure Boot", category="security", level="info",
            value="非 UEFI 环境（Legacy BIOS）",
            detail="无 Secure Boot 概念，无需检测",
        )
    # 读 efi 变量判断 Secure Boot 状态
    try:
        sb_path = os.path.join(efi_dir, "efivars", "SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c")
        if os.path.isfile(sb_path):
            with open(sb_path, "rb") as f:
                data = f.read()
                # SecureBoot 变量：前 4 字节属性，后 1 字节值（01=启用，00=禁用）
                if len(data) >= 5 and data[4] == 1:
                    return SysCheckResult(
                        name="Secure Boot", category="security", level="warn",
                        value="Secure Boot 已启用",
                        detail="efivars SecureBoot 变量值为 01",
                        suggestion="建议在 BIOS 中关闭 Secure Boot，否则可能无法从 U 盘启动或核外驱动加载失败",
                    )
    except OSError:
        pass
    return SysCheckResult(
        name="Secure Boot", category="security", level="pass",
        value="Secure Boot 未启用或无法检测",
        detail="正常安装流程不受影响",
    )


# ---------------------------------------------------------------------------
# 主入口
# ---------------------------------------------------------------------------

def check_all(min_memory_gb: float = 8.0,
              min_disk_gb: float = 64.0,
              check_vm: bool = True,
              check_gpu: bool = True,
              check_secure_boot: bool = True) -> SysCheckReport:
    """运行全部系统要求预检，返回报告。"""
    report = SysCheckReport()
    report.results.append(_check_memory(min_memory_gb))
    report.results.append(_check_arch())
    report.results.append(_check_disk_space(min_disk_gb))
    report.results.append(_check_efi())
    if check_vm:
        report.results.append(_check_vm())
    if check_gpu:
        report.results.append(_check_nvidia())
    if check_secure_boot:
        report.results.append(_check_secure_boot())
    return report


def format_report(report: SysCheckReport) -> str:
    """格式化报告为文本。"""
    return report.format_report()


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import sys
    import json

    if "--json" in sys.argv:
        report = check_all()
        print(json.dumps({
            "summary": report.summary(),
            "results": [
                {
                    "name": r.name, "category": r.category,
                    "level": r.level, "value": r.value,
                    "detail": r.detail, "suggestion": r.suggestion,
                }
                for r in report.results
            ],
        }, ensure_ascii=False, indent=2))
    else:
        report = check_all()
        print(format_report(report))
