#!/usr/bin/env python3
"""
tests/test_integration.py — 全功能集成测试（完整版）
======================================================
覆盖：核心业务逻辑 / GUI组件 / 安全审计 / 硬件探测 / 分区计划 /
      向导状态机 / 安装流程 / 外设数据库 / 介质识别 / 图标系统。
"""
import sys
import os
import json

_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _project_root)


def test_core_modules():
    """测试核心模块导入和基本功能"""
    print("\n=== Core Modules ===")
    from core import hardware, wizard, peripheral, partitioning, install
    from core import security_audit, modaliascheck, bootdiag
    from core import mirror_detect, peripheral_db, network

    # Wizard 状态机
    w = wizard.Wizard()
    assert w.stage == "WELCOME"
    w.next()
    assert w.stage == "LANGUAGE"
    w.back()
    assert w.stage == "WELCOME"

    # 硬件探测（无真实盘环境）
    disks = w.disks  # 初始为空列表（未 detect）
    assert isinstance(disks, list)

    # 分区计划生成（合成数据）
    d = hardware.Disk(name="sdb", size_bytes=200*1024**3)
    d.is_system_disk = False
    d.is_media_disk = False
    d.is_in_use = False
    plan = partitioning.make_plan("sdb", [d], layout="wipe")
    assert len(plan.actions) >= 2

    # 网络下载配置
    cfg = network.DownloadConfig(url="http://example.com/test.iso", dest="/tmp/test.iso")
    assert cfg.url == "http://example.com/test.iso"
    assert cfg.chunk_size == 8 * 1024 * 1024  # 默认 8MB

    # 外设数据库
    stats = peripheral_db.stats()
    assert stats["total"] > 0
    entry = peripheral_db.get("2433:b200")
    assert entry is not None

    # 介质识别
    assert mirror_detect.detect_media_source("/etc/passwd") == mirror_detect.MediaSource.LOCAL_FILE
    assert mirror_detect.detect_media_source("https://example.com/x.iso") == mirror_detect.MediaSource.REMOTE_HTTP
    assert mirror_detect.is_remote("ftp://mirror.example.com") is True

    print("  ✓ Core modules OK")
    return True


def test_gui_components():
    """测试 GUI 组件（Qt）"""
    print("\n=== GUI Components ===")
    try:
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication(sys.argv)

        from gui.theme_qt import get_theme
        theme = get_theme(mode="light", accent="blue")
        values = theme.values  # 新加的 .values 属性
        assert "bg" in values
        assert "fg" in values
        assert "accent" in values

        from gui.icon_engine import IconEngine
        engine = IconEngine()

        for name in ["welcome", "language", "keyboard", "disk", "arrow-left", "arrow-right"]:
            icon = engine.get_icon(name, size=24)
            assert not icon.isNull(), f"Failed to load icon: {name}"

        print("  ✓ GUI components OK")
    except ImportError as e:
        print(f"  ⚠ GUI skipped (PySide6 not available): {e}")
    return True


def test_security_audit():
    """测试安全审计模块"""
    print("\n=== Security Audit ===")
    from core.security_audit import scan_suid, assess

    suid_bins = scan_suid("/usr") if os.path.exists("/usr") else []
    report = assess(rootfs="/" if os.path.exists("/") else "/")
    assert report.rootfs in ("/", "")

    print("  ✓ Security audit OK")
    return True


def test_hardware_detection():
    """测试硬件探测和护栏逻辑"""
    print("\n=== Hardware Detection ===")
    from core.hardware import Disk, Partition, detect, format_size

    # 格式化工具
    assert format_size(0) == "未知"
    assert format_size(1073741824) == "1.0G"
    assert format_size(1048576) == "1.0M"

    # 磁盘护栏
    d_sys = Disk(name="sda", size_bytes=500*1024**3, is_system_disk=True)
    d_media = Disk(name="sdb", size_bytes=4*1024**3, is_media_disk=True)
    d_used = Disk(name="sdc", size_bytes=100*1024**3, is_in_use=True)
    d_free = Disk(name="sdd", size_bytes=200*1024**3)

    assert not d_sys.usable()
    assert not d_media.usable()
    assert not d_used.usable()
    assert d_free.usable()

    print("  ✓ Hardware detection OK")
    return True


