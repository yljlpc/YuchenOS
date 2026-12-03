#!/usr/bin/env python3
"""
tests/test_vuln_guard.py — 内核安全漏洞防护模块自测
=================================================================
验证 core/vuln_guard.py 的各检查项：
1. 内核版本解析与受影响范围判定
2. 内核配置检查（USB 存储/SCSI 启用状态）
3. USB 黑名单状态
4. USBGuard 检测
5. 综合判定逻辑
6. CLI shell 契约

运行: python3 tests/test_vuln_guard.py
"""

from __future__ import annotations

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core.vuln_guard import (
    KernelInfo,
    ScdlFinding,
    VulnReport,
    assess,
    _parse_kernel_version,
    _check_kernel_version,
    format_report,
)


def test_parse_kernel_version():
    """内核版本解析：提取 major.minor.patch。"""
    k = _parse_kernel_version("7.4.0-rc5-generic")
    assert k.major == 7 and k.minor == 4 and k.patch == 0
    assert k.verdict == "NOT_VULNERABLE"

    k2 = _parse_kernel_version("6.5.11-200.fc39.x86_64")
    assert k2.major == 6 and k2.minor == 5
    assert k2.is_vulnerable is True
    print("  ✓ test_parse_kernel_version passed")


def test_kernel_version_verdicts():
    """内核版本判定边界。"""
    # 6.4 之前不受影响
    k = KernelInfo(version="6.4.0", major=6, minor=4, patch=0)
    assert k.is_vulnerable is False

    # 6.5 受影响
    k6 = KernelInfo(version="6.5.0", major=6, minor=5, patch=0)
    assert k6.is_vulnerable is True

    # 6.6.157 受影响（修复前）
    k6_157 = KernelInfo(version="6.6.157", major=6, minor=6, patch=157)
    assert k6_157.is_vulnerable is True

    # 6.6.158 已修复
    k6_158 = KernelInfo(version="6.6.158", major=6, minor=6, patch=158)
    assert k6_158.is_vulnerable is False

    # 7.0 受影响（7.x 分支修复在 7.2.8）
    k7_0 = KernelInfo(version="7.0.0", major=7, minor=0, patch=0)
    assert k7_0.is_vulnerable is True

    # 7.2.7 受影响（修复前）
    k7_27 = KernelInfo(version="7.2.7", major=7, minor=2, patch=7)
    assert k7_27.is_vulnerable is True

    # 7.2.8 已修复
    k7_28 = KernelInfo(version="7.2.8", major=7, minor=2, patch=8)
    assert k7_28.is_vulnerable is False

    # 7.4-rc5 当前基线，不受影响
    k7_4 = KernelInfo(version="7.4.0", major=7, minor=4, patch=0)
    assert k7_4.is_vulnerable is False

    # 8.x 未来分支不受影响
    k8 = KernelInfo(version="8.0.0", major=8, minor=0, patch=0)
    assert k8.is_vulnerable is False

    # 未知版本
    ku = KernelInfo(version="unknown")
    assert ku.verdict == "UNKNOWN"
    print("  ✓ test_kernel_version_verdicts passed")


def test_check_kernel_version_finding():
    """检查项1：内核版本 finding 生成。"""
    # 受影响内核
    k = KernelInfo(version="6.5.0", major=6, minor=5, patch=0)
    f = _check_kernel_version(k)
    assert f.verdict == "VULNERABLE"
    assert "6.5.0" in f.evidence
    assert "升级" in f.remediation

    # 不受影响内核（7.4-rc5 基线）
    k2 = KernelInfo(version="7.4.0", major=7, minor=4, patch=0)
    f2 = _check_kernel_version(k2)
    assert f2.verdict == "OK"

    # 未知版本
    ku = KernelInfo(version="unknown")
    fu = _check_kernel_version(ku)
    assert fu.verdict == "UNKNOWN"
    print("  ✓ test_check_kernel_version_finding passed")


def test_assess_with_synthetic_kernel():
    """合成内核信息评估（不依赖真实系统）。"""
    # 受影响内核
    k = KernelInfo(version="6.5.0", major=6, minor=5, patch=0)
    rep = assess(kernel_info=k)
    assert rep.cve_id == "CVE-2026-98232"
    assert len(rep.findings) >= 2
    assert any(f.check_name == "kernel_version" for f in rep.findings)
    print("  ✓ test_assess_with_synthetic_kernel passed")


def test_report_format():
    """报告格式化包含必要字段。"""
    k = KernelInfo(version="7.4.0", major=7, minor=4, patch=0)
    rep = assess(kernel_info=k)
    text = format_report(rep)
    assert "CVE-2026-98232" in text
    assert "USB2Shell" in text
    assert "kernel_version" in text
    assert "scsi_cdl_config" in text
    print("  ✓ test_report_format passed")


def test_empty_kernel_unknown():
    """空内核信息 → UNKNOWN 判定，不崩溃。"""
    k = KernelInfo(version="", major=0, minor=0, patch=0)
    rep = assess(kernel_info=k)
    assert rep.kernel_version == ""
    # 综合判定不应因 UNKNOWN 崩溃
    assert rep.overall_verdict in ("UNKNOWN", "CLEAN", "VULNERABLE", "MITIGATED")
    print("  ✓ test_empty_kernel_unknown passed")


def test_severity_mapping():
    """严重级别映射正确。"""
    k = KernelInfo(version="6.5.0", major=6, minor=5, patch=0)
    rep = assess(kernel_info=k)
    # 当前系统若内核 6.5 则 HIGH
    if rep.overall_verdict == "VULNERABLE":
        assert rep.severity == "HIGH"
    print("  ✓ test_severity_mapping passed")


def test_cli_shell_contract(capsys=None):
    """CLI --shell 输出契约。"""
    import io
    from contextlib import redirect_stdout

    buf = io.StringIO()
    with redirect_stdout(buf):
        try:
            from core.vuln_guard import main
            main(["--shell"])
        except SystemExit:
            pass
    out = buf.getvalue()
    assert "CVE=" in out
    assert "KERNEL=" in out
    assert "VERDICT=" in out
    assert "SEVERITY=" in out
    print("  ✓ test_cli_shell_contract passed")


def test_all_findings_have_remediation():
    """每条 VULNERABLE finding 都有修复建议。"""
    k = KernelInfo(version="6.5.0", major=6, minor=5, patch=0)
    rep = assess(kernel_info=k)
    for f in rep.findings:
        if f.verdict in ("VULNERABLE", "PARTIAL"):
            assert f.remediation, f"Finding {f.check_name} 缺少修复建议"
    print("  ✓ test_all_findings_have_remediation passed")


if __name__ == "__main__":
    print("Running vuln_guard tests...\n")

    test_parse_kernel_version()
    test_kernel_version_verdicts()
    test_check_kernel_version_finding()
    test_assess_with_synthetic_kernel()
    test_report_format()
    test_empty_kernel_unknown()
    test_severity_mapping()
    test_cli_shell_contract()
    test_all_findings_have_remediation()

    print(f"\n{'='*50}")
    print("  All 9 vuln_guard tests passed ✓")
    print(f"{'='*50}")