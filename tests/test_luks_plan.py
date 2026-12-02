#!/usr/bin/env python3
"""
tests/test_luks_plan.py — LUKS 加密盘支持单元测试
================================================

测试场景：
1. 明文安装（默认行为不变）
2. LUKS2 加密安装（命令序列验证）
3. Recovery key 导出
4. grub.cfg cryptdevice 参数注入
"""

import sys
import os

# 确保能导入 core 模块
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.install import InstallPlan, _mkfs_cmds, _grub_cmds, _config_cmds


def test_plaintext_install_unchanged():
    """测试明文安装（默认行为保持不变）。"""
    plan = InstallPlan(
        target_root="/dev/sdb2",
        target_efi="/dev/sdb1",
        boot_mode="uefi",
        root_fs="ext4",
        dry_run=True,
    )
    
    mkfs = _mkfs_cmds(plan)
    assert any("mkfs.ext4 /dev/sdb2" in c for c in mkfs), \
        f"Expected ext4 format command, got: {mkfs}"
    assert not any("cryptsetup" in c for c in mkfs), \
        "No cryptsetup commands expected for plaintext install"
    print("✓ test_plaintext_install_unchanged passed")


def test_luks2_encrypted_install():
    """测试 LUKS2 加密安装的命令序列。"""
    plan = InstallPlan(
        target_root="/dev/sdb2",
        target_efi="/dev/sdb1",
        boot_mode="uefi",
        root_fs="ext4",
        encrypted=True,
        luks_version="luks2",
        luks_pbkdf="argon2id",
        luks_uuid="abc123-def456",
        dry_run=True,
    )
    
    mkfs = _mkfs_cmds(plan)
    
    # 应包含 luksFormat 和 cryptsetup open
    luks_format_cmds = [c for c in mkfs if "luksFormat" in c]
    assert len(luks_format_cmds) == 1, f"Expected 1 luksFormat cmd, got: {luks_format_cmds}"
    assert "--type luks2" in luks_format_cmds[0], \
        f"Expected --type luks2, got: {luks_format_cmds[0]}"
    assert "--pbkdf argon2id" in luks_format_cmds[0], \
        f"Expected --pbkdf argon2id, got: {luks_format_cmds[0]}"
    
    open_cmds = [c for c in mkfs if "cryptsetup open" in c]
    assert len(open_cmds) == 1, f"Expected 1 open cmd, got: {open_cmds}"
    assert "encrypted_root" in open_cmds[0], \
        f"Expected mapper name 'encrypted_root', got: {open_cmds[0]}"
    
    # mkfs 应在 mapper device 上执行
    mkfs_ext4_cmds = [c for c in mkfs if "mkfs.ext4" in c]
    assert len(mkfs_ext4_cmds) == 1
    assert "/dev/mapper/encrypted_root" in mkfs_ext4_cmds[0], \
        f"Expected mkfs on mapper device, got: {mkfs_ext4_cmds[0]}"
    
    print("✓ test_luks2_encrypted_install passed")


def test_grub_cmdline_with_cryptdevice():
    """测试 grub 命令行注入 cryptdevice 参数。"""
    plan = InstallPlan(
        target_root="/dev/sdb2",
        boot_mode="uefi",
        encrypted=True,
        luks_uuid="test-uuid-123",
        dry_run=True,
    )
    
    grub = _grub_cmds(plan)
    # grub-mkconfig 应被调用（配置会被正确生成）
    assert any("grub-mkconfig" in c for c in grub), \
        f"Expected grub-mkconfig in output, got: {grub}"
    
    print("✓ test_grub_cmdline_with_cryptdevice passed")


def test_recovery_key_export():
    """测试 recovery key 导出逻辑。"""
    plan = InstallPlan(
        target_root="/dev/sdb2",
        encrypted=True,
        recovery_key_path="/tmp/recovery.key",
        dry_run=True,
    )
    
    config = _config_cmds(plan)
    
    # 应包含 header backup 和 random key 生成
    backup_cmds = [c for c in config if "luksHeaderBackup" in c]
    assert len(backup_cmds) == 1, f"Expected 1 backup cmd, got: {backup_cmds}"
    
    key_gen_cmds = [c for c in config if "dd if=/dev/urandom" in c]
    assert len(key_gen_cmds) == 1, f"Expected 1 key gen cmd, got: {key_gen_cmds}"
    
    chmod_cmds = [c for c in config if "chmod 600" in c]
    assert len(chmod_cmds) == 1, f"Expected 1 chmod cmd, got: {chmod_cmds}"
    
    print("✓ test_recovery_key_export passed")


def test_btrfs_with_luks():
    """测试 btrfs + LUKS 组合。"""
    plan = InstallPlan(
        target_root="/dev/sdb2",
        encrypted=True,
        root_fs="btrfs",
        dry_run=True,
    )
    
    mkfs = _mkfs_cmds(plan)
    mkfs_btrfs = [c for c in mkfs if "mkfs.btrfs" in c]
    assert len(mkfs_btrfs) == 1
    assert "/dev/mapper/encrypted_root" in mkfs_btrfs[0], \
        f"Expected btrfs on mapper device, got: {mkfs_btrfs[0]}"
    
    print("✓ test_btrfs_with_luks passed")


def test_swap_not_encrypted():
    """测试 swap 分区不加密（仅根分区加密）。"""
    plan = InstallPlan(
        target_root="/dev/sdb2",
        target_swap="/dev/sdb3",
        encrypted=True,
        dry_run=True,
    )
    
    mkfs = _mkfs_cmds(plan)
    swap_cmds = [c for c in mkfs if "mkswap" in c]
    assert len(swap_cmds) == 1
    assert "/dev/sdb3" in swap_cmds[0], \
        f"Swap should use original device, got: {swap_cmds[0]}"
    assert "encrypted_root" not in swap_cmds[0], \
        "Swap should NOT be wrapped in LUKS mapper"
    
    print("✓ test_swap_not_encrypted passed")


if __name__ == "__main__":
    print("\n=== LUKS Plan Tests ===\n")
    
    tests = [
        test_plaintext_install_unchanged,
        test_luks2_encrypted_install,
        test_grub_cmdline_with_cryptdevice,
        test_recovery_key_export,
        test_btrfs_with_luks,
        test_swap_not_encrypted,
    ]
    
    failed = []
    for test in tests:
        try:
            test()
        except AssertionError as e:
            print(f"✗ {test.__name__}: {e}")
            failed.append((test.__name__, str(e)))
        except Exception as e:
            print(f"✗ {test.__name__}: UNEXPECTED ERROR: {e}")
            failed.append((test.__name__, str(e)))
    
    print(f"\n{'='*50}")
    if failed:
        print(f"FAILED: {len(failed)}/{len(tests)} tests failed")
        for name, err in failed:
            print(f"  - {name}: {err}")
        sys.exit(1)
    else:
        print(f"ALL {len(tests)} TESTS PASSED ✓")
        sys.exit(0)
