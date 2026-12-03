#!/usr/bin/env python3
"""
tests/test_integration.py — 全功能集成测试
============================================
验证所有模块协同工作。
"""
import sys
import os
import json

_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _project_root)

def test_core_modules():
    """测试核心模块导入和功能"""
    print("\n=== Core Modules ===")
    from core import hardware, wizard, peripheral
    from core import security_audit, modaliascheck, bootdiag
    
    w = wizard.Wizard()
    assert w.stage == "WELCOME"
    w.next()
    assert w.stage == "LANGUAGE"
    w.back()
    assert w.stage == "WELCOME"
    
    disks = w.disks
    usable = w.usable_disks()
    
    print("  ✓ Core modules OK")
    return True

def test_gui_components():
    """测试 GUI 组件"""
    print("\n=== GUI Components ===")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)
    
    from gui.theme_qt import get_theme
    theme = get_theme(mode="light", accent="blue")
    values = theme.values  # 新加的 .values 属性
    assert "bg" in values
    assert "fg" in values
    
    from gui.icon_engine import IconEngine
    engine = IconEngine()
    
    for name in ["welcome", "language", "keyboard", "disk"]:
        icon = engine.get_icon(name, size=24)
        assert not icon.isNull(), f"Failed to load icon: {name}"
    
    print("  ✓ GUI components OK")
    return True

def test_security_audit():
    """测试安全审计模块"""
    print("\n=== Security Audit ===")
    from core.security_audit import scan_suid, assess
    
    suid_bins = scan_suid("/usr")
    report = assess(rootfs="/")
    assert report.rootfs == "/"
    
    print("  ✓ Security audit OK")
    return True

def test_icon_system_files():
    """测试图标系统文件完整性"""
    print("\n=== Icon System Files ===")
    icon_dir = os.path.join(_project_root, "gui", "icons", "ui_style")
    
    required_svgs = [
        "welcome.svg", "language.svg", "keyboard.svg", "disk.svg",
        "mirror.svg", "user.svg", "advanced.svg", "peripheral.svg",
        "install.svg", "done.svg", "arrow-left.svg", "arrow-right.svg"
    ]
    
    for svg in required_svgs:
        path = os.path.join(icon_dir, svg)
        assert os.path.exists(path), f"Missing icon: {svg}"
        with open(path, 'r', encoding='utf-8') as f:
            content = f.read()
            assert '<svg' in content
            assert 'linearGradient' in content
    
    manifest_path = os.path.join(icon_dir, "manifest.json")
    assert os.path.exists(manifest_path)
    with open(manifest_path, 'r', encoding='utf-8') as f:
        manifest = json.load(f)
        assert "icons" in manifest
    
    print(f"  ✓ Icon system files OK ({manifest['count']} icons)")
    return True

def test_scripts():
    """测试脚本可用性"""
    print("\n=== Scripts ===")
    scripts = [
        "scripts/gen_icons.py",
        "scripts/icon-gen.sh",
    ]
    
    for script in scripts:
        path = os.path.join(_project_root, script)
        assert os.path.exists(path), f"Missing script: {script}"
        if script.endswith('.py'):
            import py_compile
            py_compile.compile(path, doraise=True)
    
    print("  ✓ Scripts OK")
    return True

def main():
    print("=" * 60)
    print("YuchenOS Installer — Full Integration Test")
    print("=" * 60)
    
    tests = [
        test_core_modules,
        test_gui_components,
        test_security_audit,
        test_icon_system_files,
        test_scripts,
    ]
    
    results = []
    for test in tests:
        try:
            passed = test()
            results.append((test.__name__, passed))
        except Exception as e:
            print(f"  ✗ FAILED: {e}")
            results.append((test.__name__, False))
    
    passed_count = sum(1 for _, p in results if p)
    total = len(results)
    
    print("\n" + "=" * 60)
    print(f"Results: {passed_count}/{total} passed")
    if passed_count == total:
        print("✅ ALL INTEGRATION TESTS PASSED")
    else:
        print("❌ SOME TESTS FAILED")
        for name, passed in results:
            if not passed:
                print(f"   - {name}")
    print("=" * 60)
    
    return 0 if passed_count == total else 1

if __name__ == "__main__":
    sys.exit(main())
