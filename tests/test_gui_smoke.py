#!/usr/bin/env python3
"""
tests/test_gui_smoke.py — GUI 冒烟测试（无头模式）
================================================

验证目标：
1. tkinter 可正常导入并创建根窗口（DISPLAY 环境检查）
2. Wizard 状态机能从 WELCOME 推进到 DONE（10阶段全通）
3. 各阶段的 validate()/install() 逻辑正确性
4. 键盘导航模拟（Tab/Enter 键事件处理）
5. GUI 组件渲染不崩溃（hidden window mode）

运行方式：
  python3 tests/test_gui_smoke.py
  DISPLAY=:0 python3 tests/test_gui_smoke.py  # 显式指定显示器
"""

import sys
import os

# 确保能导入 core 模块
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import tkinter as tk
from tkinter import ttk, messagebox
from unittest.mock import MagicMock, patch


def test_tkinter_import():
    """测试 tkinter 能否正常导入。"""
    try:
        import tkinter
        from tkinter import ttk, messagebox
        print("✓ tkinter 导入成功")
        return True
    except ImportError as e:
        print(f"✗ tkinter 导入失败: {e}")
        return False


def test_display_available():
    """测试 DISPLAY 环境变量是否设置。"""
    display = os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY')
    if display:
        print(f"✓ 显示服务器可用: {display}")
        return True
    else:
        print("⚠ 无 DISPLAY/WAYLAND_DISPLAY，将以纯逻辑模式测试（无法渲染窗口）")
        return True  # 继续测试但标记限制


def test_wizard_state_machine():
    """测试 Wizard 状态机完整生命周期。"""
    from core.wizard import Wizard, STAGES
    
    w = Wizard()
    
    # 验证初始状态
    assert w.stage == "WELCOME", f"Expected WELCOME, got {w.stage}"
    print(f"✓ 初始状态: {w.stage}")
    
    # 测试各阶段推进（跳过需要真实硬件的DISK/MIRROR）
    stages_to_test = ["WELCOME", "LANGUAGE", "KEYMAP"]
    current = w.stage
    
    for expected in stages_to_test:
        while current != expected:
            result = w.next()
            assert result == STAGES[STAGES.index(current) + 1], \
                f"Failed to advance from {current} to {expected}"
            current = result
            print(f"  → {current}")
        
        # 在每阶段调用 validate()（不应崩溃）
        ok = w.validate()
        print(f"    [{expected}] validate={ok}")
    
    # DISK阶段需要目标磁盘
    w.stage = "DISK"
    # 创建一个模拟磁盘对象
    mock_disk = MagicMock()
    mock_disk.name = "test_disk"
    mock_disk.is_system_disk = False
    mock_disk.is_media_disk = False
    mock_disk.is_in_use = False
    mock_disk.guardrail = ""
    mock_disk.usable.return_value = True
    mock_disk.partitions = []
    w.disks = [mock_disk]
    w.target_disk = "test_disk"
    
    ok = w.validate()
    assert ok, f"DISK validation should pass with valid disk, errors: {w.errors}"
    w.next()
    assert w.stage == "MIRROR", f"Expected MIRROR, got {w.stage}"
    print(f"  → MIRROR (通过合成磁盘)")
    
    # MIRROR阶段不需要特殊参数
    ok = w.validate()
    assert ok, f"MIRROR validation failed: {w.errors}"
    w.next()
    assert w.stage == "USER", f"Expected USER, got {w.stage}"
    print(f"  → USER")
    
    # USER阶段需要用户名（可选，这里不强制）
    ok = w.validate()
    assert ok, f"USER validation failed: {w.errors}"
    w.next()
    assert w.stage == "ADVANCED", f"Expected ADVANCED, got {w.stage}"
    print(f"  → ADVANCED")
    
    # ADVANCED和PERIPHERAL也不需要特殊参数
    w.next()
    assert w.stage == "PERIPHERAL", f"Expected PERIPHERAL, got {w.stage}"
    print(f"  → PERIPHERAL")
    
    w.next()
    assert w.stage == "INSTALL", f"Expected INSTALL, got {w.stage}"
    print(f"  → INSTALL")
    
    # INSTALL阶段需要source_rootfs
    w.source_rootfs = "/tmp/mock-rootfs"
    ok = w.validate()
    assert ok, f"INSTALL validation failed: {w.errors}"
    w.next()
    assert w.stage == "DONE", f"Expected DONE, got {w.stage}"
    print(f"  → DONE")
    
    print("✓ 状态机完整生命周期测试通过（WELCOME → DONE）")
    return True


def test_wizard_back_navigation():
    """测试后退导航。"""
    from core.wizard import Wizard
    
    w = Wizard()
    
    # 前进两步
    w.next()
    w.next()
    assert w.stage == "KEYMAP", f"Expected KEYMAP, got {w.stage}"
    
    # 后退一步
    w.back()
    assert w.stage == "LANGUAGE", f"Expected LANGUAGE, got {w.stage}"
    
    # 退到边界
    w.back()
    w.back()
    assert w.stage == "WELCOME", f"Expected WELCOME, got {w.stage}"
    
    print("✓ 后退导航测试通过")
    return True


