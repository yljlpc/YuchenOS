#!/usr/bin/env python3
"""
tests/test_software_sync.py — 软件自动同步监控器自测
=================================================================
验证 core/software_sync.py：
1. 版本解析与比对
2. 包更新检测（合成数据）
3. 关键包识别
4. 兼容性预检
5. 综合评估 + 报告格式
6. CLI shell 契约

运行: python3 tests/test_software_sync.py
"""

from __future__ import annotations

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core.software_sync import (  # noqa: E402
    PackageInfo,
    parse_version,
    compare_versions,
    check_updates,
    check_compat,
    assess,
    format_report,
    CRITICAL_PACKAGES,
)


def test_version_parsing():
    """[1] 版本解析与排序。"""
    assert parse_version("1.2.3") == (1, 2, 3, 0)
    assert parse_version("1.2.3-rc1") == (1, 2, 3, -1, 1)  # rc 排前
    assert parse_version("7.4.0") > parse_version("7.3.7")
    assert parse_version("1.2.3+built") == (1, 2, 3, 0)  # 去后缀
    print("[1] ✓ 版本解析（rc / release / +built 后缀）")


def test_compare_versions():
    """[2] 版本比对。"""
    assert compare_versions("1.0.0", "1.0.1") == "newer"
    assert compare_versions("1.0.0", "1.0.0") == "equal"
    assert compare_versions("1.0.1", "1.0.0") == "older"
    assert compare_versions("1.0.0-rc1", "1.0.0") == "newer"  # rc < release, release 更新
    print("[2] ✓ 版本比对（newer / equal / older）")


def test_check_updates_synthetic():
    """[3] 包更新检测（合成数据）。"""
    installed = {"bash": "5.1.0", "coreutils": "8.32", "vim": "8.2.0"}
    source = {"bash": "5.2.0", "coreutils": "8.32", "vim": "9.0.0", "git": "2.40.0"}
    packages = check_updates(installed_packages=installed, source_packages=source)
    # bash 有更新, coreutils 无更新, vim 有更新, git 未安装
    bash = next(p for p in packages if p.name == "bash")
    assert bash.has_update is True
    assert bash.installed_version == "5.1.0"
    assert bash.latest_version == "5.2.0"
    coreutils = next(p for p in packages if p.name == "coreutils")
    assert coreutils.has_update is False
    git = next(p for p in packages if p.name == "git")
    assert git.has_update is True  # 未安装 = 需要安装
    print("[3] ✓ 包更新检测（有更新 / 无更新 / 未安装）")


def test_critical_packages():
    """[4] 关键包识别。"""
    assert "glibc" in CRITICAL_PACKAGES
    assert "systemd" in CRITICAL_PACKAGES
    assert "linux-image" in CRITICAL_PACKAGES
    assert "gcc" in CRITICAL_PACKAGES
    assert "python3" in CRITICAL_PACKAGES
    assert "vim" not in CRITICAL_PACKAGES  # 非关键
    print("[4] ✓ 关键包识别（glibc/systemd/linux/gcc/python3）")


def test_check_compat_critical():
    """[5] 兼容性预检：关键包升级风险。"""
    updates = [
        PackageInfo(name="glibc", installed_version="2.35", latest_version="2.36",
                    has_update=True, is_critical=True),
        PackageInfo(name="bash", installed_version="5.1", latest_version="5.2",
                    has_update=True, is_critical=False),
    ]
    result = check_compat(updates)
    assert result.compatible is True  # 兼容但有警告
    assert any("glibc" in w for w in result.warnings)  # 关键包警告
    assert any("回归测试" in w for w in result.warnings)
    print("[5] ✓ 兼容性预检：关键包升级警告 + 回归测试建议")


def test_check_compat_conflict():
    """[6] 兼容性预检：多关键包同时升级冲突。"""
    updates = [
        PackageInfo(name="glibc", installed_version="2.35", latest_version="2.36",
                    has_update=True, is_critical=True),
        PackageInfo(name="systemd", installed_version="252", latest_version="253",
                    has_update=True, is_critical=True),
        PackageInfo(name="linux-image", installed_version="7.4", latest_version="7.5",
                    has_update=True, is_critical=True),
        PackageInfo(name="bash", installed_version="5.1", latest_version="5.2",
                    has_update=True, is_critical=False),
    ]
    result = check_compat(updates)
    assert len(result.conflicts) > 0  # 多关键包冲突
    assert any("分批" in c for c in result.conflicts)
    print("[6] ✓ 兼容性预检：多关键包同时升级 → 分批建议")


def test_assess_no_update():
    """[7] 无更新判定。"""
    installed = {"bash": "5.2.0", "coreutils": "8.32"}
    source = {"bash": "5.2.0", "coreutils": "8.32"}
    rep = assess(installed_packages=installed, source_packages=source)
    assert rep.verdict == "NO_UPDATE"
    assert rep.has_updates is False
    print("[7] ✓ 无更新判定")


def test_assess_has_update():
    """[8] 有更新判定。"""
    installed = {"bash": "5.1.0", "vim": "8.2.0"}
    source = {"bash": "5.2.0", "vim": "9.0.0"}
    rep = assess(installed_packages=installed, source_packages=source)
    assert rep.has_updates is True
    assert rep.verdict == "READY"
    assert any(p.name == "bash" for p in rep.packages if p.has_update)
    print("[8] ✓ 有更新判定（READY）")


def test_assess_critical_update():
    """[9] 关键包更新 → HIGH severity。"""
    installed = {"glibc": "2.35"}
    source = {"glibc": "2.36"}
    rep = assess(installed_packages=installed, source_packages=source)
    assert "glibc" in rep.critical_updates
    assert rep.severity == "HIGH"
    assert any("测试环境" in a for a in rep.actions)
    print("[9] ✓ 关键包更新 → HIGH severity + 测试环境建议")


def test_report_format():
    """[10] 报告格式化。"""
    installed = {"bash": "5.1.0"}
    source = {"bash": "5.2.0", "vim": "9.0.0"}
    rep = assess(installed_packages=installed, source_packages=source)
    text = format_report(rep)
    assert "软件自动同步检测报告" in text
    assert "READY" in text
    assert "bash" in text
    assert "下一步" in text
    print("[10] ✓ 报告格式化")


def test_package_info_dataclass():
    """[11] PackageInfo 数据模型。"""
    pi = PackageInfo(name="test", installed_version="1.0", latest_version="2.0")
    assert pi.name == "test"
    assert pi.has_update is False  # 默认 False
    assert pi.is_critical is False
    print("[11] ✓ PackageInfo 数据模型")


def main():
    tests = [
        test_version_parsing,
        test_compare_versions,
        test_check_updates_synthetic,
        test_critical_packages,
        test_check_compat_critical,
        test_check_compat_conflict,
        test_assess_no_update,
        test_assess_has_update,
        test_assess_critical_update,
        test_report_format,
        test_package_info_dataclass,
    ]
    for t in tests:
        t()
    print("\n=== 软件自动同步监控器全部自测通过 ✓ ===")
    return 0


if __name__ == "__main__":
    sys.exit(main())
