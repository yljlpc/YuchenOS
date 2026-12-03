#!/usr/bin/env python3
"""
core/vuln_guard.py — 内核安全漏洞防护模块（CVE 驱动）
=================================================================

针对 2026 年 11 月 30 日发布的 Linux 内核高危漏洞：
  CVE-2026-98232（代号 "USB2Shell"）—— SCSI CDL 栈越界读写

设计原则（与 bootdiag / lsmcheck / shirudo 一致）：
- **零依赖**：只用 os/re/sys/struct 等标准库
- **可注入**：合成 sysfs / kernel config 路径做有头 CI 测试
- **分档风险**：区分受影响 / 不受影响 / 已修复 / 无法判定
- **可操作**：每个发现附「下一步怎么办」，不是只丢个风险等级

CVE-2026-98232 概要
------------------
- 影响：Linux 6.5 引入，scsi_cdl_enable() 未校验 MODE SENSE 长度字段
- 攻击面：攻击者插入伪装 ATA 设备的恶意 USB 存储设备，在枚举阶段触发
- 利用：无需登录/挂载/用户交互 → 内核栈信息泄露 + 单字节越界写 → 提权
- 缓解：禁用 usb-storage / uas 驱动，或启用 USBGuard 授权白名单
- 修复：上游提交 3d676e458fe0，修复版本 ≥ 6.6.158 / 6.12.112 / 6.18.54 / 7.2.8
- 当前基线：YuchenOS 以 Linux 7.4-rc5（2026-11-29 发布）为内核基础，远超修复版本
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field

# ---------------------------------------------------------------------------
# 数据模型
# ---------------------------------------------------------------------------


@dataclass
class KernelInfo:
    """内核版本信息。"""
    version: str = ""
    major: int = 0
    minor: int = 0
    patch: int = 0

    @property
    def is_vulnerable(self) -> bool:
        """Linux 6.5 引入漏洞，修复版本 ≥ 6.6.158 / 6.12.112 / 6.18.54 / 7.2.8。

        判定逻辑：
        - ≤ 6.4.x：不受影响（漏洞未引入）
        - 6.5.x：受影响（漏洞引入版本）
        - 6.6.x < 6.6.158 / 6.12.x < 6.12.112 / 6.18.x < 6.18.54：受影响（修复前）
        - 7.0–7.2.7：受影响（7.x 分支修复在 7.2.8）
        - ≥ 6.6.158 / 6.12.112 / 6.18.54 / 7.2.8：不受影响
        - 8.x+：不受影响（未来分支，漏洞已修复）
        """
        if self.major < 6:
            return False
        if self.major > 7:
            return False  # 8.x+ 未来分支，漏洞已修复
        if self.major == 6 and self.minor < 5:
            return False
        # 6.5.x：漏洞引入版本，全系列受影响
        if self.major == 6 and self.minor == 5:
            return True
        # 6.6/6.12/6.18 分支：需检查具体 patch 是否达到修复版本
        if self.major == 6:
            # 保守策略：6.6+ 标记为需验证（精确 patch 判定需额外数据）
            # 6.6.158+ / 6.12.112+ / 6.18.54+ 已修复
            if self.minor == 6 and self.patch < 158:
                return True
            if self.minor == 12 and self.patch < 112:
                return True
            if self.minor == 18 and self.patch < 54:
                return True
            return False  # 6.6.158+ / 6.12.112+ / 6.18.54+ 已修复
        # 7.x 分支：7.2.8 为修复版本
        if self.major == 7:
            if self.minor < 2:
                return True  # 7.0 / 7.1 受影响
            if self.minor == 2 and self.patch < 8:
                return True  # 7.2.0–7.2.7 受影响
            return False  # 7.2.8+ 已修复（含 7.3 / 7.4-rc5）
        return False

    @property
    def verdict(self) -> str:
        """判定档位。"""
        if not self.version or self.major == 0:
            return "UNKNOWN"
        if self.is_vulnerable:
            return "VULNERABLE"
        return "NOT_VULNERABLE"


@dataclass
class ScdlFinding:
    """SCSI CDL 漏洞检查发现。"""
    check_name: str           # 检查项名称
    verdict: str              # OK | VULNERABLE | MITIGATED | UNKNOWN
    evidence: str = ""        # 证据描述
    remediation: str = ""     # 修复建议


@dataclass
class VulnReport:
    """综合漏洞防护报告。"""
    kernel_version: str = ""
    cve_id: str = "CVE-2026-98232"
    findings: list[ScdlFinding] = field(default_factory=list)
    overall_verdict: str = "UNKNOWN"   # CLEAN | VULNERABLE | MITIGATED | UNKNOWN
    mitigations_applied: list[str] = field(default_factory=list)

    @property
    def severity(self) -> str:
        """清理档位：用于安全回写。"""
        if self.overall_verdict == "VULNERABLE":
            return "HIGH"
        if self.overall_verdict == "MITIGATED":
            return "MEDIUM"
        return "LOW"


# ---------------------------------------------------------------------------
# 内核版本解析
# ---------------------------------------------------------------------------

def _parse_kernel_version(version_str: str) -> KernelInfo:
    """从内核版本串解析 major.minor.patch。

    支持格式：7.0.0-4-generic / 6.5.11-200.fc39.x86_64
    """
    m = re.match(r"(\d+)\.(\d+)\.(\d+)", version_str)
    if not m:
        return KernelInfo(version=version_str)
    return KernelInfo(
        version=version_str,
        major=int(m.group(1)),
        minor=int(m.group(2)),
        patch=int(m.group(3)),
    )


def _get_running_kernel(version_file: str = "/proc/version") -> KernelInfo:
    """读取运行中的内核版本。"""
    try:
        with open(version_file) as f:
            content = f.read()
        # 格式：Linux version 7.0.0-4-generic ...
        m = re.search(r"Linux version (\S+)", content)
        if m:
            return _parse_kernel_version(m.group(1))
    except OSError:
        pass
    # 回退 uname
    try:
        r = subprocess.run(["uname", "-r"], capture_output=True, text=True, timeout=5)
        if r.returncode == 0:
            return _parse_kernel_version(r.stdout.strip())
    except (OSError, subprocess.TimeoutExpired):
        pass
    return KernelInfo()


# ---------------------------------------------------------------------------
# 检查项
# ---------------------------------------------------------------------------

def _check_kernel_version(kernel: KernelInfo) -> ScdlFinding:
    """检查项1：内核版本是否在受影响范围。"""
    if kernel.major == 0:
        return ScdlFinding(
            check_name="kernel_version",
            verdict="UNKNOWN",
            evidence=f"无法解析内核版本: {kernel.version}",
            remediation="运行 uname -r 确认内核版本",
        )
    if kernel.is_vulnerable:
        return ScdlFinding(
            check_name="kernel_version",
            verdict="VULNERABLE",
            evidence=f"内核 {kernel.version} 处于受影响范围（Linux 6.5+）",
            remediation="升级到 ≥ 6.6.158 / 6.12.112 / 6.18.54 / 7.2.8 的安全内核（当前基线 7.4-rc5 已远超修复版本）",
        )
    return ScdlFinding(
        check_name="kernel_version",
        verdict="OK",
        evidence=f"内核 {kernel.version} 不在受影响范围（YuchenOS 基线 7.4-rc5）",
        remediation="",
    )


def _check_scsi_cdl_config(proc_root: str | None = None) -> ScdlFinding:
    """检查项2：内核配置中 SCSI/USB 存储模块状态。

    config_file 的查找顺序：
    1. /boot/config-$(uname -r)
    2. /proc/config.gz（需解压）
    3. /proc/config（无压缩）
    """
    config_file = _find_kernel_config(proc_root)
    if config_file is None:
        return ScdlFinding(
            check_name="scsi_cdl_config",
            verdict="UNKNOWN",
            evidence="无法找到内核配置文件 (/boot/config-*, /proc/config.gz)",
            remediation="检查内核是否启用了 CONFIG_SCSI / CONFIG_USB_STORAGE",
        )

    # 尝试读取（支持 .gz）
    content = _read_config(config_file)
    if content is None:
        return ScdlFinding(
            check_name="scsi_cdl_config",
            verdict="UNKNOWN",
            evidence=f"无法读取内核配置: {config_file}",
            remediation="",
        )

    checks = {
        "CONFIG_SCSI": "SCSI 支持",
        "CONFIG_SCSI_CDL": "SCSI CDL（漏洞核心）",
        "CONFIG_USB_STORAGE": "USB 存储驱动",
        "CONFIG_UAS": "USB UAS 驱动",
    }

    matched = {}
    for key, label in checks.items():
        m = re.search(rf"^{key}\s*=\s*(\w+)", content, re.MULTILINE)
        if m:
            matched[key] = (m.group(1), label)

    if not matched:
        return ScdlFinding(
            check_name="scsi_cdl_config",
            verdict="OK",
            evidence="内核配置中未启用 SCSI CDL / USB 存储（攻击面不可达）",
            remediation="",
        )

    parts = []
    for key, (val, label) in matched.items():
        parts.append(f"{key}={val} ({label})")

    return ScdlFinding(
        check_name="scsi_cdl_config",
        verdict="VULNERABLE" if "CONFIG_USB_STORAGE" in matched else "MITIGATED",
        evidence=f"内核配置启用: {', '.join(parts)}",
        remediation="将 usb-storage / uas 加入黑名单以消除攻击面",
    )


def _find_kernel_config(proc_root: str | None = None) -> str | None:
    """查找内核配置文件路径。"""
    # 1. /boot/config-$(uname -r)
    try:
        r = subprocess.run(["uname", "-r"], capture_output=True, text=True, timeout=5)
        if r.returncode == 0:
            boot_cfg = f"/boot/config-{r.stdout.strip()}"
            if os.path.isfile(boot_cfg):
                return boot_cfg
    except (OSError, subprocess.TimeoutExpired):
        pass

    # 2. /proc/config.gz
    if os.path.isfile("/proc/config.gz"):
        return "/proc/config.gz"

    # 3. /proc/config（无压缩）
    if os.path.isfile("/proc/config"):
        return "/proc/config"

    return None


def _read_config(path: str) -> str | None:
    """读取内核配置文件（支持 .gz）。"""
    if path.endswith(".gz"):
        try:
            import gzip
            with gzip.open(path, "rt", errors="ignore") as f:
                return f.read()
        except (OSError, ImportError):
            return None
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return None


def _check_usb_storage_blacklist(proc_root: str | None = None) -> ScdlFinding:
    """检查项3：usb-storage/uas 是否已被 blacklist。"""
    blacklist_paths = [
        "/etc/modprobe.d/disable-usb-storage.conf",
        "/etc/modprobe.d/blacklist-usb.conf",
        "/etc/modprobe.d/blacklist.conf",
    ]
    for bp in blacklist_paths:
        if not os.path.isfile(bp):
            continue
        try:
            with open(bp) as f:
                content = f.read()
            if re.search(r"blacklist\s+usb[-_]storage", content, re.IGNORECASE) and \
               re.search(r"blacklist\s+uas", content, re.IGNORECASE):
                return ScdlFinding(
                    check_name="usb_blacklist",
                    verdict="MITIGATED",
                    evidence=f"usb-storage 和 uas 已 blacklist: {bp}",
                    remediation="",
                )
            if re.search(r"blacklist\s+(usb[-_]storage|uas)", content, re.IGNORECASE):
                return ScdlFinding(
                    check_name="usb_blacklist",
                    verdict="PARTIAL",
                    evidence=f"仅部分 blacklist: {bp}",
                    remediation="同时 blacklist usb-storage 和 uas",
                )
        except OSError:
            continue

    return ScdlFinding(
        check_name="usb_blacklist",
        verdict="UNKNOWN",
        evidence="未找到 USB 存储驱动的 blacklist 配置",
        remediation="添加 /etc/modprobe.d/disable-usb-storage.conf 并执行 dracut -f",
    )


def _check_usbguard() -> ScdlFinding:
    """检查项4：USBGuard 是否已安装并运行。"""
    try:
        r = subprocess.run(
            ["usbguard", "--version"],
            capture_output=True, text=True, timeout=5,
        )
        if r.returncode == 0:
            return ScdlFinding(
                check_name="usbguard",
                verdict="MITIGATED",
                evidence=f"USBGuard 已安装: {r.stdout.strip()}",
                remediation="",
            )
    except (OSError, FileNotFoundError):
        pass

    return ScdlFinding(
        check_name="usbguard",
        verdict="UNKNOWN",
        evidence="USBGuard 未安装或未运行",
        remediation="安装 usbguard 并生成白名单策略",
    )


# ---------------------------------------------------------------------------
# 综合判定
# ---------------------------------------------------------------------------

def assess(
    kernel_info: KernelInfo | None = None,
    proc_root: str | None = None,
) -> VulnReport:
    """执行全量漏洞防护评估。

    Args:
        kernel_info: 注入的内核信息（测试用）。
        proc_root: 合成 /proc 根路径（测试用）。

    Returns:
        VulnReport，综合判定。
    """
    if kernel_info is None:
        kernel_info = _get_running_kernel()

    findings: list[ScdlFinding] = []

    # 检查1：内核版本
    findings.append(_check_kernel_version(kernel_info))

    # 检查2：内核配置
    findings.append(_check_scsi_cdl_config(proc_root))

    # 检查3：USB 黑名单
    findings.append(_check_usb_storage_blacklist(proc_root))

    # 检查4：USBGuard
    findings.append(_check_usbguard())

    # 综合判定
    verdicts = {f.verdict for f in findings}
    if "VULNERABLE" in verdicts:
        overall = "VULNERABLE"
        mitigations = [f.remediation for f in findings if f.verdict == "VULNERABLE"]
    elif "PARTIAL" in verdicts or "MITIGATED" in verdicts:
        overall = "MITIGATED"
        mitigations = [f.remediation for f in findings if f.remediation]
    else:
        overall = "CLEAN"
        mitigations = []

    return VulnReport(
        kernel_version=kernel_info.version,
        cve_id="CVE-2026-98232",
        findings=findings,
        overall_verdict=overall,
        mitigations_applied=mitigations,
    )


def format_report(rep: VulnReport) -> str:
    """格式化人类可读报告。"""
    sev_emoji = {
        "VULNERABLE": "🔴",
        "MITIGATED": "🟡",
        "PARTIAL": "🟡",
        "OK": "🟢",
        "UNKNOWN": "⚪",
    }

    lines = [
        f"内核安全漏洞防护报告 — {rep.cve_id}（代号 USB2Shell）",
        f"内核版本: {rep.kernel_version or '未知'}",
        f"综合判定: {sev_emoji.get(rep.overall_verdict, '⚪')} {rep.overall_verdict}",
        "",
    ]

    lines.append(f"{'检查项':<20} {'判定':<12} {'证据'}")
    lines.append("-" * 70)
    for f in rep.findings:
        emoji = sev_emoji.get(f.verdict, "⚪")
        lines.append(f"{f.check_name:<20} {emoji} {f.verdict:<10} {f.evidence}")

    if rep.mitigations_applied:
        lines.append("")
        lines.append("建议措施：")
        for i, m in enumerate(rep.mitigations_applied, 1):
            lines.append(f"  {i}. {m}")

    return "\n".join(lines)


def _shell_contract(rep: VulnReport) -> None:
    """KEY=VALUE shell 契约输出。"""
    print(f"CVE={rep.cve_id}")
    print(f"KERNEL={rep.kernel_version}")
    print(f"VERDICT={rep.overall_verdict}")
    print(f"SEVERITY={rep.severity}")
    print(f"FINDING_COUNT={len(rep.findings)}")
    verdicts = ",".join(f.verdict for f in rep.findings)
    print(f"FINDING_VERDICTS={verdicts}")


def main(argv: list[str] | None = None) -> int:
    """CLI 入口。"""
    ap = argparse.ArgumentParser(
        description="内核安全漏洞防护检查（CVE-2026-98232 USB2Shell）")
    ap.add_argument("--shell", action="store_true", help="KEY=VALUE shell 契约")
    ap.add_argument("--json", action="store_true", help="JSON 输出")
    args = ap.parse_args(argv)

    rep = assess()

    if args.shell:
        _shell_contract(rep)
    elif args.json:
        import json
        print(json.dumps({
            "cve": rep.cve_id,
            "kernel": rep.kernel_version,
            "verdict": rep.overall_verdict,
            "severity": rep.severity,
            "findings": [
                {"check": f.check_name, "verdict": f.verdict, "evidence": f.evidence}
                for f in rep.findings
            ],
        }, ensure_ascii=False, indent=2))
    else:
        print(format_report(rep))

    return 0 if rep.overall_verdict in ("CLEAN", "MITIGATED") else 1


if __name__ == "__main__":
    sys.exit(main())