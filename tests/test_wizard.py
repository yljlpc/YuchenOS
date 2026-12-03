#!/usr/bin/env python3
"""
tests/test_wizard.py — 安装向导状态机单元测试
==============================================

覆盖导航、校验逻辑、install() dry-run 流程。
不涉及 GUI 渲染，纯逻辑测试。
"""
import os
import sys
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.wizard import STAGES, Wizard


def test_initial_stage():
    """新建 Wizard 初始状态应为 WELCOME。"""
    w = Wizard()
    assert w.stage == "WELCOME", f"Expected WELCOME, got {w.stage}"
    assert w.stage_index() == 0
    print("✓ test_initial_stage passed")


def test_next_navigation():
    """next() 应按 STAGES 顺序推进（前提条件满足时）。"""
    w = Wizard()
    # WELCOME → LANGUAGE (无需前置条件)
    assert w.next() == "LANGUAGE"
    # LANGUAGE → KEYMAP (无需前置条件)
    assert w.next() == "KEYMAP"
    # KEYMAP → DISK (无需前置条件)
    assert w.next() == "DISK"
    # DISK 需要 target_disk + 有效盘才能通过 validate
    from core.hardware import Disk
    w.target_disk = "sdb"
    w.disks = [Disk(name="sda", size_bytes=500*1024**3, is_system_disk=True),
               Disk(name="sdb", size_bytes=200*1024**3)]
    assert w.next() == "MIRROR", f"Expected MIRROR after valid disk, got {w.stage}"
    # MIRROR → USER
    assert w.next() == "USER"
    # USER → ADVANCED
    assert w.next() == "ADVANCED"
    # ADVANCED → PERIPHERAL
    assert w.next() == "PERIPHERAL"
    # PERIPHERAL → INSTALL
    assert w.next() == "INSTALL"
    # INSTALL 需要 source_rootfs
    w.source_rootfs = "/tmp/rootfs"
    assert w.next() == "DONE", f"Expected DONE, got {w.stage}"
    print("✓ test_next_navigation passed")


def test_back_navigation():
    """back() 应后退到上一阶段。"""
    w = Wizard()
    w.next()  # → LANGUAGE
    w.next()  # → KEYMAP
    assert w.stage == "KEYMAP"
    w.back()
    assert w.stage == "LANGUAGE"
    w.back()
    assert w.stage == "WELCOME"
    # WELCOME 不能再 back
    w.back()
    assert w.stage == "WELCOME"
    print("✓ test_back_navigation passed")


def test_validate_disk_not_selected():
    """DISK 阶段未选盘时应验证失败。"""
    w = Wizard()
    w.stage = "DISK"
    w.target_disk = ""
    w.disks = []
    assert w.validate() is False
    assert any("尚未选择目标磁盘" in e for e in w.errors)
    print("✓ test_validate_disk_not_selected passed")


def test_validate_system_disk_blocked():
    """DISK 阶段选了系统盘应验证失败。"""
    from core.hardware import Disk
    w = Wizard()
    w.stage = "DISK"
    w.target_disk = "sda"
    system_disk = Disk(name="sda", size_bytes=500*1024**3, is_system_disk=True, guardrail="系统盘（挂载了 /）")
    w.disks = [system_disk]
    assert w.validate() is False
    assert any("护栏" in e or "系统盘" in e for e in w.errors)
    print("✓ test_validate_system_disk_blocked passed")


def test_validate_disk_exists():
    """DISK 阶段选了不存在的盘应验证失败。"""
    w = Wizard()
    w.stage = "DISK"
    w.target_disk = "szzz"
    w.disks = [MagicMock(name="sda")]
    assert w.validate() is False
    assert any("不存在" in e for e in w.errors)
    print("✓ test_validate_disk_exists passed")


def test_validate_install_no_rootfs():
    """INSTALL 阶段未指定 rootfs 应验证失败。"""
    w = Wizard()
    w.stage = "INSTALL"
    w.source_rootfs = ""
    assert w.validate() is False
    assert any("rootfs" in e.lower() for e in w.errors)
    print("✓ test_validate_install_no_rootfs passed")


def test_summary_structure():
    """summary() 应返回包含关键字段的字典。"""
    w = Wizard()
    w.stage = "WELCOME"
    w.target_disk = ""
    w.disk_layout = "wipe"
    w.boot_mode = "uefi"
    w.first_user = "yuchen"
    w.allow_write = False
    w.root_fs = "ext4"
    w.swap_size = "auto"
    summary = w.summary()
    assert "stage" in summary
    assert "target_disk" in summary
    assert "layout" in summary
    assert "boot_mode" in summary
    assert "allow_write" in summary
    assert "errors" in summary
    print("✓ test_summary_structure passed")


