#!/usr/bin/env python3
"""
tests/test_install.py — 安装计划生成单元测试
============================================

覆盖 build_plan / execute (dry-run) / report。
不涉及真实写盘，使用合成参数验证命令序列生成逻辑。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.install import InstallPlan, build_plan, execute, report


def _synthetic_rootfs(path: str = "/tmp/yuchenos-fake-rootfs") -> str:
    """创建一个最小的 fake rootfs 目录用于测试。"""
    os.makedirs(f"{path}/bin", exist_ok=True)
    os.makedirs(f"{path}/etc/default", exist_ok=True)
    # 写一个空的 grub config 以避免 lsm_preflight 找不到文件时的 warning
    with open(f"{path}/etc/default/grub", "w") as f:
        f.write('GRUB_CMDLINE_LINUX=""\n')
    return path


def test_build_plan_uefi_default():
    """UEFI 默认布局应生成 mkfs + rsync + grub-install 命令链。"""
    src = _synthetic_rootfs()
    try:
        plan = build_plan(
            target_root="/dev/sdb2", target_efi="/dev/sdb1",
            source_rootfs=src, boot_mode="uefi",
            dry_run=True, first_user="yuchen",
        )
        assert isinstance(plan, InstallPlan)
        assert plan.dry_run is True
        cmds = [c for c in plan.actions if not c.startswith("#")]
        assert len(cmds) > 0, "应有安装命令"
        # UEFI 模式应有 grub-install 带 --efi-directory
        grub_cmds = [c for c in cmds if "grub-install" in c]
        assert any("--efi-directory" in c for c in grub_cmds), \
            f"UEFI 模式 grub-install 应含 --efi-directory: {grub_cmds}"
        print(f"  UEFI 安装命令数={len(cmds)}")
        print("✓ test_build_plan_uefi_default passed")
    finally:
        import shutil
        shutil.rmtree(src, ignore_errors=True)


def test_build_plan_bios_mode():
    """BIOS/MBR 模式应生成对应的 grub-install 命令。"""
    src = _synthetic_rootfs()
    try:
        plan = build_plan(
            target_root="/dev/sdb2",
            source_rootfs=src, boot_mode="bios",
            dry_run=True,
        )
        cmds = [c for c in plan.actions if "grub-install" in c and not c.startswith("#")]
        assert any("--target=i386-pc" in c for c in cmds), \
            f"BIOS 模式应有 i386-pc grub-install: {cmds}"
        print("✓ test_build_plan_bios_mode passed")
    finally:
        import shutil
        shutil.rmtree(src, ignore_errors=True)


def test_build_plan_no_efi_for_bios():
    """BIOS 模式下不强制要求 EFI 分区。"""
    src = _synthetic_rootfs()
    try:
        plan = build_plan(
            target_root="/dev/sdb2",
            source_rootfs=src, boot_mode="bios",
            dry_run=True,
        )
        efi_cmds = [c for c in plan.actions if "mkfs.vfat" in c or "efi" in c.lower()]
        # BIOS 不应有 mkfs.vfat / EFI 相关命令（除非显式指定了 target_efi）
        assert not any("mkfs.vfat" in c for c in plan.actions), \
            f"BIOS 模式不应有 mkfs.vfat: {plan.actions}"
        print("✓ test_build_plan_no_efi_for_bios passed")
    finally:
        import shutil
        shutil.rmtree(src, ignore_errors=True)


def test_execute_dryrun_append_log():
    """execute(dry_run=True) 应将命令追加到 log。"""
    src = _synthetic_rootfs()
    try:
        plan = build_plan(
            target_root="/dev/sdb2", target_efi="/dev/sdb1",
            source_rootfs=src, dry_run=True,
        )
        result = execute(plan, allow_write=False)
        assert result.log, "dry-run 应在 log 中记录命令预览"
        assert any("DRY-RUN" in line for line in result.log), \
            f"log 应包含 DRY-RUN 标记: {result.log[:3]}"
        print("✓ test_execute_dryrun_append_log passed")
    finally:
        import shutil
        shutil.rmtree(src, ignore_errors=True)


def test_report_structure():
    """report() 应返回完整的安装摘要字典。"""
    plan = InstallPlan(
        target_root="/dev/sdb2", target_efi="/dev/sdb1",
        source_rootfs="", boot_mode="uefi",
        first_user="yuchen", dry_run=True, root_fs="ext4",
    )
    rep = report(plan)
    assert rep["ok"] is True
    assert rep["boot_mode"] == "uefi"
    assert rep["target_root"] == "/dev/sdb2"
    assert rep["first_user"] == "yuchen"
    assert rep["root_fs"] == "ext4"
    assert rep["next"] == "重启后将从目标磁盘引导 YuchenOS"
    print("✓ test_report_structure passed")


def test_abi_preflight_missing_rootfs():
    """abi_preflight 对无效路径应返回 ok=False。"""
    from core.install import abi_preflight
    pf = abi_preflight("/nonexistent/path_xyz_123")
    assert pf.ok is False
    assert "不存在" in pf.note or "不可读" in pf.note
    print("✓ test_abi_preflight_missing_rootfs passed")


def test_lsm_preflight_missing_grub():
    """lsm_preflight 在缺失 grub 配置时应安全降级为 ok=True。"""
    import tempfile

    from core.install import lsm_preflight
    with tempfile.TemporaryDirectory() as td:
        pf = lsm_preflight(td)  # 无 etc/default/grub
        assert pf.ok is True, "缺少 grub 配置时应安全降级"
    print("✓ test_lsm_preflight_missing_grub passed")


def test_install_plan_save_load():
    """InstallPlan.save/load 应正确持久化与恢复。"""
    import json
    import tempfile
    src = _synthetic_rootfs()
    try:
        plan = build_plan(
            target_root="/dev/sdc2", target_efi="/dev/sdc1",
            source_rootfs=src, boot_mode="uefi", dry_run=True,
            first_user="testuser", root_fs="btrfs",
        )
        with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
            path = f.name
        plan.save(path)
        with open(path) as f:
            data = json.load(f)
        assert data["target_root"] == "/dev/sdc2"
        assert data["root_fs"] == "btrfs"
        assert data["first_user"] == "testuser"
        assert data["dry_run"] is True
    finally:
        import shutil
        shutil.rmtree(src, ignore_errors=True)
        os.unlink(path)
    print("✓ test_install_plan_save_load passed")


def test_wizard_full_install_flow():
    """模拟完整向导流程：建盘 → 选盘 → 推进到 INSTALL → install()。"""
    from core.hardware import Disk
    from core.wizard import Wizard

    w = Wizard()
    # 注入可用盘
    w.disks = [
        Disk(name="sda", size_bytes=500*1024**3, is_system_disk=True),
        Disk(name="sdb", size_bytes=200*1024**3),
    ]
    w.target_disk = "sdb"

    # 走完全流程
    stages = ["LANGUAGE", "KEYMAP", "DISK", "MIRROR", "USER",
              "ADVANCED", "PERIPHERAL", "INSTALL"]
    for expected in stages:
        ok = w.validate()
        w.next()
        assert w.stage == expected, f"预期 {expected}, got {w.stage}"

    # INSTALL 阶段：需要 source_rootfs
    src = _synthetic_rootfs()
    try:
        w.source_rootfs = src
        ok = w.install()
        # dry-run 模式下 install() 应返回 True（计划生成成功）
        assert ok is True, f"install() 在 dry-run 下应返回 True, errors={w.errors}"
        assert w.stage == "DONE", f"install() 完成后 stage 应为 DONE, got {w.stage}"
        print("✓ test_wizard_full_install_flow passed")
    finally:
        import shutil
        shutil.rmtree(src, ignore_errors=True)


def main():
    print("=" * 60)
    print("YuchenOS Install Module Tests")
    print("=" * 60)
    tests = [
        test_build_plan_uefi_default,
        test_build_plan_bios_mode,
        test_build_plan_no_efi_for_bios,
        test_execute_dryrun_append_log,
        test_report_structure,
        test_abi_preflight_missing_rootfs,
        test_lsm_preflight_missing_grub,
        test_install_plan_save_load,
        test_wizard_full_install_flow,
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
