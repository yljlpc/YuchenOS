#!/usr/bin/env python3
"""
tests/test_hardware.py — 硬件探测层单元测试
=============================================

覆盖核心护栏逻辑：系统盘/介质盘/使用中盘的识别与拦截。
所有测试在无真实磁盘环境下运行（合成数据）。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from unittest.mock import patch

from core.hardware import Disk, Partition, detect, format_size


def test_disk_usable():
    """Disk.usable() 应正确反映护栏状态。"""
    d_system = Disk(name="sda", size_bytes=500*1024**3, is_system_disk=True)
    assert not d_system.usable(), "系统盘不可用"

    d_media = Disk(name="sdb", size_bytes=4*1024**3, is_media_disk=True)
    assert not d_media.usable(), "介质盘不可用"

    d_inuse = Disk(name="sdc", size_bytes=100*1024**3, is_in_use=True)
    assert not d_inuse.usable(), "使用中盘不可用"

    d_free = Disk(name="sdd", size_bytes=200*1024**3)
    assert d_free.usable(), "空闲盘应可用"

    print("✓ test_disk_usable passed")


def test_disk_to_dict():
    """Disk.to_dict() 应返回完整字典。"""
    d = Disk(name="sda", size_bytes=500*1024**3)
    d_data = d.to_dict()
    assert d_data["name"] == "sda"
    assert d_data["size_bytes"] == 500*1024**3
    assert d_data["is_system_disk"] is False
    assert d_data["guardrail"] == ""
    print("✓ test_disk_to_dict passed")


def test_partition_to_dict():
    """Partition.to_dict() 应返回完整字典。"""
    p = Partition(name="sda1", size_bytes=536870912, fs_type="vfat", mountpoint="/boot/efi")
    pdata = p.to_dict()
    assert pdata["name"] == "sda1"
    assert pdata["fs_type"] == "vfat"
    assert pdata["mountpoint"] == "/boot/efi"
    print("✓ test_partition_to_dict passed")


def test_format_size():
    """format_size 应正确处理不同量级的字节数。"""
    # 0 字节返回 "未知"
    assert format_size(0) == "未知", f"0字节应为 '未知', got: {format_size(0)}"
    # 负数也返回 "未知"
    assert format_size(-1) == "未知"
    # 1 GB 格式化为 "1.0G"
    assert format_size(1073741824) == "1.0G", f"1GB格式化结果不对: {format_size(1073741824)}"
    # 1 MB
    assert format_size(1048576) == "1.0M"
    # 1 KB
    assert format_size(1024) == "1.0K"
    # 小于1KB
    assert format_size(512) == "512B"
    # 1 TB
    assert format_size(1099511627776) == "1.0T"
    print("✓ test_format_size passed")


def test_detect_with_synthetic_lsblk():
    """使用合成 lsblk JSON 输出测试 detect()。"""
    fake_json = '''{"blockdevices": [{"name": "sda", "size": "500107862016", "type": "disk", "children": [
        {"name": "sda1", "size": "536870912", "type": "part", "fstype": "vfat", "mountpoint": "/boot/efi"},
        {"name": "sda2", "size": "107374182400", "type": "part", "fstype": "ext4", "mountpoint": "/"}
    ]}, {"name": "sdb", "size": "1000204886016", "type": "disk", "children": []}]}'''

    with patch('core.hardware._run', return_value=fake_json):
        with patch('core.hardware._sys_removable', return_value=False):
            with patch('core.hardware._mounted_roots', return_value=set()):
                disks = detect()
                names = [d.name for d in disks]
                assert "sda" in names, f"未检测到 sda，实际: {names}"
                assert "sdb" in names, f"未检测到 sdb，实际: {names}"
                # sda 有挂载点 / 和 /boot/efi → 应该是系统盘
                sda = next(d for d in disks if d.name == "sda")
                assert sda.is_system_disk, "sda 应有挂载点 / 和 /boot/efi"
                # sdb 无分区无挂载点 → 应可用
                sdb = next(d for d in disks if d.name == "sdb")
                assert sdb.usable(), "sdb 应可用"
    print("✓ test_detect_with_synthetic_lsblk passed")


def test_guardrail_vfsholders():
    """测试 VFS fd 持有检测逻辑（通过合成 proc 树）。"""
    import tempfile

    from core.hardware import _block_fd_holders

    with tempfile.TemporaryDirectory() as tmpdir:
        # 构造一个假的 /proc 结构
        pid_dir = os.path.join(tmpdir, "1234", "fd")
        os.makedirs(pid_dir, exist_ok=True)
        # 创建一个符号链接指向 /dev/sda（模拟进程持有块设备）
        fake_link = os.path.join(pid_dir, "5")
        try:
            os.symlink("/dev/sda", fake_link)
        except OSError:
            # Windows 或无权限时跳过此测试
            print("⚠ test_guardrail_vfsholders skipped (symlink unsupported)")
            return
        holders = _block_fd_holders(tmpdir, disk_names={"sda"})
        assert "sda" in holders, f"应检测到 sda 被 fd 持有: {holders}"
        assert 1234 in holders["sda"], f"PID 1234 应在 holders['sda']: {holders}"
    print("✓ test_guardrail_vfsholders passed")


def test_block_fd_holders_ignores_char_devices():
    """_block_fd_holders 应忽略字符设备和伪设备。"""
    import tempfile

    from core.hardware import _block_fd_holders

    with tempfile.TemporaryDirectory() as tmpdir:
        pid_dir = os.path.join(tmpdir, "5678", "fd")
        os.makedirs(pid_dir, exist_ok=True)
        # 指向字符设备的链接（应被忽略）
        for target in ["/dev/null", "/dev/urandom", "/dev/pts/0"]:
            link = os.path.join(pid_dir, "3")
            try:
                os.symlink(target, link)
            except OSError:
                break
        holders = _block_fd_holders(tmpdir, disk_names=None)
        assert holders == {}, f"字符设备不应被计入: {holders}"
    print("✓ test_block_fd_holders_ignores_char_devices passed")


def main():
    print("=" * 60)
    print("YuchenOS Hardware Module Tests")
    print("=" * 60)
    tests = [
        test_disk_usable,
        test_disk_to_dict,
        test_partition_to_dict,
        test_format_size,
        test_detect_with_synthetic_lsblk,
        test_guardrail_vfsholders,
        test_block_fd_holders_ignores_char_devices,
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
