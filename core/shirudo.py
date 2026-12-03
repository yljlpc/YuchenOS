#!/usr/bin/env python3
"""
core/shirudo.py — Shirudo（eBPF 漏洞防护平台）就绪度检查器（零依赖）
================================================================
回答一个问题：**这台目标机 / 这个 rootfs 能否启用 shirudo 防护？
缺哪条硬依赖？怎么补？**

背景（详见 docs/Shirudo可行性评估.md）
--------------------------------------
shirudo 是 Cisco + OpenAI 开源的 eBPF 运行时安全平台（BSD-2，pre-release）。
它的保护能力靠**四条硬依赖齐备**：
  ① 打了 shirudo patch 的内核（signed-loader ABI，**非 mainline**）
  ② TPM 2.0 硬件（boot-time 度量 + attest）
  ③ 签名密钥链（operator 签 upatch，target 验 sealed .bpf keyring）
  ④ initrd 阶段挂 guard（shirudo init attach）

缺一条就降级为不可用。**通用安装器不承诺"装完即受 shirudo 保护"**
（同 ABI/Wayland 的"装了没用"陷阱）。本模块做的是**就绪度检查**：
如实告知"这台能否启用 + 缺哪条 + 怎么补"，不假装造出一个受保护系统。

设计纪律（与 bootdiag / lsmcheck 一致）
--------------------------------------
1. **零依赖**：只读 /sys、/proc、rootfs 文件，不 shell out、不 import
   第三方包。安装介质上可直接跑。
2. **每条结论指回可观测证据**：哪个 sysfs 文件、读到什么值。不做无源推断。
3. **诚实能力边界**：四条里 ① 打补丁内核、③ 签名密钥链**无法在安装介质上
   直接验证**（需要与被测内核同构建 / 是 operator 角色）—— 本模块不假装
   能确认，只标注"未验证，需人工确认"，绝不把"没探到"当成"有"。

判定五档（评估文档第六节）
--------------------------
  NOT_SHIPPED       shirudo 工具根本没进 rootfs（没部署，谈不上就绪）
  NO_TPM            工具在，但没有 TPM 2.0（度量/attest 腿断了）
  NO_PATCHED_KERNEL 工具在、TPM 在，但 eBPF 能力（BPF-LSM/bpffs）不满足
  PARTIAL           前三条腿齐，但 initrd guard 钩子未挂（boot-time 没 attach）
  READY             能探的都齐 + 两条不可验证项已人工确认
判定顺序从严到宽：NOT_SHIPPED → NO_TPM → NO_PATCHED_KERNEL → PARTIAL → READY

可测性：assess() 吃结构化 ProbeResult（纯逻辑，合成输入即可覆盖五档），
不依赖真实 TPM / rootfs。真实探测在 probe_real()（薄，生产用）。

CLI：
    python3 -m core.shirudo               # 探当前运行系统
    python3 -m core.shirudo /path/rootfs  # 探目标 rootfs（工具打包检查）
    python3 -m core.shirudo --shell       # 输出 KEY=VALUE 契约（机读）
退出码：0 = READY / PARTIAL（可引导启用或有明确缺失项）
        1 = NOT_SHIPPED / NO_TPM / NO_PATCHED_KERNEL（硬缺口）
        2 = 输入不可读
"""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass, field

# ---------------------------------------------------------------------------
# 四条硬依赖（评估文档第二节）+ 两条不可在介质上直接验证的项
# ---------------------------------------------------------------------------
# 可直接探测（零依赖读 sysfs / rootfs）：
#   dep_tpm          ② TPM 2.0 硬件
#   dep_ebpf         eBPF 能力（BPF-LSM 在 lsm 表 + bpffs 可挂）—— 是 ① 的
#                    弱代理：有 eBPF/LSM 能力是打补丁内核的必要非充分条件。
#   dep_tool_shipped shirudo 工具是否进 rootfs
#   dep_guard_hook   initrd guard 钩子（shirudo init attach 相关脚本在位）
#
# 不可在介质上直接验证（诚实标注，不假装能确认）：
#   dep_patched_kernel ① 打了 shirudo patch 的内核（signed-loader ABI，非 mainline）
#   dep_sigkey         ③ 签名密钥链（operator 签 upatch）
#
# 判定里用可探的四条腿推 PARTIAL/READY，两条不可验证项作为「需人工确认」
# 标注随结果输出 —— 这是诚实能力边界的核心。

SHIRUDO_TOOLS = ("shirudo", "shirudo-init", "shirudo-agent")


