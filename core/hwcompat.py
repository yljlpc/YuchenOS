#!/usr/bin/env python3
"""
core/hwcompat.py — 硬件兼容性列表（参照 openKylin v3.0 兼容性列表）
================================================================
openKylin v3.0 按架构提供硬件兼容性列表，在安装前告知用户
哪些硬件已验证兼容。

本模块维护已知兼容的硬件清单（PCI 设备 + USB 设备），
按架构分类，安装时查询当前硬件是否在兼容列表中。
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class HwCompatEntry:
    """硬件兼容性条目。"""
    vendor_id: str           # PCI vendor ID 或 USB VID
    device_id: str = ""      # PCI device ID 或 USB PID（空=通配）
    name: str = ""           # 设备名称
    category: str = "generic"  # gpu | nic | audio | storage | input | generic
    arch: str = "x86_64"     # x86_64 | aarch64 | both
    status: str = "verified"  # verified | experimental | broken
    note: str = ""


# 已知兼容的 PCI 设备（按类别）
_PCI_COMPAT = [
    # GPU
    HwCompatEntry("10de", "1f06", "NVIDIA GeForce GTX 1660", "gpu", "x86_64", "verified", "需要闭源驱动"),
    HwCompatEntry("10de", "2206", "NVIDIA GeForce RTX 3060", "gpu", "x86_64", "verified", "需要闭源驱动"),
    HwCompatEntry("10de", "2484", "NVIDIA GeForce RTX 4060", "gpu", "x86_64", "verified", "需要闭源驱动"),
    HwCompatEntry("1002", "0f46", "AMD Radeon RX 5500 XT", "gpu", "x86_64", "verified", "开源 amdgpu 驱动"),
    HwCompatEntry("1002", "73ff", "AMD Radeon RX 6800 XT", "gpu", "x86_64", "verified", "开源 amdgpu 驱动"),
    HwCompatEntry("8086", "9a49", "Intel UHD Graphics (Tiger Lake)", "gpu", "x86_64", "verified", "开源 i915 驱动"),
    HwCompatEntry("8086", "46a6", "Intel Iris Xe (Alder Lake)", "gpu", "x86_64", "verified", "开源 i915 驱动"),
    # NIC
    HwCompatEntry("8086", "1539", "Intel I211 千兆网卡", "nic", "x86_64", "verified", "内核 igb 驱动"),
    HwCompatEntry("8086", "15d7", "Intel Wi-Fi 6 AX200", "nic", "x86_64", "verified", "内核 iwlwifi 驱动"),
    HwCompatEntry("14e4", "165f", "Broadcom BCM43142 无线网卡", "nic", "x86_64", "experimental", "需 bcmwl 闭源驱动"),
    # Audio
    HwCompatEntry("10de", "10f0", "NVIDIA MCP55 HD Audio", "audio", "x86_64", "verified", "内核 snd-hda-intel"),
    HwCompatEntry("8086", "51c8", "Intel Alder Lake HD Audio", "audio", "x86_64", "verified", "内核 snd-hda-intel"),
    HwCompatEntry("1002", "1640", "AMD Navi 21 HDMI Audio", "audio", "x86_64", "verified", "内核 snd-hda-intel"),
    # Storage
    HwCompatEntry("8086", "27c1", "Intel 700 Series NVMe", "storage", "x86_64", "verified", "内核 nvme"),
    HwCompatEntry("144d", "a809", "Samsung 980 NVMe SSD", "storage", "x86_64", "verified", "内核 nvme"),
    HwCompatEntry("1458", "a455", "WD Black SN850X NVMe SSD", "storage", "x86_64", "verified", "内核 nvme"),
]

# 已知兼容的 USB 设备
_USB_COMPAT = [
    HwCompatEntry("046d", "c077", "Logitech USB Optical Mouse", "input", "both", "verified", "内核 usbhid"),
    HwCompatEntry("046d", "c31c", "Logitech USB Keyboard", "input", "both", "verified", "内核 usbhid"),
    HwCompatEntry("04f2", "b55d", "Chicony USB Camera", "generic", "both", "verified", "内核 uvcvideo"),
    HwCompatEntry("0bda", "8153", "Realtek USB 3.0 GbE", "nic", "both", "verified", "内核 r8152"),
    HwCompatEntry("0bda", "8179", "Realtek RTL8188CUS Wireless", "nic", "both", "experimental", "内核 r8188eu"),
    HwCompatEntry("1a86", "5722", "QinHeng CH340 USB-Serial", "generic", "both", "verified", "内核 ch341"),
]


@dataclass
class HwCompatReport:
    """硬件兼容性查询报告。"""
    total: int = 0
    verified: int = 0
    experimental: int = 0
    broken: int = 0
    unknown: int = 0
    details: list = field(default_factory=list)

    @property
    def has_issues(self) -> bool:
        return self.broken > 0 or self.experimental > 0

    def summary(self) -> dict:
        return {
            "total": self.total,
            "verified": self.verified,
            "experimental": self.experimental,
            "broken": self.broken,
            "unknown": self.unknown,
            "has_issues": self.has_issues,
        }

    def format_report(self) -> str:
        lines = ["硬件兼容性报告", "=" * 40]
        if self.total == 0:
            lines.append("  未检测到已知硬件兼容性信息。")
        else:
            for d in self.details:
                icon = {
                    "verified": "✓", "experimental": "⚠",
                    "broken": "✗", "unknown": "?",
                }.get(d.status, "?")
                lines.append(
                    f"  {icon} {d.name}  [{d.category}]  ({d.status})"
                )
                if d.note:
                    lines.append(f"     {d.note}")
        lines.append("=" * 40)
        lines.append(
            f"已验证 {self.verified} | 实验性 {self.experimental}"
            f" | 不兼容 {self.broken} | 未知 {self.unknown}"
        )
        return "\n".join(lines)


def query(vendor_id: str, device_id: str = "",
         arch: str = "x86_64") -> HwCompatReport:
    """查询硬件兼容性。

    vendor_id: PCI vendor ID 或 USB VID（如 "10de"）
    device_id: PCI device ID 或 USB PID（如 "1f06"，空=通配）
    arch: CPU 架构（x86_64 | aarch64）
    """
    report = HwCompatReport()
    vid = (vendor_id or "").strip().lower()
    did = (device_id or "").strip().lower()

    # 查 PCI 兼容表
    for entry in _PCI_COMPAT:
        if entry.arch not in (arch, "both"):
            continue
        if entry.vendor_id != vid:
            continue
        if did and entry.device_id and entry.device_id != did:
            continue
        report.total += 1
        if entry.status == "verified":
            report.verified += 1
        elif entry.status == "experimental":
            report.experimental += 1
        elif entry.status == "broken":
            report.broken += 1
        report.details.append(entry)

    # 查 USB 兼容表
    for entry in _USB_COMPAT:
        if entry.arch not in (arch, "both"):
            continue
        if entry.vendor_id != vid:
            continue
        if entry.device_id and entry.device_id != did:
            continue
        report.total += 1
        if entry.status == "verified":
            report.verified += 1
        elif entry.status == "experimental":
            report.experimental += 1
        elif entry.status == "broken":
            report.broken += 1
        report.details.append(entry)

    # 如果没找到，标记为未知
    if report.total == 0 and vid:
        report.total = 1
        report.unknown = 1
        report.details.append(HwCompatEntry(
            vendor_id=vid, device_id=did,
            name=f"未知设备 ({vid}:{did or '*'})",
            category="unknown", arch=arch, status="unknown",
            note="未在兼容性列表中，可能需要手动配置驱动",
        ))

    return report


def format_report(report: HwCompatReport) -> str:
    return report.format_report()


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import sys
    import json

    if "--json" in sys.argv and len(sys.argv) >= 3:
        vid = sys.argv[sys.argv.index("--json") + 1]
        did = ""
        if len(sys.argv) >= 4:
            did = sys.argv[sys.argv.index("--json") + 2]
        report = query(vid, did)
        print(json.dumps({
            "summary": report.summary(),
            "details": [
                {
                    "name": d.name, "category": d.category,
                    "status": d.status, "note": d.note,
                }
                for d in report.details
            ],
        }, ensure_ascii=False, indent=2))
    else:
        # 演示：查询几个常见设备
        demo = [
            ("10de", "1f06"),  # NVIDIA GTX 1660
            ("8086", "9a49"),  # Intel UHD
            ("046d", "c077"),  # Logitech Mouse
            ("14e4", "165f"),  # Broadcom WiFi
        ]
        for vid, did in demo:
            print(f"\n查询 {vid}:{did}:")
            r = query(vid, did)
            print(format_report(r))