def test_scan_peripherals_caching():
    """scan_peripherals() 应缓存结果（不重复扫描）。"""
    w = Wizard()
    with patch('core.wizard.peripheral.scan') as mock_scan:
        mock_scan.return_value = []
        result1 = w.scan_peripherals()
        result2 = w.scan_peripherals()
        # 第二次应使用缓存，不调用 scan
        assert mock_scan.call_count == 1, f"预期只调用一次 scan，实际 {mock_scan.call_count} 次"
        assert result1 == result2
    print("✓ test_scan_peripherals_caching passed")


def test_usable_disks_filtering():
    """usable_disks() 应只返回未被护栏拦截的盘。"""
    from core.hardware import Disk
    w = Wizard()
    w.disks = [
        Disk(name="sda", size_bytes=500*1024**3, is_system_disk=True),
        Disk(name="sdb", size_bytes=200*1024**3),
        Disk(name="sdc", size_bytes=100*1024**3, is_in_use=True),
    ]
    usable = w.usable_disks()
    names = [d.name for d in usable]
    assert "sda" not in names, "系统盘不应在可用列表中"
    assert "sdc" not in names, "使用中盘不应在可用列表中"
    assert "sdb" in names, "空闲盘应在可用列表中"
    print("✓ test_usable_disks_filtering passed")


def test_stages_constant():
    """STAGES 应包含所有 10 个阶段。"""
    assert len(STAGES) == 10, f"应有 10 个阶段，实际 {len(STAGES)}"
    expected = ["WELCOME", "LANGUAGE", "KEYMAP", "DISK", "MIRROR", "USER",
                "ADVANCED", "PERIPHERAL", "INSTALL", "DONE"]
    assert expected == STAGES, f"阶段列表不匹配: {STAGES}"
    print("✓ test_stages_constant passed")


def test_use_luks_default_false():
    """Wizard.use_luks 默认应为 False（明文安装）。"""
    w = Wizard()
    assert w.use_luks is False, f"use_luks 默认应为 False，got {w.use_luks}"
    print("✓ test_use_luks_default_false passed")


def test_use_luks_propagates_to_plan():
    """Wizard.use_luks=True 时 install() 应透传到 PartitionPlan.encrypted。"""
    from core.hardware import Disk
    w = Wizard()
    w.target_disk = "sdb"
    w.disks = [Disk(name="sdb", size_bytes=200*1024**3)]
    w.disk_layout = "wipe"
    w.source_rootfs = "/tmp/rootfs"
    w.use_luks = True
    w.allow_write = False  # dry-run
    # install() 会调用 make_plan + build_plan + execute
    # 我们只验证 plan.encrypted 被正确设置
    with patch('core.wizard.partitioning.execute'), \
         patch('core.wizard.install.execute'):
        w.install()
    assert w.plan is not None, "install() 应生成分区计划"
    assert w.plan.encrypted is True, \
        f"use_luks=True 应透传到 plan.encrypted，got {w.plan.encrypted}"
    assert w.ip is not None, "install() 应生成安装计划"
    assert w.ip.encrypted is True, \
        f"use_luks=True 应透传到 ip.encrypted，got {w.ip.encrypted}"
    print("✓ test_use_luks_propagates_to_plan passed")


def test_summary_includes_use_luks():
    """summary() 应包含 use_luks 字段。"""
    w = Wizard()
    w.use_luks = True
    summary = w.summary()
    assert "use_luks" in summary, f"summary 应包含 use_luks，keys={list(summary.keys())}"
    assert summary["use_luks"] is True
    print("✓ test_summary_includes_use_luks passed")


def main():
    print("=" * 60)
    print("YuchenOS Wizard State Machine Tests")
    print("=" * 60)
    tests = [
        test_initial_stage,
        test_next_navigation,
        test_back_navigation,
        test_validate_disk_not_selected,
        test_validate_system_disk_blocked,
        test_validate_disk_exists,
        test_validate_install_no_rootfs,
        test_summary_structure,
        test_scan_peripherals_caching,
        test_usable_disks_filtering,
        test_stages_constant,
        test_use_luks_default_false,
        test_use_luks_propagates_to_plan,
        test_summary_includes_use_luks,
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
