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


def partition_features() -> None:
    """测试新特性：swap 分区、home 分离、btrfs 文件系统"""
    disks = hardware.detect()
    usable = [d for d in disks if d.usable()]
    if not usable:
        print("[3] ⚠ 无可用磁盘，跳过新特性测试")
        return
    disk = usable[0].name
    # wipe + swap
    p1 = partitioning.make_plan(disk, disks, layout="wipe", swap_size="4G")
    labels1 = [a.get("label") for a in p1.actions if a.get("label")]
    assert "root" in labels1 and "swap" in labels1, f"wipe+swap 缺少分区: {labels1}"
    assert "[SWAP]" in p1.mount_table.values(), "wipe+swap 缺少 SWAP 挂载点"
    print(f"[3] ✓ wipe + 4G swap → {len(p1.actions)} 动作 ({', '.join(labels1)})")

    # hbsplit + auto swap
    p2 = partitioning.make_plan(disk, disks, layout="hbsplit", home_pct=60, swap_size="auto")
    labels2 = [a.get("label") for a in p2.actions if a.get("label")]
    assert all(x in labels2 for x in ["root", "home", "swap"]), f"hbsplit+swap 缺分区: {labels2}"
    print(f"[4] ✓ hbsplit + auto swap → {len(p2.actions)} 动作 ({', '.join(labels2)})")

    # hbsplit no swap
    p3 = partitioning.make_plan(disk, disks, layout="hbsplit", home_pct=60, swap_size="0")
    labels3 = [a.get("label") for a in p3.actions if a.get("label")]
    assert "root" in labels3 and "home" in labels3, f"hbsplit no-swap 缺分区: {labels3}"
    assert "[SWAP]" not in p3.mount_table.values(), "hbsplit no-swap 不应有 SWAP"
    print(f"[5] ✓ hbsplit + no swap → root + home ({', '.join(labels3)})")

    # btrfs root fs
    p4 = partitioning.make_plan(disk, disks, layout="wipe", root_fs="btrfs")
    root_a = next(a for a in p4.actions if a.get("label") == "root")
    assert root_a["fs"] == "btrfs", f"root_fs 应为 btrfs, got {root_a['fs']}"
    print(f"[6] ✓ wipe + btrfs root_fs OK")


def wizard_flow() -> None:
    w = wizard.Wizard(target_disk="", allow_write=False)
    w._refresh()
    usable = w.usable_disks()
    if usable:
        w.target_disk = usable[0].name
    w.source_rootfs = "/yuchen/rootfs.img"
    # 推进到 INSTALL（共 STAGES 长度-1 步）
    assert w.stage == "WELCOME"
    for _ in range(len(wizard.STAGES) - 2):  # 从 WELCOME 走到 INSTALL
        w.next()
    print(f"[7] 向导推进到 {w.stage}（共 {len(wizard.STAGES)} 阶段）")
    ok = w.install()
    s = w.summary()
    print(f"[8] install() → {'成功' if ok else '失败'}; 阶段={s['stage']}")
    print(f"    目标={s['target_disk']} 布局={s['layout']} boot={s['boot_mode']} fs={s.get('root_fs')} swap={s.get('swap_size')}")
    for e in s["errors"]:
        print(f"    ✗ {e}")
    assert ok, "install() 应返回 True"
    assert s["stage"] == "DONE"


if __name__ == "__main__":
    detect_and_guard()
    partition_guard()
    partition_features()
    wizard_flow()
    print("\n=== 全部无头测试通过 ✓ ===")

