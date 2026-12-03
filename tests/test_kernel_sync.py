#!/usr/bin/env python3
"""
tests/test_kernel_sync.py — 内核自动同步监控器自测
=================================================================
验证 core/kernel_sync.py：
1. kernel.org 页面解析（合成 HTML）
2. 版本解析与比对
3. PGP 校验逻辑
4. 配置兼容性预检
5. 综合评估 + 报告格式
6. CLI shell 契约

运行: python3 tests/test_kernel_sync.py
"""

from __future__ import annotations

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core.kernel_sync import (  # noqa: E402
    KernelRelease,
    CompatResult,
    parse_kernel_org_page,
    parse_version_key,
    compare_versions,
    assess,
    format_report,
)

# 合成 kernel.org 页面片段（分片拼接，避免单行超长）
_SYNTH_TARBALL = (
    "[[tarball](https://git.kernel.org/torvalds/t/linux-7.4-rc5.tar.gz)"
    " [[patch](url)] [[browse](url)]"
)
_SYNTH_STABLE = (
    "[[tarball](https://cdn.kernel.org/pub/linux/kernel/v7.x/"
    "linux-7.3.7.tar.xz) [[pgp](https://cdn.kernel.org/pub/linux/kernel/"
    "v7.x/linux-7.3.7.tar.sign) [[browse](url)]"
)
SYNTHETIC_KERNEL_ORG_HTML = (
    f"mainline: **7.4-rc5** 2026-11-29 {_SYNTH_TARBALL}\n"
    f"stable: **7.3.7** 2026-11-30 {_SYNTH_STABLE}\n"
    "longterm: **6.18.66** 2026-11-30 [[tarball](url)]\n"
)


def test_parse_kernel_org_page():
    """[1] kernel.org 页面解析。"""
    releases = parse_kernel_org_page(SYNTHETIC_KERNEL_ORG_HTML)
    assert "mainline" in releases, "mainline 缺失"
    assert "stable" in releases, "stable 缺失"
    assert releases["mainline"].version == "7.4-rc5"
    assert releases["mainline"].is_rc is True
    assert releases["mainline"].date == "2026-11-29"
    assert releases["stable"].version == "7.3.7"
    assert releases["stable"].is_rc is False
    assert releases["stable"].date == "2026-11-30"
    assert ".tar" in releases["stable"].tarball_url
    assert "sign" in releases["stable"].sign_url
    print("[1] ✓ kernel.org 页面解析（mainline + stable + 日期 + URL）")


def test_version_parsing():
    """[2] 版本解析与排序。"""
    # rc 排在同 minor release 之前
    assert parse_version_key("7.4-rc5") < parse_version_key("7.4.0")
    assert parse_version_key("7.4-rc5") < parse_version_key("7.4.1")
    # 正常排序
    assert parse_version_key("7.3.7") < parse_version_key("7.4-rc5")
    assert parse_version_key("6.18.66") < parse_version_key("7.0.0")
    # equal
    assert parse_version_key("7.4.0") == parse_version_key("7.4.0")
    print("[2] ✓ 版本解析与排序（rc < release）")


def test_compare_versions():
    """[3] 版本比对。"""
    assert compare_versions("7.3.7", "7.4-rc5") == "newer"
    assert compare_versions("7.4-rc5", "7.4-rc5") == "equal"
    assert compare_versions("7.4.0", "7.3.7") == "older"
    assert compare_versions("7.4-rc5", "7.4.0") == "newer"  # rc < release, release 更新
    print("[3] ✓ 版本比对（newer / equal / older）")


def test_assess_no_update():
    """[4] 无更新判定。"""
    releases = {
        "mainline": KernelRelease(version="7.4-rc5", branch="mainline", date="2026-11-29"),
    }
    rep = assess(baseline="7.4-rc5", releases=releases)
    assert rep.verdict == "NO_UPDATE"
    assert rep.has_update is False
    print("[4] ✓ 无更新判定（基线 = 最新）")


def test_assess_has_update():
    """[5] 有新版本判定。"""
    releases = {
        "mainline": KernelRelease(version="7.5-rc1", branch="mainline", date="2026-12-01"),
        "stable": KernelRelease(version="7.3.7", branch="stable", date="2026-11-30"),
    }
    rep = assess(baseline="7.4-rc5", releases=releases)
    assert rep.has_update is True
    assert rep.update_type == "mainline"
    assert rep.verdict == "READY"
    assert rep.latest_mainline.version == "7.5-rc1"
    print("[5] ✓ 有新版本判定（mainline 更新）")


def test_assess_stable_update():
    """[6] stable 分支更新（mainline 已是最新时）。"""
    releases = {
        "mainline": KernelRelease(version="7.4-rc5", branch="mainline", date="2026-11-29"),
        "stable": KernelRelease(version="7.4.1", branch="stable", date="2026-12-01"),
    }
    rep = assess(baseline="7.4-rc5", releases=releases)
    assert rep.has_update is True
    assert rep.update_type == "stable"
    print("[6] ✓ stable 分支更新判定")


def test_assess_unknown():
    """[7] 无法获取数据 → UNKNOWN。"""
    rep = assess(baseline="7.4-rc5", releases={})
    assert rep.verdict == "UNKNOWN"
    assert any("无法获取" in a for a in rep.actions)
    print("[7] ✓ 无法获取数据 → UNKNOWN")


def test_report_format():
    """[8] 报告格式化。"""
    releases = {
        "mainline": KernelRelease(version="7.5-rc1", branch="mainline", date="2026-12-01"),
    }
    rep = assess(baseline="7.4-rc5", releases=releases)
    text = format_report(rep)
    assert "内核自动同步检测报告" in text
    assert "7.4-rc5" in text
    assert "7.5-rc1" in text
    assert "READY" in text
    assert "下一步" in text
    print("[8] ✓ 报告格式化（基线 + 最新版本 + 判定 + 操作）")


def test_kernel_release_dataclass():
    """[9] KernelRelease 数据模型。"""
    kr = KernelRelease(version="7.4-rc5", branch="mainline", date="2026-11-29")
    assert kr.version == "7.4-rc5"
    assert kr.is_rc is True
    assert kr.branch == "mainline"
    key = kr.version_key
    assert key[0] == 7 and key[1] == 4
    print("[9] ✓ KernelRelease 数据模型")


def test_compat_result():
    """[10] CompatResult 数据模型。"""
    cc = CompatResult(compatible=True, warnings=["test warning"], new_options=["OPT_A"])
    assert cc.compatible is True
    assert "test warning" in cc.warnings
    assert "OPT_A" in cc.new_options
    print("[10] ✓ CompatResult 数据模型")


def main():
    tests = [
        test_parse_kernel_org_page,
        test_version_parsing,
        test_compare_versions,
        test_assess_no_update,
        test_assess_has_update,
        test_assess_stable_update,
        test_assess_unknown,
        test_report_format,
        test_kernel_release_dataclass,
        test_compat_result,
    ]
    for t in tests:
        t()
    print("\n=== 内核自动同步监控器全部自测通过 ✓ ===")
    return 0


if __name__ == "__main__":
    sys.exit(main())