def test_partitioning_plans():
    """测试分区计划生成"""
    print("\n=== Partitioning Plans ===")
    from core import hardware, partitioning

    d = hardware.Disk(name="sda", size_bytes=500*1024**3)
    d.is_system_disk = False
    d.is_media_disk = False
    d.is_in_use = False

    # wipe + swap
    plan = partitioning.make_plan("sda", [d], layout="wipe", swap_size="4G")
    assert len(plan.actions) >= 2

    # hbsplit
    plan2 = partitioning.make_plan("sda", [d], layout="hbsplit", home_pct=60, swap_size="auto")
    assert len(plan2.actions) >= 3

    # btrfs
    plan3 = partitioning.make_plan("sda", [d], layout="wipe", root_fs="btrfs")
    assert plan3.root_fs == "btrfs"

    print("  ✓ Partitioning plans OK")
    return True


def test_wizard_state_machine():
    """测试向导状态机完整生命周期"""
    print("\n=== Wizard State Machine ===")
    from core.wizard import Wizard

    w = Wizard()
    assert w.stage == "WELCOME"
    assert w.stage_index() == 0

    # 前进
    w.next()
    assert w.stage == "LANGUAGE"

    # 后退
    w.back()
    assert w.stage == "WELCOME"

    # 再次前进并验证校验逻辑
    from core.hardware import Disk
    w.disks = [Disk(name="sda", size_bytes=500*1024**3, is_system_disk=True),
               Disk(name="sdb", size_bytes=200*1024**3)]
    w.target_disk = "sdb"
    assert w.validate() is True

    summary = w.summary()
    assert "stage" in summary
    assert "target_disk" in summary

    print("  ✓ Wizard state machine OK")
    return True


def test_install_flow():
    """测试安装流程生成"""
    print("\n=== Install Flow ===")
    from core.install import build_plan, execute, report, InstallPlan
    import tempfile

    src = tempfile.mkdtemp(prefix="yuchenos-test-rootfs-")
    os.makedirs(f"{src}/bin", exist_ok=True)
    os.makedirs(f"{src}/etc/default", exist_ok=True)
    with open(f"{src}/etc/default/grub", "w") as f:
        f.write('GRUB_CMDLINE_LINUX=""\n')

    try:
        plan = build_plan(
            target_root="/dev/sdb2", target_efi="/dev/sdb1",
            source_rootfs=src, boot_mode="uefi",
            dry_run=True, first_user="testuser",
        )
        assert isinstance(plan, InstallPlan)
        assert plan.dry_run is True
        assert len(plan.actions) > 0

        # dry-run 执行
        result = execute(plan, allow_write=False)
        assert result.log
        assert any("DRY-RUN" in line for line in result.log)

        # 报告
        rep = report(plan)
        assert rep["ok"] is True
        assert rep["boot_mode"] == "uefi"
        assert rep["first_user"] == "testuser"
    finally:
        import shutil
        shutil.rmtree(src, ignore_errors=True)

    print("  ✓ Install flow OK")
    return True


def test_peripheral_database():
    """测试外设数据库查询"""
    print("\n=== Peripheral Database ===")
    from core.peripheral_db import get, stats

    s = stats()
    assert s["total"] > 0
    assert "projects" in s
    assert len(s["projects"]) > 0

    # 已知设备查询
    entry = get("2433:b200")
    assert entry is not None
    assert entry.vendor == "Asetek"

    # 未知设备返回 None
    assert get("ffff:ffff") is None
    assert get("") is None

    print("  ✓ Peripheral database OK")
    return True


def test_mirror_detection():
    """测试介质来源自动识别"""
    print("\n=== Mirror Detection ===")
    from core.mirror_detect import MediaSource, detect_media_source, is_remote, is_local, get_protocol

    assert detect_media_source("/etc/passwd") == MediaSource.LOCAL_FILE
    assert detect_media_source("http://example.com/x.iso") == MediaSource.REMOTE_HTTP
    assert detect_media_source("https://mirror.example.com/yuchenos.iso") == MediaSource.REMOTE_HTTP
    assert detect_media_source("ftp://mirror.example.com/file") == MediaSource.REMOTE_FTP

    assert is_remote("https://x.com") is True
    assert is_remote("/local/path") is False
    assert get_protocol("https://x.com") == "https"
    assert get_protocol("/local") == ""

    print("  ✓ Mirror detection OK")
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
        "scripts/regress_iso.sh",
        "scripts/make-selftest-iso.sh",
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
    print("YuchenOS Installer — Full Integration Test (Complete)")
    print("=" * 60)

    tests = [
        test_core_modules,
        test_gui_components,
        test_security_audit,
        test_hardware_detection,
        test_partitioning_plans,
        test_wizard_state_machine,
        test_install_flow,
        test_peripheral_database,
        test_mirror_detection,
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