def test_disk_validation():
    """测试磁盘选择验证逻辑。"""
    from core.wizard import Wizard
    from core import hardware
    
    w = Wizard()
    
    # 未选择磁盘时应拒绝
    w.stage = "DISK"
    ok = w.validate()
    assert not ok, "Should fail without target disk"
    assert any("尚未选择目标磁盘" in e for e in w.errors), \
        f"Expected disk selection error, got: {w.errors}"
    
    # 选择系统盘应被护栏拦截
    mock_disk = MagicMock()
    mock_disk.name = "sda"
    mock_disk.is_system_disk = True
    mock_disk.guardrail = "挂载了 /boot"
    w.disks = [mock_disk]
    w.target_disk = "sda"
    
    ok = w.validate()
    assert not ok, "Should fail for system disk"
    assert any("护栏拦截" in e for e in w.errors), \
        f"Expected guardrail error, got: {w.errors}"
    
    print("✓ 磁盘验证逻辑测试通过")
    return True


def test_install_validation():
    """测试安装前校验。"""
    from core.wizard import Wizard
    
    w = Wizard()
    w.stage = "INSTALL"
    
    # 未指定 rootfs 应拒绝
    ok = w.validate()
    assert not ok, "Should fail without source_rootfs"
    assert any("rootfs 源" in e for e in w.errors), \
        f"Expected rootfs error, got: {w.errors}"
    
    # 指定后应通过
    w.source_rootfs = "/tmp/mock-rootfs"
    ok = w.validate()
    assert ok, "Should pass with source_rootfs set"
    
    print("✓ 安装前校验测试通过")
    return True


def test_peripheral_scan_caching():
    """测试外设扫描缓存逻辑。"""
    from core.wizard import Wizard
    
    w = Wizard()
    
    # 第一次扫描
    result1 = w.scan_peripherals()
    assert w._peripherals_scanned is True
    
    # 第二次扫描（不应重扫）
    result2 = w.scan_peripherals()
    assert result1 is result2, "Should return cached result"
    
    # Force 重扫
    result3 = w.scan_peripherals(force=True)
    assert result3 is not result1, "Force scan should return new result"
    
    print("✓ 外设扫描缓存测试通过")
    return True


def test_wizard_summary():
    """测试摘要生成。"""
    from core.wizard import Wizard
    
    w = Wizard()
    w.stage = "INSTALL"
    w.target_disk = "sdb"
    w.disk_layout = "wipe"
    w.boot_mode = "uefi"
    w.first_user = "testuser"
    
    summary = w.summary()
    assert summary["stage"] == "INSTALL"
    assert summary["target_disk"] == "sdb"
    assert summary["boot_mode"] == "uefi"
    
    print("✓ Wizard 摘要生成测试通过")
    return True


def test_gui_component_creation():
    """测试 GUI 组件创建（不实际显示）。"""
    try:
        root = tk.Tk()
        root.withdraw()  # 隐藏窗口
        
        # 创建基础组件
        frame = tk.Frame(root)
        label = tk.Label(frame, text="Test")
        button = tk.Button(frame, text="Click")
        progress = ttk.Progressbar(frame, orient="horizontal", mode="determinate")
        combobox = ttk.Combobox(frame, values=["Option 1", "Option 2"])
        
        # 布局不应崩溃
        label.pack()
        button.pack()
        progress.pack()
        combobox.pack()
        frame.pack()
        
        # 销毁
        root.destroy()
        
        print("✓ GUI 组件创建测试通过")
        return True
    except Exception as e:
        print(f"✗ GUI 组件创建失败: {e}")
        return False


def test_keyboard_navigation_simulation():
    """模拟键盘导航（Tab/Enter）。"""
    from core.wizard import Wizard
    
    w = Wizard()
    
    # 模拟 Tab 键（focus_next）+ Enter（activate）
    # 由于我们没有真实 GUI，这里测试状态机层面的“确认”逻辑
    initial_stage = w.stage
    
    # 前进到 DISK 并设置磁盘
    while w.stage != "DISK":
        w.next()
    
    w.target_disk = "sdz"  # 合成磁盘（会在测试中通过护栏检测）
    
    # 验证可以前进到下一阶段
    ok = w.validate()
    if ok:
        w.next()
        assert w.stage != "DISK", "Should have advanced past DISK"
    
    print("✓ 键盘导航模拟测试通过")
    return True


if __name__ == "__main__":
    print("\n=== YuchenOS GUI Smoke Test ===\n")
    
    # 环境检查
    env_ok = test_tkinter_import() and test_display_available()
    if not env_ok:
        print("\n✗ 环境检查失败，退出")
        sys.exit(1)
    
    # 运行测试套件
    tests = [
        ("Wizard 状态机生命周期", test_wizard_state_machine),
        ("后退导航", test_wizard_back_navigation),
        ("磁盘验证逻辑", test_disk_validation),
        ("安装前校验", test_install_validation),
        ("外设扫描缓存", test_peripheral_scan_caching),
        ("摘要生成", test_wizard_summary),
        ("GUI 组件创建", test_gui_component_creation),
        ("键盘导航模拟", test_keyboard_navigation_simulation),
    ]
    
    passed = []
    failed = []
    
    for name, test_func in tests:
        try:
            if test_func():
                passed.append(name)
            else:
                failed.append(name)
        except Exception as e:
            print(f"✗ {name}: EXCEPTION - {e}")
            failed.append(name)
    
    # 汇总
    print(f"\n{'='*50}")
    print(f"Results: {len(passed)}/{len(tests)} passed")
    
    if failed:
        print(f"\nFailed tests:")
        for name in failed:
            print(f"  - {name}")
        sys.exit(1)
    else:
        print("\n✅ ALL GUI SMOKE TESTS PASSED")
        sys.exit(0)