# ---------------------------------------------------------------------------
# 探测结果（结构化，纯数据 —— 可注入合成输入做无头测试）
# ---------------------------------------------------------------------------
@dataclass
class ProbeResult:
    """一次 shirudo 就绪度探测收集到的原始证据（全部可观测事实）。"""
    tpm_present: bool = False
    tpm_version: str = ""          # "2.0" / "1.2" / ""（未见）
    tpm_evidence: str = ""        # 指回哪个 sysfs 文件、读到什么
    ebpf_lsm: bool = False        # /sys/kernel/security/lsm 含 bpf
    ebpf_lsm_evidence: str = ""
    bpffs_mountable: bool = False  # 能读到 bpf 相关 sysfs / 挂载点
    bpffs_evidence: str = ""
    tool_shipped: bool = False    # shirudo 工具是否入 rootfs
    tool_paths: list[str] = field(default_factory=list)
    guard_hook: bool = False      # initrd guard 钩子脚本在位
    guard_evidence: str = ""
    # 两条不可在介质上直接验证的项：调用方可人工确认后置 True
    patched_kernel_confirmed: bool = False
    sigkey_confirmed: bool = False
    rootfs: str = ""

    def to_dict(self) -> dict:
        """返回探测原始证据的字典（TPM/eBPF/工具/guard 钩子等字段）。"""
        return asdict(self)


@dataclass
class ShirudoReadiness:
    """就绪度判定结果。"""
    verdict: str = "UNKNOWN"       # NOT_SHIPPED / NO_TPM / NO_PATCHED_KERNEL / PARTIAL / READY
    missing: list[str] = field(default_factory=list)   # 缺的硬依赖（机器可读 id）
    needs_manual_confirm: list[str] = field(default_factory=list)  # 需人工确认项
    evidence: list[str] = field(default_factory=list)   # 每条结论指回的依据
    note: str = ""
    probe: ProbeResult | None = None

    @property
    def is_hard_gap(self) -> bool:
        """是否存在硬缺口（NOT_SHIPPED / NO_TPM / NO_PATCHED_KERNEL）。"""
        return self.verdict in ("NOT_SHIPPED", "NO_TPM", "NO_PATCHED_KERNEL")

    def to_dict(self) -> dict:
        """返回判定结果的字典，附 is_hard_gap（是否硬缺口）。"""
        d = asdict(self)
        d["is_hard_gap"] = self.is_hard_gap
        return d


# 五档严重度排序（从严到宽）：NOT_SHIPPED < NO_TPM < NO_PATCHED_KERNEL < PARTIAL < READY
_VERDICT_RANK = {
    "NOT_SHIPPED": 0,
    "NO_TPM": 1,
    "NO_PATCHED_KERNEL": 2,
    "PARTIAL": 3,
    "READY": 4,
}


