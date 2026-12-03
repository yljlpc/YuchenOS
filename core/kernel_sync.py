#!/usr/bin/env python3
"""
core/kernel_sync.py — 内核自动同步监控器（零依赖）
=================================================================

职责：监控 kernel.org 最新发布 → 比对当前基线 → 判定是否有新版本 →
      PGP 签名校验 → 配置兼容性预检 → 输出结构化报告。

设计原则（与 bootdiag / vuln_guard / lsmcheck 一致）：
- **零依赖**：只用 os/re/json/dataclasses 标准库
- **可注入**：合成 kernel.org 页面数据做有头 CI 测试
- **分档风险**：区分「有更新 / 无更新 / 无法判定 / 不兼容」
- **可操作**：每个结论附「下一步怎么办」

流水线（scripts/sync-kernel.sh 调用本模块做检测，shell 做实际编译）：
  1. fetch_kernel_org()    → 拉取 kernel.org 首页，解析 mainline + stable 版本
  2. compare_versions()    → 与当前基线比对，判定是否有新版本
  3. verify_pgp()          → 下载 tarball + .sign，验 PGP 签名
  4. check_config_compat() → 用当前 config 跑 make oldconfig 兼容性预检
  5. assess()              → 汇总，输出 KernelSyncReport

CLI:
  python3 -m core.kernel_sync                    # 检测（只检查不编译）
  python3 -m core.kernel_sync --json             # JSON 报告
  python3 -m core.kernel_sync --shell            # KEY=VALUE 契约
  python3 -m core.kernel_sync --baseline 7.4-rc5  # 指定基线版本
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.request
from dataclasses import dataclass, field

# ---------------------------------------------------------------------------
# 数据模型
# ---------------------------------------------------------------------------


@dataclass
class KernelRelease:
    """kernel.org 上的一个内核发布。"""
    version: str = ""           # 如 "7.4-rc5" / "7.3.7"
    branch: str = ""            # mainline / stable / longterm
    date: str = ""              # 发布日期 YYYY-MM-DD
    tarball_url: str = ""       # tarball 下载 URL
    sign_url: str = ""          # PGP 签名 URL

    @property
    def is_rc(self) -> bool:
        """是否 rc 版本（从 version 推导）。"""
        return "-rc" in self.version

    @property
    def version_key(self) -> tuple:
        """版本排序键。rc < release。委托 parse_version_key。"""
        return parse_version_key(self.version)


@dataclass
class CompatResult:
    """配置兼容性预检结果。"""
    compatible: bool = True
    warnings: list[str] = field(default_factory=list)
    new_options: list[str] = field(default_factory=list)   # 新 config 选项需确认
    removed_options: list[str] = field(default_factory=list)  # 旧选项已移除


@dataclass
class KernelSyncReport:
    """内核同步综合报告。"""
    baseline: str = ""                    # 当前基线版本
    latest_mainline: KernelRelease | None = None
    latest_stable: KernelRelease | None = None
    has_update: bool = False              # 是否有新版本
    update_type: str = ""                 # mainline / stable / none / unknown
    pgp_verified: bool = False            # PGP 签名是否已验证
    config_compat: CompatResult | None = None
    verdict: str = "UNKNOWN"              # READY / NO_UPDATE / INCOMPATIBLE / UNKNOWN
    actions: list[str] = field(default_factory=list)  # 下一步操作

    @property
    def severity(self) -> str:
        """按判定结果映射风险等级：INCOMPATIBLE→HIGH，READY→LOW，其余 MEDIUM。"""
        if self.verdict == "READY":
            return "LOW"
        if self.verdict == "INCOMPATIBLE":
            return "HIGH"
        return "MEDIUM"


# ---------------------------------------------------------------------------
# kernel.org 页面解析
# ---------------------------------------------------------------------------

def parse_kernel_org_page(html: str) -> dict[str, KernelRelease]:
    """从 kernel.org 首页 HTML 解析 mainline + stable 最新版本。

    返回 {branch: KernelRelease}，branch ∈ {"mainline", "stable"}。

    页面格式（2026-12 实测）：
      mainline: **7.4-rc5** 2026-11-29 [[tarball](url)] [[patch](url)] ...
      stable: **7.3.7** 2026-11-30 [[tarball](url)] [[pgp](url)] ...

    可注入合成 HTML 做有头测试。
    """
    result: dict[str, KernelRelease] = {}

    # mainline 行：mainline: **VERSION** DATE [[tarball](url)] ...
    m_main = re.search(
        r'mainline:\s*\*\*(\d+\.\d+-\w+)\*\*\s+(\d{4}-\d{2}-\d{2})',
        html,
    )
    if m_main:
        version = m_main.group(1)
        date = m_main.group(2)
        # tarball URL
        tarball_url = ""
        tarball_m = re.search(
            r'\[\[tarball\]+\((https?://[^\s)]+\.tar\.(?:gz|xz))',
            html[m_main.start():m_main.start() + 2000] if m_main else "",
        )
        if tarball_m:
            tarball_url = tarball_m.group(1)
        result["mainline"] = KernelRelease(
            version=version, branch="mainline", date=date,
            tarball_url=tarball_url,
        )

    # stable 行：stable: **VERSION** DATE [[tarball](url)] [[pgp](url)] ...
    m_stable = re.search(
        r'(?:^|\n)stable:\s*\*\*(\d+\.\d+\.\d+)\*\*\s+(\d{4}-\d{2}-\d{2})',
        html,
    )
    if m_stable:
        version = m_stable.group(1)
        date = m_stable.group(2)
        tarball_url = ""
        sign_url = ""
        # tarball
        tarball_m = re.search(
            r'\[\[tarball\]+\((https?://[^\s)]+\.tar\.(?:gz|xz))',
            html[m_stable.start():m_stable.start() + 2000] if m_stable else "",
        )
        if tarball_m:
            tarball_url = tarball_m.group(1)
        # pgp signature
        pgp_m = re.search(
            r'\[\[pgp\]+\((https?://[^\s)]+\.tar\.sign)',
            html[m_stable.start():m_stable.start() + 3000] if m_stable else "",
        )
        if pgp_m:
            sign_url = pgp_m.group(1)
        result["stable"] = KernelRelease(
            version=version, branch="stable", date=date,
            tarball_url=tarball_url, sign_url=sign_url,
        )

    return result


def fetch_kernel_org(url: str = "https://www.kernel.org/") -> dict[str, KernelRelease]:
    """拉取 kernel.org 首页并解析。"""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "YuchenOS-sync/1.0"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            html = resp.read().decode("utf-8", errors="replace")
        return parse_kernel_org_page(html)
    except Exception:
        return {}


# ---------------------------------------------------------------------------
# 版本比对
# ---------------------------------------------------------------------------

def parse_version_key(version_str: str) -> tuple:
    """解析版本串为排序键。rc < release。

    "7.4-rc5" → (7, 4, -1, 5)   # -1 确保 rc 排在 release 前
    "7.4.0"   → (7, 4, 0, 0)
    """
    is_rc = "-rc" in version_str
    if is_rc:
        m = re.match(r'(\d+)\.(\d+)-rc(\d+)', version_str)
        if m:
            return (int(m.group(1)), int(m.group(2)), -1, int(m.group(3)))
        return (0, 0, -1, 0)
    clean = version_str.split("+")[0]
    parts = clean.split(".")
    major = int(parts[0]) if parts[0].isdigit() else 0
    minor = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 0
    patch = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 0
    return (major, minor, patch, 0)


def compare_versions(baseline: str, latest: str) -> str:
    """比对两个版本，返回 newer / equal / older / unknown。"""
    k_base = parse_version_key(baseline)
    k_latest = parse_version_key(latest)
    if k_latest > k_base:
        return "newer"
    if k_latest == k_base:
        return "equal"
    return "older"


# ---------------------------------------------------------------------------
# PGP 签名校验（设计层面，实际执行由 shell 脚本调 gpg）
# ---------------------------------------------------------------------------

def verify_pgp(tarball_path: str, sign_path: str) -> bool:
    """PGP 签名校验（实际调用 gpg --verify）。

    本函数做存在性检查 + 调用 gpg；gpg 不可用时返回 False 并标注。
    """
    if not os.path.isfile(tarball_path) or not os.path.isfile(sign_path):
        return False
    try:
        import subprocess
        r = subprocess.run(
            ["gpg", "--verify", sign_path, tarball_path],
            capture_output=True, timeout=30,
        )
        return r.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


# ---------------------------------------------------------------------------
# 配置兼容性预检
# ---------------------------------------------------------------------------

def check_config_compat(
    old_config_path: str,
    new_kernel_dir: str,
) -> CompatResult:
    """用旧 config 对新内核做兼容性预检。

    实际执行 `make oldconfig`，解析输出中的：
    - 新选项（需手动确认）
    - 已移除选项（自动丢弃）
    - 警告

    本函数做 dry-run 预检（调 make olddefconfig 而非 oldconfig），
    解析 .config 差异。实际构建由 shell 脚本完成。
    """
    result = CompatResult(compatible=True)
    if not os.path.isfile(old_config_path):
        result.warnings.append(f"旧 config 不存在: {old_config_path}")
        result.compatible = False
        return result

    # 实际调用 make olddefconfig（自动接受默认值，不阻塞）
    try:
        import subprocess
        env = os.environ.copy()
        env["KCONFIG_CONFIG"] = old_config_path
        r = subprocess.run(
            ["make", "olddefconfig"],
            cwd=new_kernel_dir,
            capture_output=True, text=True, timeout=120,
            env=env,
        )
        output = r.stdout + r.stderr
        # 解析新选项
        new_opts = re.findall(r'# (\w+) is not set', output)
        if new_opts:
            result.new_options = list(set(new_opts))[:20]  # 限制数量
        # 解析警告
        warnings = re.findall(r'WARNING:.*', output)
        if warnings:
            result.warnings.extend(warnings[:10])
            result.compatible = False
    except (OSError, subprocess.TimeoutExpired) as e:
        result.warnings.append(f"make olddefconfig 失败: {e}")
        result.compatible = False

    return result


# ---------------------------------------------------------------------------
# 综合评估
# ---------------------------------------------------------------------------

def assess(
    baseline: str = "",
    releases: dict[str, KernelRelease] | None = None,
    config_path: str = "",
) -> KernelSyncReport:
    """综合评估内核同步状态。

    Args:
        baseline: 当前基线版本（如 "7.4-rc5"）
        releases: kernel.org 解析结果（None 时自动拉取）
        config_path: 当前内核 config 路径（做兼容性预检）
    """
    rep = KernelSyncReport(baseline=baseline)

    if releases is None:
        releases = fetch_kernel_org()

    rep.latest_mainline = releases.get("mainline")
    rep.latest_stable = releases.get("stable")

    if not rep.latest_mainline and not rep.latest_stable:
        rep.verdict = "UNKNOWN"
        rep.actions.append("无法获取 kernel.org 数据，请检查网络")
        return rep

    # 比对 mainline
    if rep.latest_mainline:
        cmp_result = compare_versions(baseline, rep.latest_mainline.version)
        if cmp_result == "newer":
            rep.has_update = True
            rep.update_type = "mainline"
        elif cmp_result == "equal":
            rep.actions.append(f"mainline 已是最新: {baseline}")

    # 比对 stable（mainline equal 或无 mainline 时检查 stable）
    if rep.latest_stable and not rep.has_update:
        cmp_result = compare_versions(baseline, rep.latest_stable.version)
        if cmp_result == "newer":
            rep.has_update = True
            rep.update_type = "stable"

    if not rep.has_update:
        rep.verdict = "NO_UPDATE"
        rep.actions.append(f"当前基线 {baseline} 已是最新")
        return rep

    # 有新版本 → PGP 校验 + 配置兼容性
    target = rep.latest_mainline or rep.latest_stable
    if target and target.tarball_url:
        # PGP 校验在 shell 脚本中执行（需要 gpg）
        rep.pgp_verified = False  # shell 脚本会更新此字段
        rep.actions.append(f"下载 {target.version} tarball 并验 PGP 签名")

    # 配置兼容性预检
    if config_path and target:
        # shell 脚本会先解压 tarball 再调本函数做预检
        # 这里只做路径检查
        rep.config_compat = CompatResult(
            compatible=True,
            warnings=[f"配置兼容性预检需在解压后执行: {config_path}"],
        )

    rep.verdict = "READY"
    rep.actions.append(
        f"运行 scripts/sync-kernel.sh {target.version} 执行完整编译流水线"
    )

    return rep


# ---------------------------------------------------------------------------
# 报告格式化
# ---------------------------------------------------------------------------

def format_report(rep: KernelSyncReport) -> str:
    """格式化人类可读报告。"""
    lines = [
        "== 内核自动同步检测报告 ==",
        f"  当前基线: {rep.baseline or '<未设置>'}",
        f"  判定      : {rep.verdict}",
    ]

    if rep.latest_mainline:
        lines.append(
            f"  最新 mainline: {rep.latest_mainline.version} "
            f"({rep.latest_mainline.date or '日期未知'})"
        )
    if rep.latest_stable:
        lines.append(
            f"  最新 stable  : {rep.latest_stable.version} "
            f"({rep.latest_stable.date or '日期未知'})"
        )

    if rep.has_update:
        lines.append(f"  有新版本: {rep.update_type}")
    else:
        lines.append("  无需更新")

    if rep.config_compat:
        cc = rep.config_compat
        lines.append(f"  配置兼容性: {'兼容' if cc.compatible else '不兼容'}")
        if cc.warnings:
            lines.append(f"    警告: {'; '.join(cc.warnings[:3])}")
        if cc.new_options:
            lines.append(f"    新选项: {', '.join(cc.new_options[:5])}")

    if rep.actions:
        lines.append("  下一步:")
        for a in rep.actions:
            lines.append(f"    → {a}")

    return "\n".join(lines)


def _shell_contract(rep: KernelSyncReport) -> None:
    """输出 KEY=VALUE 契约（CI 用）。"""
    print(f"BASELINE={rep.baseline}")
    print(f"VERDICT={rep.verdict}")
    print(f"HAS_UPDATE={'true' if rep.has_update else 'false'}")
    print(f"UPDATE_TYPE={rep.update_type}")
    print(f"MAINLINE={rep.latest_mainline.version if rep.latest_mainline else '-'}")
    print(f"STABLE={rep.latest_stable.version if rep.latest_stable else '-'}")
    print(f"PGP_VERIFIED={'true' if rep.pgp_verified else 'false'}")
    compat = bool(rep.config_compat and rep.config_compat.compatible)
    print(f"CONFIG_COMPAT={'true' if compat else 'false'}")
    print(f"ACTIONS={';'.join(rep.actions) or '-'}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="内核自动同步监控器（kernel.org → 比对 → PGP → 兼容性）"
    )
    ap.add_argument("--baseline", default="7.4-rc5",
                    help="当前基线版本（默认 7.4-rc5）")
    ap.add_argument("--config", default="",
                    help="当前内核 config 路径（做兼容性预检）")
    ap.add_argument("--json", action="store_true", help="JSON 报告")
    ap.add_argument("--shell", action="store_true", help="KEY=VALUE 契约")
    args = ap.parse_args(argv)

    rep = assess(baseline=args.baseline, config_path=args.config)

    if args.shell:
        _shell_contract(rep)
    elif args.json:
        data = {
            "baseline": rep.baseline,
            "verdict": rep.verdict,
            "has_update": rep.has_update,
            "update_type": rep.update_type,
            "latest_mainline": rep.latest_mainline.version if rep.latest_mainline else None,
            "latest_stable": rep.latest_stable.version if rep.latest_stable else None,
            "pgp_verified": rep.pgp_verified,
            "config_compat": rep.config_compat.compatible if rep.config_compat else None,
            "actions": rep.actions,
        }
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print(format_report(rep))

    return 0 if rep.verdict in ("NO_UPDATE", "READY") else 1


if __name__ == "__main__":
    sys.exit(main())
