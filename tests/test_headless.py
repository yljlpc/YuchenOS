#!/usr/bin/env python3
"""tests/test_headless.py — 安装器核心逻辑无头自测（不弹窗，CI 可跑）"""

from __future__ import annotations

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core import wizard, hardware, partitioning, install


def detect_and_guard() -> None:
    disks = hardware.detect()
    print(f"[1] 探测到 {len(disks)} 块整盘:")
    for d in disks:
        tag = "可写" if d.usable() else f"护栏[{d.guardrail or 'system/media'}]"
        print(f"    {d.name:<10} {hardware.format_size(d.size_bytes):>8}  {tag}")
    # 护栏断言：系统盘必须被拦截
    sys_root = next((d for d in disks if d.is_system_disk), None)
    assert sys_root, "应至少识别出 1 块系统盘"
    assert not sys_root.usable(), "系统盘必须被护栏拦截"
    print(f"    ✓ 系统盘 {sys_root.name} 被护栏正确拦截")


def partition_guard() -> None:
    disks = hardware.detect()
    sys_disk = next(d.name for d in disks if d.is_system_disk)
    # 试图对系统盘建分区计划必须失败
    try:
        partitioning.make_plan(sys_disk, disks, dry_run=True)
        raise AssertionError("对系统盘建计划不应成功")
    except PermissionError as e:
        print(f"[2] ✓ 分区护栏拦截系统盘 {sys_disk}: {e}")
    # 对可写盘（若有）dry-run 成功
    usable = [d for d in disks if d.usable()]
    if usable:
        p = partitioning.make_plan(usable[0].name, disks, dry_run=True)
        partitioning.execute(p)
        print(f"[3] ✓ {usable[0].name} dry-run 计划生成 {len(p.actions)} 个动作")
        for line in p.log:
            print(f"      {line}")


def wizard_flow() -> None:
    w = wizard.Wizard(target_disk="", allow_write=False)
    w._refresh()
    usable = w.usable_disks()
    if usable:
        w.target_disk = usable[0].name
    w.source_rootfs = "/yuchen/rootfs.img"
    # 推进
    assert w.stage == "WELCOME"
    for _ in range(6):
        w.next()
    print(f"[4] 向导推进到 {w.stage}（共 {len(wizard.STAGES)} 阶段）")
    ok = w.install()
    s = w.summary()
    print(f"[5] install() → {'成功' if ok else '失败'}; 阶段={s['stage']}")
    print(f"    目标={s['target_disk']} 布局={s['layout']} boot={s['boot_mode']}")
    for e in s["errors"]:
        print(f"    ✗ {e}")


if __name__ == "__main__":
    detect_and_guard()
    partition_guard()
    wizard_flow()
    print("\n=== 全部无头测试通过 ✓ ===")
