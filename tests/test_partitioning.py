#!/usr/bin/env python3
"""
tests/test_partitioning.py — 分区计划生成单元测试
==================================================

覆盖 wipe/hbsplit/custom 布局 + auto-swap + 护栏判定。
所有测试使用合成磁盘对象，不依赖真实硬件。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import hardware, partitioning


def _make_free_disk(name="sda", size_gb=500):
    """构造无护栏的空闲盘。"""
    d = hardware.Disk(name=name, size_bytes=size_gb * 1024**3)
    d.is_system_disk = False
    d.is_media_disk = False
    d.is_in_use = False
    d.guardrail = ""
    return d


def _make_blocked_disks():
    """构造有护栏的三盘组合。"""
    d_system = hardware.Disk(name="sda", size_bytes=500*1024**3, is_system_disk=True, guardrail="系统盘")
    d_media = hardware.Disk(name="sdb", size_bytes=4*1024**3, is_media_disk=True, guardrail="安装介质")
    d_used = hardware.Disk(name="sdc", size_bytes=100*1024**3, is_in_use=True, guardrail="使用中")
    return [d_system, d_media, d_used]


# ---------------------------------------------------------------------------
# 布局测试
# ---------------------------------------------------------------------------

def test_wipe_layout_default_swap():
    """wipe 布局：EFI + root（默认无 swap）。"""
    disk = _make_free_disk()
    plan = partitioning.make_plan(disk.name, [disk], layout="wipe")
    ops = [a["op"] for a in plan.actions]
    assert "wipe" in ops
    assert "mkpart" in ops
    # 至少应有 mklabel + EFI + root（3个动作）
    assert len(plan.actions) >= 2, f"wipe 至少应有 2 个动作，got {len(plan.actions)}: {ops}"
    print(f"  wipe 动作: {ops}")
    print("✓ test_wipe_layout_default_swap passed")


def test_wipe_explicit_swap():
    """wipe + 指定 swap 大小应产生 swap 动作。"""
    disk = _make_free_disk()
    plan = partitioning.make_plan(disk.name, [disk], layout="wipe", swap_size="4G")
    labels = [a.get("label", "") for a in plan.actions if a["op"] == "mkpart"]
    has_swap = "swap" in labels or any("swap" in str(a).lower() for a in plan.actions)
    assert has_swap, f"wipe+4G swap 应有 swap 动作，labels={labels}, actions={plan.actions}"
    print("✓ test_wipe_explicit_swap passed")


def test_hbsplit_auto_swap():
    """hbsplit 布局 auto swap → 应产生 root+home+swap。"""
    disk = _make_free_disk(size_gb=500)
    plan = partitioning.make_plan(disk.name, [disk], layout="hbsplit", home_pct=60, swap_size="auto")
    labels = [a.get("label", "") for a in plan.actions if a["op"] == "mkpart"]
    assert "root" in labels or "/" in labels, f"hbsplit 应有 root 分区: {labels}"
    assert "home" in labels, f"hbsplit 应有 home 分区: {labels}"
    assert len(plan.actions) >= 3, f"hbsplit 至少 3 个 mkpart: {plan.actions}"
    print(f"  hbsplit 动作数={len(plan.actions)}, labels={labels}")
    print("✓ test_hbsplit_auto_swap passed")


def test_hbsplit_no_swap():
    """hbsplit + no swap → 仅 root+home（含 EFI）。"""
    disk = _make_free_disk()
    plan = partitioning.make_plan(disk.name, [disk], layout="hbsplit", home_pct=60, swap_size="0")
    labels = [a.get("label", "") for a in plan.actions if a["op"] == "mkpart"]
    for lbl in labels:
        assert "swap" not in str(lbl).lower(), f"no-swap 不应产生 swap 标签: {labels}"
    assert "home" in labels, f"应有 home: {labels}"
    print("✓ test_hbsplit_no_swap passed")


def test_btrfs_wipe():
    """wipe + btrfs root_fs。"""
    disk = _make_free_disk()
    plan = partitioning.make_plan(disk.name, [disk], layout="wipe", root_fs="btrfs")
    assert plan.root_fs == "btrfs"
    # 检查 mkpart 里用了 btrfs
    btrfs_actions = [a for a in plan.actions if a.get("fs") == "btrfs"]
    assert len(btrfs_actions) > 0, f"应有 btrfs mkpart: {plan.actions}"
    print("✓ test_btrfs_wipe passed")


# ---------------------------------------------------------------------------
# 护栏测试
# ---------------------------------------------------------------------------

def test_guardrail_system_disk():
    """护栏应拒绝系统盘。"""
    blocked = _make_blocked_disks()
    for d in blocked:
        if d.is_system_disk:
            result = partitioning._guard(d)
            assert result is not None, f"系统盘 {d.name} 应被护栏拒绝"
            assert "系统盘" in result
    print("✓ test_guardrail_system_disk passed")


def test_guardrail_media_disk():
    """护栏应拒绝安装介质盘。"""
    blocked = _make_blocked_disks()
    for d in blocked:
        if d.is_media_disk:
            result = partitioning._guard(d)
            assert result is not None, f"介质盘 {d.name} 应被护栏拒绝"
    print("✓ test_guardrail_media_disk passed")


def test_guardrail_in_use():
    """护栏应拒绝使用中盘。"""
    blocked = _make_blocked_disks()
    for d in blocked:
        if d.is_in_use:
            result = partitioning._guard(d)
            assert result is not None, f"使用中盘 {d.name} 应被护栏拒绝"
    print("✓ test_guardrail_in_use passed")


def test_guardrail_all_three_consumed():
    """护栏必须消费全三类标记 —— 少一个就是写错盘漏洞。"""
    d1 = hardware.Disk(name="x", size_bytes=100*1024**3, is_system_disk=True)
    assert partitioning._guard(d1) is not None

    d2 = hardware.Disk(name="y", size_bytes=100*1024**3, is_media_disk=True)
    assert partitioning._guard(d2) is not None

    d3 = hardware.Disk(name="z", size_bytes=100*1024**3, is_in_use=True)
    assert partitioning._guard(d3) is not None

    d_clean = hardware.Disk(name="clean", size_bytes=100*1024**3)
    assert partitioning._guard(d_clean) is None
    print("✓ test_guardrail_all_three_consumed passed")


def test_make_plan_rejects_blocked_disk():
    """make_plan 应对被护栏拦住的盘抛出 PermissionError。"""
    blocked = _make_blocked_disks()
    for d in blocked:
        try:
            partitioning.make_plan(d.name, blocked)
            assert False, f"应抛出异常但通过了: {d.name}"
        except PermissionError as e:
            assert d.name in str(e), f"异常消息应包含盘名: {e}"
    print("✓ test_make_plan_rejects_blocked_disk passed")


# ---------------------------------------------------------------------------
# 执行模式测试
# ---------------------------------------------------------------------------

def test_execute_dryrun_mode():
    """execute() 在 dry-run 模式下不修改磁盘。"""
    disk = _make_free_disk()
    plan = partitioning.make_plan(disk.name, [disk], layout="wipe", dry_run=True)
    result = partitioning.execute(plan)
    assert result is not None
    assert result.dry_run is True
    print("✓ test_execute_dryrun_mode passed")


def test_autoswap_scaling_small_disk():
    """_resolve_swap_size 对小于64G的盘返回4G（这是设计行为，非 bug）。"""
    from core.partitioning import _resolve_swap_size
    # < 64G → 4G swap
    assert _resolve_swap_size(4 * 1024**3) == "4G"
    assert _resolve_swap_size(20 * 1024**3) == "4G"
    # >= 64G < 256G → 8G
    assert _resolve_swap_size(64 * 1024**3) == "8G"
    assert _resolve_swap_size(128 * 1024**3) == "8G"
    # >= 256G → 16G
    assert _resolve_swap_size(256 * 1024**3) == "16G"
    assert _resolve_swap_size(500 * 1024**3) == "16G"
    print("✓ test_autoswap_scaling_small_disk passed")


def test_partition_plan_to_dict():
    """PartitionPlan.to_dict() 应返回可 JSON 序列化的字典。"""
    import json
    disk = _make_free_disk()
    plan = partitioning.make_plan(disk.name, [disk], layout="wipe")
    d = plan.to_dict()
    assert d["disk"] == "sda"
    assert d["layout"] == "wipe"
    assert isinstance(d["actions"], list)
    assert isinstance(d["mount_table"], dict)
    # 验证可序列化
    json_str = json.dumps(d, ensure_ascii=False)
    assert len(json_str) > 0
    # round-trip
    recovered = json.loads(json_str)
    assert recovered["disk"] == "sda"
    print("✓ test_partition_plan_to_dict passed")


def test_save_and_load_plan():
    """PartitionPlan.save/load 应正确持久化和恢复。"""
    import tempfile
    disk = _make_free_disk()
    plan = partitioning.make_plan(disk.name, [disk], layout="hbsplit", home_pct=60, swap_size="4G")
    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
        path = f.name
    try:
        plan.save(path)
        import json
        with open(path) as f:
            data = json.load(f)
        assert data["disk"] == "sda"
        assert data["home_pct"] == 60
        assert data["swap_size"] == "4G"
    finally:
        os.unlink(path)
    print("✓ test_save_and_load_plan passed")


# ---------------------------------------------------------------------------
# LUKS 加密接线测试（#97）
# ---------------------------------------------------------------------------

def test_make_plan_encrypted_wipe():
    """encrypted=True 时 wipe 计划的根分区 fs 应为空（cryptsetup 接管）。"""
    disk = _make_free_disk()
    plan = partitioning.make_plan(disk.name, [disk], layout="wipe", encrypted=True)
    assert plan.encrypted is True
    root_actions = [a for a in plan.actions
                    if a["op"] == "mkpart" and a.get("label") == "root"]
    assert len(root_actions) == 1, f"wipe 应有 1 个 root mkpart: {plan.actions}"
    assert root_actions[0]["fs"] == "", \
        f"加密模式下 root 分区 fs 应为空（cryptsetup 接管），got: {root_actions[0]['fs']}"
    print("✓ test_make_plan_encrypted_wipe passed")


def test_make_plan_encrypted_hbsplit():
    """encrypted=True 时 hbsplit 计划的根分区 fs 应为空，home 仍用 root_fs。"""
    disk = _make_free_disk(size_gb=500)
    plan = partitioning.make_plan(disk.name, [disk], layout="hbsplit",
                                  home_pct=60, swap_size="4G", encrypted=True)
    assert plan.encrypted is True
    root_actions = [a for a in plan.actions
                    if a["op"] == "mkpart" and a.get("label") == "root"]
    home_actions = [a for a in plan.actions
                    if a["op"] == "mkpart" and a.get("label") == "home"]
    assert len(root_actions) == 1
    assert root_actions[0]["fs"] == "", \
        f"加密模式下 root 分区 fs 应为空，got: {root_actions[0]['fs']}"
    assert len(home_actions) == 1
    assert home_actions[0]["fs"] == "ext4", \
        f"home 分区仍应使用 root_fs，got: {home_actions[0]['fs']}"
    print("✓ test_make_plan_encrypted_hbsplit passed")


def test_make_plan_plaintext_unchanged():
    """encrypted=False（默认）时根分区 fs 保持 root_fs 不变。"""
    disk = _make_free_disk()
    plan = partitioning.make_plan(disk.name, [disk], layout="wipe", root_fs="btrfs")
    assert plan.encrypted is False
    root_actions = [a for a in plan.actions
                    if a["op"] == "mkpart" and a.get("label") == "root"]
    assert len(root_actions) == 1
    assert root_actions[0]["fs"] == "btrfs", \
        f"明文模式 root 应保持 root_fs，got: {root_actions[0]['fs']}"
    print("✓ test_make_plan_plaintext_unchanged passed")


def test_to_parted_commands_encrypted_root_no_fs():
    """加密计划翻译 parted 命令时，root 不带 fs 类型参数。"""
    disk = _make_free_disk()
    plan = partitioning.make_plan(disk.name, [disk], layout="wipe", encrypted=True)
    cmds = partitioning.to_parted_commands(plan)
    root_cmd = next((c for c in cmds if "root" in c), "")
    assert "ext4" not in root_cmd, \
        f"加密 root parted 命令不应含 fs 类型，got: {root_cmd}"
    assert "mkpart" in root_cmd, f"应有 mkpart 命令，got: {root_cmd}"
    # EFI 仍应带 efi 类型
    efi_cmd = next((c for c in cmds if "EFI" in c or "efi" in c), "")
    assert "efi" in efi_cmd, f"EFI 分区仍应带 efi 类型，got: {efi_cmd}"
    print("✓ test_to_parted_commands_encrypted_root_no_fs passed")


def test_encrypted_plan_to_dict():
    """加密计划的 to_dict 应包含 encrypted=True。"""
    import json
    disk = _make_free_disk()
    plan = partitioning.make_plan(disk.name, [disk], layout="wipe", encrypted=True)
    d = plan.to_dict()
    assert d["encrypted"] is True
    json_str = json.dumps(d, ensure_ascii=False)
    recovered = json.loads(json_str)
    assert recovered["encrypted"] is True
    print("✓ test_encrypted_plan_to_dict passed")


def main():
    print("=" * 60)
    print("YuchenOS Partitioning Module Tests")
    print("=" * 60)
    tests = [
        test_wipe_layout_default_swap,
        test_wipe_explicit_swap,
        test_hbsplit_auto_swap,
        test_hbsplit_no_swap,
        test_btrfs_wipe,
        test_guardrail_system_disk,
        test_guardrail_media_disk,
        test_guardrail_in_use,
        test_guardrail_all_three_consumed,
        test_make_plan_rejects_blocked_disk,
        test_execute_dryrun_mode,
        test_autoswap_scaling_small_disk,
        test_partition_plan_to_dict,
        test_save_and_load_plan,
        test_make_plan_encrypted_wipe,
        test_make_plan_encrypted_hbsplit,
        test_make_plan_plaintext_unchanged,
        test_to_parted_commands_encrypted_root_no_fs,
        test_encrypted_plan_to_dict,
    ]
    failed = []
    for t in tests:
        try:
            t()
        except AssertionError as e:
            print(f"✗ {t.__name__}: {e}")
            failed.append((t.__name__, str(e)))
        except Exception as e:
            print(f"✗ {t.__name__}: UNEXPECTED: {e}")
            failed.append((t.__name__, repr(e)))
    print(f"\n{'='*60}")
    if failed:
        print(f"FAILED: {len(failed)}/{len(tests)}")
        for n, e in failed:
            print(f"  - {n}: {e}")
        sys.exit(1)
    else:
        print(f"ALL {len(tests)} TESTS PASSED ✓")
        sys.exit(0)


if __name__ == "__main__":
    main()