# ---------------------------------------------------------------------------
# 判定逻辑（纯函数：吃 ProbeResult，返回 ShirudoReadiness）
# ---------------------------------------------------------------------------
def assess(p: ProbeResult) -> ShirudoReadiness:
    """按四条硬依赖推判定。

    判定顺序（从严到宽，命中即定档）：
      1. 工具没进 rootfs → NOT_SHIPPED（没部署，谈不上就绪）
      2. 没 TPM 2.0       → NO_TPM（度量/attest 腿断了）
      3. eBPF 能力不满足   → NO_PATCHED_KERNEL（eBPF 是打补丁内核的弱代理，
                             连基础 eBPF/LSM 都没有，patched kernel 必然缺失）
      4. initrd guard 钩子没挂 → PARTIAL（前三条腿齐，boot-time 没 attach）
      5. 能探的都齐        → 两条不可验证项若已人工确认 → READY，
                             否则仍标 PARTIAL 并列出需人工确认项（不假装 READY）
    """
    rep = ShirudoReadiness(probe=p)

    # 两条不可在介质上直接验证的项 —— 任何情况下都列为需人工确认，
    # 除非调用方显式 confirmed=True（评估文档：安装器不是 operator，无密钥；
    # 内核是否打补丁需与被测内核同构建才能确认）。
    if not p.patched_kernel_confirmed:
        rep.needs_manual_confirm.append("patched_kernel")
        rep.evidence.append("① 打补丁内核（signed-loader ABI，非 mainline）"
                            "无法在介质上直接验证，需人工确认")
    if not p.sigkey_confirmed:
        rep.needs_manual_confirm.append("sigkey")
        rep.evidence.append("③ 签名密钥链（operator 签 upatch）安装器无密钥，"
                            "需 operator 侧确认")

    # 1. 工具是否进 rootfs
    if not p.tool_shipped:
        rep.verdict = "NOT_SHIPPED"
        rep.missing = ["tool"]
        rep.note = ("shirudo 工具未进 rootfs（未部署），谈不上就绪。"
                    "形态 B（捆绑 rootfs）未启用。")
        rep.evidence.append(f"工具路径 {p.tool_paths or '(未找到)'}")
        return rep
    rep.evidence.append(f"shirudo 工具已入 rootfs：{p.tool_paths}")

    # 2. TPM 2.0
    if not p.tpm_present:
        rep.verdict = "NO_TPM"
        rep.missing = ["tpm"]
        rep.note = "无 TPM 2.0（或版本不符）—— boot-time 度量 / attest 腿断了。"
        rep.evidence.append(f"TPM 证据：{p.tpm_evidence or '未见 /sys/class/tpm 与 /sys/firmware/tpm*'}")
        return rep
    rep.evidence.append(f"TPM 证据：{p.tpm_evidence}")

    # 3. eBPF 能力（打补丁内核的弱代理）
    if not (p.ebpf_lsm or p.bpffs_mountable):
        rep.verdict = "NO_PATCHED_KERNEL"
        rep.missing = ["ebpf", "patched_kernel"]
        rep.note = ("eBPF 能力不足（lsm 表无 bpf 且无 bpffs 挂载点）—— "
                    "打补丁内核必然缺失，shirudo 的 BPF upatch 无处 attach。")
        rep.evidence.append(f"eBPF 证据：{p.ebpf_lsm_evidence or '未见 bpf in lsm / bpffs'}")
        return rep
    rep.evidence.append("eBPF 能力：OK（lsm 含 bpf 或 bpffs 可挂）")

    # 4. initrd guard 钩子
    if not p.guard_hook:
        rep.verdict = "PARTIAL"
        rep.missing = ["guard_hook"]
        rep.note = ("前三条腿（工具/TPM/eBPF）齐备，但 initrd guard 钩子未挂——"
                    "boot-time 没 attach，防护不会自动生效，需手动 attach。")
        rep.evidence.append(f"guard 钩子：{p.guard_evidence or '未见 shirudo init / attach 脚本'}")
        return rep
    rep.evidence.append("initrd guard 钩子：在位")

    # 5. 能探的都齐 → 两条不可验证项是否已人工确认？
    if p.patched_kernel_confirmed and p.sigkey_confirmed:
        rep.verdict = "READY"
        rep.note = "可探的四条腿齐备，且打补丁内核 + 签名密钥链已人工确认 → 就绪。"
    else:
        # 不假装 READY —— 可探的齐了，但两条介质上验证不了的项没确认
        rep.verdict = "PARTIAL"
        rep.note = ("可探依赖齐备，但打补丁内核 / 签名密钥链无法在介质上验证，"
                    "需 operator 侧人工确认后方可判 READY。")
    return rep


# ---------------------------------------------------------------------------
# 真实探测（薄壳：读 sysfs / rootfs 文件，生产环境用。测试走 assess() 纯逻辑）
# ---------------------------------------------------------------------------
def _read_first(paths: list[str]) -> str:
    """按序读第一个存在的文件，返回内容；都没有返回 ''。"""
    for p in paths:
        try:
            with open(p) as fh:
                return fh.read().strip()
        except OSError:
            continue
    return ""


def probe_real(rootfs: str = "", sysroot: str = "/") -> ProbeResult:
    """在真实系统 / 目标 rootfs 上收集证据。

    rootfs：若给定，工具/guard 钩子在 rootfs 下找（检查"装完的产物"）；
             否则在运行系统自身找。
    sysroot：TPM / eBPF 走 /sys（运行系统的内核，安装介质上即 live 内核）。
    """
    p = ProbeResult(rootfs=rootfs)
    base = sysroot or "/"

    # ② TPM 2.0
    ver = _read_first([f"{base}/sys/class/tpm/tpm0/tpm_version",
                       f"{base}/sys/firmware/tpm0"])
    if ver:
        # tpm_version 文件值是 "2.0"；firmware 目录存在也算有（版本取不到记 "2.0+"）
        p.tpm_present = "2" in ver or ver.strip() in ("1.2", "2.0")
        p.tpm_version = ver.strip()
        p.tpm_evidence = f"读到 {ver!r}"
    else:
        p.tpm_evidence = "未见 /sys/class/tpm/tpm0/tpm_version 或 /sys/firmware/tpm0"

    # eBPF 能力（lsm 表含 bpf + bpffs）
    lsm = _read_first([f"{base}/sys/kernel/security/lsm"])
    p.ebpf_lsm = "bpf" in lsm.replace(",", " ").split()
    p.ebpf_lsm_evidence = f"/sys/kernel/security/lsm = {lsm!r}" if lsm else ""
    # bpffs：/sys/kernel/bpf 或 /sys/fs/bpf 存在
    bpffs_hits = [d for d in (f"{base}/sys/kernel/bpf", f"{base}/sys/fs/bpf")
                  if os.path.isdir(d)]
    p.bpffs_mountable = bool(bpffs_hits)
    p.bpffs_evidence = f"bpffs: {bpffs_hits}" if bpffs_hits else ""

    # 工具是否入 rootfs
    tool_base = rootfs or base
    found = []
    for tool in SHIRUDO_TOOLS:
        for sub in (f"{tool_base}/usr/bin/{tool}", f"{tool_base}/bin/{tool}"):
            if os.path.exists(sub):
                found.append(sub)
    p.tool_shipped = bool(found)
    p.tool_paths = found

    # initrd guard 钩子（shirudo init / attach 脚本）
    guard_hits = []
    for cand in (f"{tool_base}/etc/init.d/shirudo",
                 f"{tool_base}/usr/lib/shirudo",
                 f"{tool_base}/usr/share/initramfs-tools/scripts/agent/",):
        if os.path.exists(cand):
            guard_hits.append(cand)
    p.guard_hook = bool(guard_hits)
    p.guard_evidence = f"guard 钩子命中 {guard_hits}" if guard_hits else ""

    return p


