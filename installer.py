#!/usr/bin/env python3
"""
YuchenOS 图形安装器 — CLI / 无头驱动
====================================
供两种用途：
  1. 无头自测：驱动 core 状态机走完全流程，输出 JSON 摘要（CI 可用）
  2. 人工命令行安装：-w 真写（有设备节点的目标机）

用法示例：
  # 无头：探测硬件 + dry-run 走完全流程
  python3 installer.py --disk sdb --dry-run

  # 真机（需设备节点 + 已确认目标盘）：
  python3 installer.py --disk sdb --rootfs /path/rootfs --allow-write
"""

from __future__ import annotations

import argparse
import json
import sys

from core import hardware, wizard, peripheral


def main() -> int:
    ap = argparse.ArgumentParser(description="YuchenOS installer (headless / CLI)")
    ap.add_argument("--disk", default="", help="目标整盘名, 如 sdb / nvme1n1")
    ap.add_argument("--layout", default="wipe", choices=["wipe", "custom"])
    ap.add_argument("--boot", default="uefi", choices=["uefi", "bios"])
    ap.add_argument("--rootfs", default="", help="rootfs 源目录/镜像")
    ap.add_argument("--user", default="yuchen", help="首个用户名")
    ap.add_argument("--allow-write", action="store_true",
                    help="真正写盘（默认 dry-run 只预览）")
    ap.add_argument("--json", action="store_true", help="输出 JSON 摘要")
    ap.add_argument("--peripherals", action="store_true",
                    help="只做外设兼容性体检并输出报告后退出")
    args = ap.parse_args()

    # 外设兼容性体检（独立模式：只体检，不走安装流程）
    if args.peripherals:
        advices = peripheral.scan()
        if args.json:
            print(json.dumps([
                {
                    "vid_pid": a.device.vid_pid,
                    "name": a.device.display_name,
                    "interface_classes": a.device.interface_classes,
                    "risk": a.risk,
                    "status": a.status_text,
                    "title": a.title,
                    "actions": a.actions,
                    "warnings": a.warnings,
                } for a in advices
            ], ensure_ascii=False, indent=2))
        else:
            print(peripheral.format_report(advices))
        # 有 high 风险设备时返回非 0，便于 CI 发现问题
        return 1 if any(a.risk == "high" for a in advices) else 0

    w = wizard.Wizard(
        target_disk=args.disk, disk_layout=args.layout,
        boot_mode=args.boot, source_rootfs=args.rootfs,
        first_user=args.user, allow_write=args.allow_write,
    )

    # 走向导
    w._refresh()
    print("=== 可用磁盘（通过护栏）===")
    for d in w.usable_disks():
        print(f"  ✓ {d.name:<10} {hardware.format_size(d.size_bytes):>8}  "
              f"{d.removable_reason}")
    print("=== 护栏拦截的磁盘 ===")
    for d in w.disks:
        if not d.usable():
            print(f"  ✗ {d.name:<10} {d.guardrail}")

    # 推进到 INSTALL 并执行
    w.validate()
    if args.disk:
        ok = w.install()
        s = w.summary()
        if args.json:
            print(json.dumps(s, ensure_ascii=False, indent=2))
        else:
            print("\n=== 安装摘要 ===")
            for k, v in s.items():
                if k in ("errors", "partition_log"):
                    print(f"  {k}:")
                    for line in (v or []):
                        print(f"    {line}")
                else:
                    print(f"  {k}: {v}")
        print(f"\n== {'✓ 成功' if ok else '✗ 失败'} ==")
        return 0 if ok else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
