#!/usr/bin/env python3
"""tests/test_headless.py — 安装器核心逻辑无头自测（不弹窗，CI 可跑）"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core import hardware, partitioning, wizard


def _writable_test_disks() -> list:
    """构造一块合成可写盘（无护栏），供分区规划/向导流程测试。

    真实环境 3 块盘均被护栏拦截（本机无空闲目标盘），这是正确行为。
    为验证分区/安装规划逻辑，注入一块合成可写盘 sdz。
    """
    d = hardware.Disk(name="sdz", size_bytes=465 * 1024 ** 3)
    d.partitions = []
    return [d]


def _guarded_test_disks() -> list:
    """构造三块「应被护栏拦截」的合成盘，覆盖全部三类拦截原因。

    用合成盘而不是真实硬件来验证护栏，理由有二：
      1. 护栏逻辑必须与运行环境的硬件形态解耦 —— 容器 / overlay 根 /
         特殊虚拟化下可能根本识别不出系统盘，用硬件做断言会误报失败；
      2. 合成盘能稳定覆盖三类原因，尤其是 is_in_use（使用中的盘），
         这类在真实机器上很难稳定复现。
    """
    out = []
    for name, attr, why in (
        ("sdg", "is_system_disk", "系统盘"),
        ("sdh", "is_media_disk", "安装介质"),
        ("sdi", "is_in_use", "使用中的盘"),
    ):
        d = hardware.Disk(name=name, size_bytes=465 * 1024 ** 3)
        setattr(d, attr, True)
        d.guardrail = f"{why}（合成），禁止写入"
        d.partitions = []
        out.append(d)
    return out


def detect_and_guard() -> None:
    disks = hardware.detect()
    print(f"[1] 探测到 {len(disks)} 块整盘:")
    for d in disks:
        tag = "可写" if d.usable() else f"护栏[{d.guardrail or 'system/media'}]"
        print(f"    {d.name:<10} {hardware.format_size(d.size_bytes):>8}  {tag}")
    # 护栏断言：系统盘必须被拦截
    sys_root = next((d for d in disks if d.is_system_disk), None)
    if sys_root is None:
        # 容器 / overlay 根 / 特殊虚拟化下可能没有可识别的系统盘。
        # 此时不能用硬件形态做断言，但必须显式说明 —— 不能静默跳过。
        print("    ! 当前环境未探测到系统盘（容器 / overlay 根 / 特殊虚拟化），"
              "硬件侧断言跳过；三类护栏由 [2] 的合成盘覆盖")
    else:
        assert not sys_root.usable(), "系统盘必须被护栏拦截"
        print(f"    ✓ 系统盘 {sys_root.name} 被护栏正确拦截")
    # 新增：介质/in-use 护栏也必须生效（Ventoy 数据盘、带挂载的盘都拦截）
    for d in disks:
        if d.is_media_disk or d.is_in_use:
            assert not d.usable(), f"{d.name} 被护栏标记却仍判定可写"
            print(f"    ✓ {d.name} 被护栏正确拦截（{d.guardrail}）")


def partition_guard() -> None:
    # ① 合成盘：对三类护栏目标建计划必须全部失败（不依赖真实硬件）
    guarded = _guarded_test_disks()
    pool = guarded + _writable_test_disks()
    for d in guarded:
        try:
            partitioning.make_plan(d.name, pool, dry_run=True)
            raise AssertionError(f"对 {d.guardrail} 建计划不应成功")
        except PermissionError as e:
            print(f"[2] ✓ 护栏拦截 {d.name}（{d.guardrail}）：{e}")

    # ② 真实硬件：若存在系统盘，同样必须被拦截
    disks = hardware.detect()
    sys_disk = next((d.name for d in disks if d.is_system_disk), None)
    if sys_disk:
        try:
            partitioning.make_plan(sys_disk, disks, dry_run=True)
            raise AssertionError("对系统盘建计划不应成功")
        except PermissionError as e:
            print(f"[2a] ✓ 分区护栏拦截真实系统盘 {sys_disk}: {e}")
    else:
        print("[2a] ! 无真实系统盘可测（三类护栏已由合成盘覆盖）")

    # ③ 对可写盘 dry-run 成功（用合成可写盘，避免依赖真实硬件）
    p = partitioning.make_plan("sdz", pool, dry_run=True)
    partitioning.execute(p)
    print(f"[3] ✓ sdz dry-run 计划生成 {len(p.actions)} 个动作")
    for line in p.log:
        print(f"      {line}")

    # 回归：预览模式必须产出 parted 命令预览
    #   历史缺陷：护栏复检排在预览分支之前，目标盘探测不到时提前 return，
    #   导致「先预览再写入」的流程在 live ISO / 合成盘环境下拿不到任何命令。
    assert any("mklabel" in line for line in p.log), "dry-run 应输出 parted 命令预览"
    print("[3a] ✓ dry-run 预览未被护栏提前阻断")

    # 回归：真写模式护栏强度不得因此放松
    p_write = partitioning.make_plan("sdz", pool, dry_run=False)
    partitioning.execute(p_write, allow_write=True)
    assert any("护栏拦截" in line or "不存在" in line for line in p_write.log), \
        "真写模式必须仍被护栏拦截"
    assert not any("mklabel" in line for line in p_write.log), "真写模式被拦截时不应执行命令"
    print("[3b] ✓ 真写模式仍被护栏硬拦截（未被放松）")


def partition_features() -> None:
    """测试新特性：swap 分区、home 分离、btrfs 文件系统（用合成可写盘 sdz）。"""
    disks = _writable_test_disks()
    disk = "sdz"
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
    print("[6] ✓ wipe + btrfs root_fs OK")


def wizard_flow() -> None:
    w = wizard.Wizard(target_disk="", allow_write=False)
    w._refresh()
    # 注入合成可写盘做流程验证（真实盘均被护栏拦截，属正确行为）
    w.disks = w.disks + _writable_test_disks()
    w.target_disk = "sdz"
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
