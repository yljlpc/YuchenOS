#!/usr/bin/env python3
"""
core/software_sync.py — 软件自动同步监控器（零依赖）
=================================================================

职责：监控配置的包源 → 比对已安装版本 → 判定是否有更新 →
      兼容性预检 → 输出结构化报告。

设计原则（与 kernel_sync / vuln_guard 一致）：
- **零依赖**：只用 os/re/json/dataclasses 标准库
- **可注入**：合成包源数据做有头 CI 测试
- **分档风险**：区分「有更新 / 无更新 / 无法判定 / 不兼容」
- **可操作**：每个结论附「下一步怎么办」

流水线（scripts/sync-software.sh 调用本模块做检测，shell 做实际编译）：
  1. check_updates()       → 比对包源与已安装版本
  2. check_compat()        → 依赖兼容性预检
  3. assess()              → 汇总，输出 SoftwareSyncReport

CLI:
  python3 -m core.software_sync                    # 检测（只检查不编译）
  python3 -m core.software_sync --json             # JSON 报告
  python3 -m core.software_sync --shell             # KEY=VALUE 契约
  python3 -m core.software_sync --packages pkg1,pkg2  # 指定包名
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field

# ---------------------------------------------------------------------------
# 数据模型
# ---------------------------------------------------------------------------


@dataclass
class PackageInfo:
    """一个软件的版本信息。"""
    name: str = ""
    installed_version: str = ""     # 已安装版本
    latest_version: str = ""        # 包源最新版本
    source: str = ""                # 包源名称（apt/dnf/pip/source）
    has_update: bool = False
    is_critical: bool = False       # 是否关键包（glibc/systemd/linux）

    @property
    def version_key(self) -> tuple:
        """版本排序键。"""
        parts = self.latest_version.replace("-rc", ".").split(".")
        key = []
        for p in parts:
            if p.isdigit():
                key.append(int(p))
            else:
                key.append(p)
        return tuple(key)


@dataclass
class CompatResult:
    """依赖兼容性预检结果。"""
    compatible: bool = True
    conflicts: list[str] = field(default_factory=list)     # 依赖冲突
    warnings: list[str] = field(default_factory=list)
    blocked_by: list[str] = field(default_factory=list)    # 被什么阻塞


@dataclass
class SoftwareSyncReport:
    """软件同步综合报告。"""
    packages: list[PackageInfo] = field(default_factory=list)
    has_updates: bool = False
    critical_updates: list[str] = field(default_factory=list)
    compat: CompatResult | None = None
    verdict: str = "UNKNOWN"         # READY / NO_UPDATE / INCOMPATIBLE / UNKNOWN
    actions: list[str] = field(default_factory=list)

    @property
    def severity(self) -> str:
        """按判定与关键包情况映射风险等级：关键包升级或不兼容→HIGH，READY→LOW，其余 MEDIUM。"""
        if self.verdict == "READY" and self.critical_updates:
            return "HIGH"
        if self.verdict == "INCOMPATIBLE":
            return "HIGH"
        if self.verdict == "READY":
            return "LOW"
        return "MEDIUM"


# ---------------------------------------------------------------------------
# 版本解析与比对
# ---------------------------------------------------------------------------

def parse_version(v: str) -> tuple:
    """解析版本串为排序键。支持 1.2.3 / 1.2.3-rc1 / 1.2.3+built。

    "1.2.3-rc1" → (1, 2, 3, -1, 1)  # -1 确保 rc 排在 release 前
    "1.2.3"     → (1, 2, 3, 0, 0)
    """
    v = re.sub(r'\+.*$', '', v)
    is_rc = "-rc" in v
    if is_rc:
        m = re.match(r'(\d+)\.(\d+)\.(\d+)-rc(\d+)', v)
        if m:
            return (int(m.group(1)), int(m.group(2)), int(m.group(3)), -1, int(m.group(4)))
        return (0, 0, 0, -1, 0)
    parts = v.split(".")
    key = []
    for p in parts:
        if p.isdigit():
            key.append(int(p))
        else:
            key.append(p)
    key.append(0)
    return tuple(key)


def compare_versions(installed: str, latest: str) -> str:
    """比对两个版本，返回 newer / equal / older / unknown。"""
    k_inst = parse_version(installed)
    k_latest = parse_version(latest)
    if k_latest > k_inst:
        return "newer"
    if k_latest == k_inst:
        return "equal"
    return "older"


# ---------------------------------------------------------------------------
# 包源监控（可注入合成数据）
# ---------------------------------------------------------------------------

# 关键包列表（升级需格外谨慎）
CRITICAL_PACKAGES = {
    "glibc", "glibc-common", "libc6", "libc-bin",
    "systemd", "systemd-sysv", "libsystemd0",
    "linux-image", "linux-headers", "linux-base",
    "gcc", "gcc-defaults", "binutils",
    "python3", "python3-minimal", "python3.11",
    "perl", "perl-base",
    "coreutils", "bash", "dash",
    "apt", "apt-utils", "dpkg",
    "udev", "eudev",
}


def check_updates(
    installed_packages: dict[str, str] | None = None,
    source_packages: dict[str, str] | None = None,
    sources: list[str] | None = None,
) -> list[PackageInfo]:
    """比对已安装版本与包源最新版本。

    Args:
        installed_packages: {pkg_name: installed_version}（None 时自动检测）
        source_packages: {pkg_name: latest_version}（None 时从 sources 检测）
        sources: 包源列表（如 ["apt", "pip"]）

    返回 PackageInfo 列表，按是否有更新排序。
    """
    if installed_packages is None:
        installed_packages = _detect_installed()
    if source_packages is None:
        source_packages = _detect_source_latest(sources or ["apt"])

    results: list[PackageInfo] = []
    for name, latest in source_packages.items():
        installed = installed_packages.get(name, "")
        info = PackageInfo(
            name=name,
            installed_version=installed,
            latest_version=latest,
        )
        if installed:
            cmp_result = compare_versions(installed, latest)
            info.has_update = cmp_result == "newer"
        else:
            info.has_update = True  # 未安装 = 需要安装
        info.is_critical = name in CRITICAL_PACKAGES
        results.append(info)

    # 按是否有更新 + 是否关键包排序
    results.sort(key=lambda p: (not p.has_update, not p.is_critical, p.name))
    return results


def _detect_installed() -> dict[str, str]:
    """检测已安装包版本（apt/dnf）。"""
    result: dict[str, str] = {}
    try:
        import subprocess
        # 尝试 apt
        for pkg_mgr in ["apt", "dnf"]:
            r = subprocess.run(
                [pkg_mgr, "list", "--installed"],
                capture_output=True, text=True, timeout=15,
            )
            if r.returncode == 0:
                for line in r.stdout.splitlines():
                    m = re.match(r'^([a-z0-9][\w.+-]*)\s+([\d.\w~+-]+)', line)
                    if m:
                        result[m.group(1)] = m.group(2)
                break
    except (OSError, subprocess.TimeoutExpired):
        pass
    return result


def _detect_source_latest(sources: list[str]) -> dict[str, str]:
    """检测包源最新版本。"""
    result: dict[str, str] = {}
    try:
        import subprocess
        for src in sources:
            if src == "apt":
                r = subprocess.run(
                    ["apt", "list", "--upgradable"],
                    capture_output=True, text=True, timeout=15,
                )
                if r.returncode == 0:
                    for line in r.stdout.splitlines():
                        m = re.match(r'^([a-z0-9][\w.+-]*)/([^\s]+)\s+([\d.\w~+-]+)', line)
                        if m:
                            result[m.group(1)] = m.group(3)
            elif src == "pip":
                r = subprocess.run(
                    ["pip", "list", "--outdated", "--format=columns"],
                    capture_output=True, text=True, timeout=15,
                )
                if r.returncode == 0:
                    for line in r.stdout.splitlines()[2:]:  # 跳过表头
                        parts = line.split()
                        if len(parts) >= 3:
                            result[parts[0]] = parts[2]
    except (OSError, subprocess.TimeoutExpired):
        pass
    return result


# ---------------------------------------------------------------------------
# 依赖兼容性预检
# ---------------------------------------------------------------------------

def check_compat(
    updates: list[PackageInfo],
    installed_packages: dict[str, str] | None = None,
) -> CompatResult:
    """对计划升级的包做依赖兼容性预检。

    检查：
    - 关键包（glibc/systemd/linux）升级是否会导致 ABI 不兼容
    - 依赖链是否有冲突
    - 是否需要同步升级整个依赖树
    """
    result = CompatResult(compatible=True)
    if installed_packages is None:
        installed_packages = {}

    critical_upgrades = [p for p in updates if p.is_critical and p.has_update]
    if critical_upgrades:
        for pkg in critical_upgrades:
            result.warnings.append(
                f"关键包 {pkg.name} {pkg.installed_version} → {pkg.latest_version} "
                f"升级可能影响 ABI 兼容性，建议在测试环境验证"
            )
        # 关键包升级需要全量回归
        result.warnings.append(
            "关键包升级后需运行全量回归测试（bootdiag + integration）"
        )

    # 依赖冲突检测（简化版：检查是否有多个关键包同时升级）
    if len(critical_upgrades) > 2:
        result.conflicts.append(
            f"{len(critical_upgrades)} 个关键包同时升级，"
            f"建议分批升级以降低风险"
        )

    return result


# ---------------------------------------------------------------------------
# 综合评估
# ---------------------------------------------------------------------------

def assess(
    installed_packages: dict[str, str] | None = None,
    source_packages: dict[str, str] | None = None,
    sources: list[str] | None = None,
) -> SoftwareSyncReport:
    """综合评估软件同步状态。"""
    rep = SoftwareSyncReport()

    packages = check_updates(
        installed_packages=installed_packages,
        source_packages=source_packages,
        sources=sources,
    )
    rep.packages = packages

    has_updates = any(p.has_update for p in packages)
    rep.has_updates = has_updates

    if not has_updates:
        rep.verdict = "NO_UPDATE"
        rep.actions.append("所有包已是最新版本")
        return rep

    # 有更新 → 兼容性预检
    critical = [p.name for p in packages if p.is_critical and p.has_update]
    rep.critical_updates = critical

    rep.compat = check_compat(packages, installed_packages)

    if not rep.compat.compatible:
        rep.verdict = "INCOMPATIBLE"
        for c in rep.compat.conflicts:
            rep.actions.append(f"解决冲突: {c}")
        for w in rep.compat.warnings:
            rep.actions.append(f"注意: {w}")
        return rep

    rep.verdict = "READY"
    if critical:
        rep.actions.append(
            f"关键包升级: {', '.join(critical)} — 建议在测试环境先验证"
        )
    rep.actions.append(
        "运行 scripts/sync-software.sh 执行完整编译流水线"
    )

    return rep


# ---------------------------------------------------------------------------
# 报告格式化
# ---------------------------------------------------------------------------

def format_report(rep: SoftwareSyncReport) -> str:
    """格式化人类可读报告。"""
    lines = [
        "== 软件自动同步检测报告 ==",
        f"  判定      : {rep.verdict}",
    ]

    if rep.has_updates:
        update_count = sum(1 for p in rep.packages if p.has_update)
        lines.append(f"  有更新    : {update_count} 个包")
        if rep.critical_updates:
            lines.append(f"  关键包升级: {', '.join(rep.critical_updates)}")
    else:
        lines.append("  无需更新")

    if rep.compat:
        cc = rep.compat
        lines.append(f"  兼容性    : {'兼容' if cc.compatible else '不兼容'}")
        if cc.warnings:
            lines.append(f"    警告: {'; '.join(cc.warnings[:3])}")
        if cc.conflicts:
            lines.append(f"    冲突: {'; '.join(cc.conflicts[:3])}")

    if rep.actions:
        lines.append("  下一步:")
        for a in rep.actions:
            lines.append(f"    → {a}")

    return "\n".join(lines)


def _shell_contract(rep: SoftwareSyncReport) -> None:
    """输出 KEY=VALUE 契约（CI 用）。"""
    print(f"VERDICT={rep.verdict}")
    print(f"HAS_UPDATES={'true' if rep.has_updates else 'false'}")
    print(f"UPDATE_COUNT={sum(1 for p in rep.packages if p.has_update)}")
    print(f"CRITICAL_UPDATES={','.join(rep.critical_updates) or '-'}")
    print(f"COMPAT={'true' if rep.compat and rep.compat.compatible else 'false'}")
    print(f"ACTIONS={';'.join(rep.actions) or '-'}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="软件自动同步监控器（包源 → 比对 → 兼容性）"
    )
    ap.add_argument("--packages", default="",
                    help="指定包名（逗号分隔），空则检测全部")
    ap.add_argument("--sources", default="apt",
                    help="包源列表（逗号分隔，默认 apt）")
    ap.add_argument("--json", action="store_true", help="JSON 报告")
    ap.add_argument("--shell", action="store_true", help="KEY=VALUE 契约")
    args = ap.parse_args(argv)

    sources = [s.strip() for s in args.sources.split(",") if s.strip()]
    package_filter = [p.strip() for p in args.packages.split(",") if p.strip()] \
        if args.packages else None

    rep = assess(sources=sources)

    if package_filter:
        rep.packages = [p for p in rep.packages if p.name in package_filter]
        rep.has_updates = any(p.has_update for p in rep.packages)

    if args.shell:
        _shell_contract(rep)
    elif args.json:
        data = {
            "verdict": rep.verdict,
            "has_updates": rep.has_updates,
            "update_count": sum(1 for p in rep.packages if p.has_update),
            "critical_updates": rep.critical_updates,
            "compat": {
                "compatible": rep.compat.compatible if rep.compat else None,
                "warnings": rep.compat.warnings if rep.compat else [],
                "conflicts": rep.compat.conflicts if rep.compat else [],
            },
            "actions": rep.actions,
            "packages": [
                {"name": p.name, "installed": p.installed_version,
                 "latest": p.latest_version, "has_update": p.has_update,
                 "critical": p.is_critical}
                for p in rep.packages if p.has_update
            ][:20],  # 限制数量
        }
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print(format_report(rep))

    return 0 if rep.verdict in ("NO_UPDATE", "READY") else 1


if __name__ == "__main__":
    sys.exit(main())
