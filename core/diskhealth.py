#!/usr/bin/env python3
"""
core/diskhealth.py — 磁盘健康检测（参照 deepin v25 SMART 检测）
================================================================
deepin v25 安装器在安装前检查磁盘 SMART 状态，预警即将故障的磁盘。

本模块在纯标准库约束下实现：
- 读取 /sys/block/<dev>/device/health（部分内核支持）
- 读取 /sys/block/<dev>/device/model 识别磁盘型号
- 读取 /sys/block/<dev>/device/size 获取容量
- 回退：无 SMART 数据时标注「无法检测」
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field


@dataclass
class DiskHealth:
    """单个磁盘健康状态。"""
    device: str               # sda, sdb, ...
    model: str = ""           # 磁盘型号
    size_bytes: int = 0       # 磁盘容量
    health: str = "unknown"   # ok | warning | fail | unknown
    smart_available: bool = False  # SMART 数据是否可用
    detail: str = ""          # 详细信息


@dataclass
class DiskHealthReport:
    """磁盘健康检测报告。"""
    results: list = field(default_factory=list)

    @property
    def has_warning(self) -> bool:
        return any(r.health in ("warning", "fail") for r in self.results)

    @property
    def ok_count(self) -> int:
        return sum(1 for r in self.results if r.health == "ok")

    @property
    def warning_count(self) -> int:
        return sum(1 for r in self.results if r.health == "warning")

    @property
    def fail_count(self) -> int:
        return sum(1 for r in self.results if r.health == "fail")

    def summary(self) -> dict:
        return {
            "total": len(self.results),
            "ok": self.ok_count,
            "warning": self.warning_count,
            "fail": self.fail_count,
            "has_warning": self.has_warning,
        }

    def format_report(self) -> str:
        lines = ["磁盘健康检测报告", "=" * 40]
        if not self.results:
            lines.append("  未检测到磁盘。")
        else:
            for r in self.results:
                icon = {"ok": "✓", "warning": "⚠", "fail": "✗",
                        "unknown": "?"}.get(r.health, "?")
                size_str = (f"{r.size_bytes / (1024**3):.0f} GB"
                            if r.size_bytes else "未知")
                lines.append(
                    f"  {icon} {r.device}  ({r.model or '未知型号'})"
                    f"  {size_str}  [{r.health}]"
                )
                if r.detail:
                    lines.append(f"     {r.detail}")
        lines.append("=" * 40)
        if self.has_warning:
            lines.append("⚠ 存在健康警告的磁盘，建议检查后再安装")
        return "\n".join(lines)


def _read_file(path: str) -> str:
    """安全读取文件内容。"""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return ""


def check_disk(device: str) -> DiskHealth:
    """检测单个磁盘健康状态。"""
    base = f"/sys/block/{device}/device"
    model = _read_file(f"{base}/model")
    size_str = _read_file(f"/sys/block/{device}/size")
    health_raw = _read_file(f"{base}/health")

    size_bytes = 0
    if size_str:
        try:
            sectors = int(size_str)
            size_bytes = sectors * 512
        except ValueError:
            pass

    health = DiskHealth(
        device=device,
        model=model,
        size_bytes=size_bytes,
    )

    # SMART 健康数据（部分内核/驱动支持）
    if health_raw:
        health.smart_available = True
        val = health_raw.lower()
        if val in ("ok", "pass", "good", "healthy"):
            health.health = "ok"
            health.detail = f"SMART 状态：{health_raw}"
        elif val in ("warning", "degraded", "pre-fail"):
            health.health = "warning"
            health.detail = f"SMART 警告：{health_raw}"
        elif val in ("fail", "failed", "critical"):
            health.health = "fail"
            health.detail = f"SMART 失败：{health_raw}"
        else:
            health.health = "unknown"
            health.detail = f"SMART 原始值：{health_raw}"
    else:
        health.health = "unknown"
        health.detail = "无法读取 SMART 数据（需 root 权限或驱动不支持）"

    return health


def check_all(devices: list = None) -> DiskHealthReport:
    """检测所有磁盘健康状态。"""
    report = DiskHealthReport()

    if devices is None:
        devices = []
        try:
            for entry in sorted(os.listdir("/sys/block")):
                if entry.startswith(("loop", "ram", "dm-", "sr", "fd")):
                    continue
                devices.append(entry)
        except OSError:
            pass

    for dev in devices:
        report.results.append(check_disk(dev))

    return report


def format_report(report: DiskHealthReport) -> str:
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
                    "device": r.device, "model": r.model,
                    "size_bytes": r.size_bytes, "health": r.health,
                    "smart_available": r.smart_available,
                    "detail": r.detail,
                }
                for r in report.results
            ],
        }, ensure_ascii=False, indent=2))
    else:
        report = check_all()
        print(format_report(report))
