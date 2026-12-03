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
import os
import sys

from core import (
    colddata,
    hardware,
    irqdiag,
    iso_packcheck,
    modaliascheck,
    peripheral,
    shirudo,
    vuln_guard,
    wizard,
)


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
    ap.add_argument("--driver-check", action="store_true",
                    help="配合 --peripherals：追问每个 USB 设备「驱动能否被 udev 自动加载」"
                         "（MODALIAS→alias→.ko→blacklist→udev 链路）")
    ap.add_argument("--moddir", default="/lib/modules",
                    help="驱动自动加载检查用的 /lib/modules 根目录（合成测试可指向别处）")
    ap.add_argument("--cold-data", action="store_true",
                    help="只做 rootfs 冷数据体检（又大 + 很久没碰，agedu 风格，只读不删）并输出后退出")
    ap.add_argument("--cold-root", default="",
                    help="配合 --cold-data：要扫的 rootfs / 目录")
    ap.add_argument("--cold-days", type=int, default=90,
                    help="冷数据：最后活跃超过 N 天（配合 --cold-data，默认 90）")
    ap.add_argument("--cold-size-mb", type=float, default=1.0,
                    help="冷数据：最小尺寸门槛 MB（配合 --cold-data，默认 1）")
    ap.add_argument("--irq-diag", action="store_true",
                    help="只做中断系统体检（/proc/interrupts 解析 + 健康度判定，零依赖）后退出")
    ap.add_argument("--irq-path", default="/proc/interrupts",
                    help="配合 --irq-diag：/proc/interrupts 路径（合成测试可指向别处）")
    ap.add_argument("--shirudo", action="store_true",
                    help="只做 Shirudo 就绪度体检（TPM/eBPF/工具/initrd guard，零依赖）后退出")
    ap.add_argument("--shirudo-rootfs", default="",
                    help="配合 --shirudo：要检查的 rootfs 目录（空=检查当前运行系统）")
    ap.add_argument("--iso-packcheck", action="store_true",
                    help="只做 ISO 打包侧预检（xorriso 前估算载荷声明大小 vs 介质容量）后退出")
    ap.add_argument("--vuln-check", action="store_true",
                    help="只做内核安全漏洞防护体检（CVE-2026-98232 USB2Shell 等）后退出")
    ap.add_argument("--pack-tree", default="",
                    help="配合 --iso-packcheck：ISO 目录树根目录（xorriso 的输入树）")
    ap.add_argument("--pack-media", default="",
                    help="配合 --iso-packcheck：介质容量，可传字节数或档位名（rc4_limit/iso4g/iso2g/boot8m）")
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
        # 驱动自动加载链路追问（--driver-check）：
        # 现有 peripheral 只回答「协议内核认不认得」，这里补上另一半 ——
        # 「认得之后驱动模块到底能不能被 udev 自动加载起来」。
        if args.driver_check:
            blocking = False
            for a in advices:
                dev = a.device
                ic = f"{dev.interface_classes[0]:02X}" if dev.interface_classes else "*"
                malias = modaliascheck.usb_modalias(dev.vid, dev.pid, ic=ic)
                rep = modaliascheck.check(malias, moddir=args.moddir)
                if rep.verdict in ("MODULE_MISSING", "NO_ALIAS_MATCH", "BLACKLISTED"):
                    blocking = True
                if args.json:
                    print(json.dumps({
                        "vid_pid": dev.vid_pid,
                        "modalias": malias,
                        "verdict": rep.verdict,
                        "matches": [m.module for m in rep.matches],
                        "blacklisted": rep.blacklisted,
                        "findings": rep.findings,
                    }, ensure_ascii=False))
                else:
                    print(modaliascheck.format_report(rep))
            # 驱动缺失/被拉黑（非 built-in）时返回非 0，提示装完设备起不来
            return 1 if (any(a.risk == "high" for a in advices) or blocking) else 0
        # 有 high 风险设备时返回非 0，便于 CI 发现问题
        return 1 if any(a.risk == "high" for a in advices) else 0

    # rootfs 冷数据体检（独立模式：只读不删，输出候选清单后退出）
    # 纪律：清理逻辑是「又大 + 很久没人碰」，不是「大就删」。
    # 受保护系统目录（boot/etc/modules/firmware）命中时只提示、不推荐删。
    if args.cold_data:
        target = args.cold_root or args.rootfs or "/"
        if not os.path.isdir(target):
            print(f"冷数据体检目标目录不存在：{target}", file=sys.stderr)
            return 2
        rep = colddata.scan(target, threshold_days=args.cold_days,
                            min_size_bytes=int(args.cold_size_mb * 1024 * 1024))
        if args.json:
            out = rep.to_dict()
            out["candidates"] = [c.to_dict()
                                 for c in colddata.top_candidates(rep)]
            print(json.dumps(out, ensure_ascii=False, indent=2))
        else:
            print(colddata.format_report(rep))
        # 冷数据体检是"只读建议"，不因有候选而返回非 0 —— 它不阻断安装
        return 0

    # 中断系统体检（独立模式：零依赖，只读 /proc/interrupts，输出健康度后退出）
    if args.irq_diag:
        rep = irqdiag.diagnose(path=args.irq_path)
        if args.json:
            print(json.dumps(rep.to_dict(), ensure_ascii=False, indent=2))
        else:
            print(irqdiag.format_report(rep))
        # 中断体检是"诊断建议"，不因 DEGRADED 而返回非 0 —— 它不阻断安装
        return 0

    # Shirudo 就绪度体检（独立模式：零依赖，如实告知"这台能否启用 + 缺哪条"）
    # 纪律（评估文档）：不承诺"装完即受 shirudo 保护"，只把就绪度变成可判定项。
    # 与 --cold-data / --irq-diag 同级 —— 体检本身成功即返回 0，不阻断安装。
    if args.shirudo:
        probe = shirudo.probe_real(rootfs=args.shirudo_rootfs or args.rootfs)
        rep = shirudo.assess(probe)
        if args.json:
            out = rep.to_dict()
            out["probe"] = probe.to_dict() if probe else None
            print(json.dumps(out, ensure_ascii=False, indent=2))
        else:
            print(shirudo.format_report(rep))
        return 0

    # ISO 打包侧预检（独立模式：xorriso 打 ISO 之前，先算载荷声明大小 vs 介质容量）
    # 把 7.4.0-rc4「rootfs 声明长度超介质 88.3 MiB」的缺陷从 regress 事后校验
    # 前移到打包前 —— 超了就提前 FAIL，别等打完发现会被截断。
    if args.iso_packcheck:
        if not args.pack_tree:
            print("--iso-packcheck 需要 --pack-tree <ISO 目录树>", file=sys.stderr)
            return 2
        # 介质容量：档位名 → 字节；否则按字节解析
        presets = iso_packcheck.MEDIA_PRESETS
        media = args.pack_media
        if media in presets:
            media = presets[media]
        else:
            try:
                media = int(media)
            except (ValueError, TypeError):
                print(f"--pack-media 需为档位名（{sorted(presets)}）或字节数",
                      file=sys.stderr)
                return 2
        rep = iso_packcheck.check(args.pack_tree, media)
        if args.json:
            print(json.dumps(rep.to_dict(), ensure_ascii=False, indent=2))
        else:
            print(iso_packcheck.format_report(rep))
        # 超容量 = 打包后会被截断 → 返回非 0（与 --peripherals 的 high 风险一致）
        return 0 if rep.verdict == "OK" else (1 if rep.is_over else 2)

    # 内核安全漏洞防护体检（独立模式：检查 CVE-2026-98232 等已知漏洞）
    if args.vuln_check:
        rep = vuln_guard.assess()
        if args.json:
            print(json.dumps({
                "cve": rep.cve_id,
                "kernel": rep.kernel_version,
                "verdict": rep.overall_verdict,
                "severity": rep.severity,
                "findings": [
                    {"check": f.check_name, "verdict": f.verdict, "evidence": f.evidence}
                    for f in rep.findings
                ],
            }, ensure_ascii=False, indent=2))
        else:
            print(vuln_guard.format_report(rep))
        return 0 if rep.overall_verdict in ("CLEAN", "MITIGATED") else 1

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