# ---------------------------------------------------------------------------
# 输出格式化
# ---------------------------------------------------------------------------
def format_report(rep: ShirudoReadiness) -> str:
    """Format ShirudoReadiness as human-readable eBPF security readiness report.    """
    icon = {"READY": "✓", "PARTIAL": "△", "NO_PATCHED_KERNEL": "✗",
            "NO_TPM": "✗", "NOT_SHIPPED": "✗", "UNKNOWN": "?"}.get(rep.verdict, "?")
    lines = [
        "=" * 52,
        f"Shirudo 就绪度检查（core/shirudo）  {icon} {rep.verdict}",
        "=" * 52,
    ]
    if rep.missing:
        lines.append(f"  缺的硬依赖: {', '.join(rep.missing)}")
    if rep.needs_manual_confirm:
        lines.append(f"  需人工确认: {', '.join(rep.needs_manual_confirm)}")
    lines.append(f"  结论: {rep.note}")
    if rep.evidence:
        lines.append("  依据：")
        for e in rep.evidence:
            lines.append(f"    • {e}")
    lines.append("")
    lines.append("  （打补丁内核 / 签名密钥链两条无法在介质上验证，"
                 "本检查器不假装能确认）")
    return "\n".join(lines)


def shell_env(rep: ShirudoReadiness) -> str:
    """KEY=VALUE 机读契约。"""
    out = [
        f"SHIRUDO_VERDICT={rep.verdict}",
        f"SHIRUDO_IS_HARD_GAP={1 if rep.is_hard_gap else 0}",
        f"SHIRUDO_MISSING={','.join(rep.missing) or '-'}",
        f"SHIRUDO_NEEDS_CONFIRM={','.join(rep.needs_manual_confirm) or '-'}",
        f"SHIRUDO_NOTE={rep.note}",
    ]
    return "\n".join(out)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    """CLI 入口：python3 -m core.shirudo [rootfs] [--shell] [--confirm-*]。

    退出码：1 = 硬缺口（NOT_SHIPPED/NO_TPM/NO_PATCHED_KERNEL），0 = PARTIAL/READY。
    """
    import argparse
    ap = argparse.ArgumentParser(prog="python3 -m core.shirudo",
                                 description="Shirudo 就绪度检查器（零依赖）")
    ap.add_argument("rootfs", nargs="?", default="",
                   help="要检查的 rootfs 目录（空=检查当前运行系统）")
    ap.add_argument("--shell", action="store_true", help="输出 KEY=VALUE 契约")
    ap.add_argument("--confirm-patched", action="store_true",
                    help="人工确认内核已打 shirudo patch（置 patched_kernel_confirmed）")
    ap.add_argument("--confirm-sigkey", action="store_true",
                    help="人工确认 operator 签名密钥链可用（置 sigkey_confirmed）")
    args = ap.parse_args(argv)

    p = probe_real(rootfs=args.rootfs)
    p.patched_kernel_confirmed = args.confirm_patched
    p.sigkey_confirmed = args.confirm_sigkey
    rep = assess(p)

    if args.shell:
        print(shell_env(rep))
    else:
        print(format_report(rep))

    # 硬缺口（NOT_SHIPPED / NO_TPM / NO_PATCHED_KERNEL）返回 1，便于 CI 判定；
    # PARTIAL / READY 返回 0（可引导启用 / 缺项明确）。
    return 1 if rep.is_hard_gap else 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
