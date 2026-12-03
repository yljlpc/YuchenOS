#!/usr/bin/env python3
"""
core/iso_packcheck.py — ISO 打包侧预检（把 7.4.0-rc4 的截断缺陷前移到打包前）
=============================================================================
7.4.0-rc4 的根因：`rootfs.img 声明长度超出介质容量 88.3 MiB`
（regress_iso.sh 事后抓到 `sector=3559948 > limit=3379200`）。
本模块把同样的判定**前移到 `xorriso` 打 ISO 之前**：

    对 ISO 目录树里的每个载荷（rootfs.img / 嵌套 ISO / cpio），
    按「声明大小 + 目录/引导开销」估算整张 ISO 的最终大小，
    与目标介质容量对照，超限就提前 FAIL —— 别等打完发现会被截断。

核心升级：对 ext4 镜像，声明大小取 **superblock 逻辑尺寸**
（total_blocks × block_size），而不是 `os.stat` 的物理大小。
这样能抓住「稀疏文件 / 物理比逻辑小」这类 7.4.0-rc4 正是踩的坑：
物理 dd 出来 24 MiB，但 ext4 声明的总块数对应 32 MiB 逻辑区 ——
ISO 里按逻辑区记录，最终落盘会超介质容量。

设计原则（与 payloadcheck / 其它体检模块一致）
------------------------------------------------
1. 零依赖：纯标准库。ext4 superblock 直接 import core.payloadcheck
   的 read_ext4_superblock（它本身就是 struct 解析，不外调工具）。
2. 证据链：每条结论给出 声明大小 / 物理大小 / 逻辑大小 / 介质容量 / 余量。
3. 保守判定：读不出 ext4 逻辑尺寸的载荷，退回物理大小（不漏判"物理就超了"）。

退出码：0 = 全部在容量内；1 = 有载荷超出（打包后会被截断）；2 = 输入非法。
"""

from __future__ import annotations

import os
import sys
from dataclasses import asdict, dataclass, field

from core.payloadcheck import read_ext4_superblock

# ---------------------------------------------------------------------------
# 介质容量预设（字节）。键 = 介质档位名，值 = 该档位可容纳的 ISO 字节上限。
# 真实介质容量以「可寻址扇区上限 × 扇区」为准；这里给常见档位做兜底参考，
# 调用方也可以直接传 media_capacity_bytes 覆盖。
# ---------------------------------------------------------------------------
MEDIA_PRESETS = {
    # 720 KiB 软盘（早期 El Torito 引导扇区，参考用）
    "floppy720k": 720 * 1024,
    # 8 MiB 引导镜像档位
    "boot8m": 8 * 1024 * 1024,
    # 2 GiB ISO9660 传统扇区地址上限（LBA < 2^30/2^12 → 4 GiB 内 2 的幂寻址）
    "iso2g": 2 * 1024 * 1024 * 1024,
    # 4 GiB 扇区地址 32 位上限（7.4.0-rc4 的 limit=3379200 扇区 ≈ 1.63 GiB 档）
    "iso4g": 4 * 1024 * 1024 * 1024,
    # 7.4.0-rc4 实测档位：limit=3379200 扇区 × 512 = 1690690560 字节 ≈ 1.58 GiB
    "rc4_limit": 3379200 * 512,
}

# ISO 目录树 / El Torito 引导开销的经验预留（字节）。
# 真正的精确开销由 xorriso 生成后决定；这里只做打包**前**的保守估算，
# 预留目录项 + 引导镜像 + 对齐填充。宁可多预留（提前 FAIL），不可漏预留（误判 PASS）。
_ISO_OVERHEAD = 4 * 1024 * 1024   # 4 MiB 保守预留


@dataclass
class PayloadEstimate:
    """单个载荷的打包前大小估算。"""
    path: str = ""
    physical_bytes: int = 0       # os.stat 物理大小（稀疏文件会偏小）
    declared_bytes: int = 0       # 声明大小（ext4 取逻辑尺寸，其它取物理）
    is_ext4: bool = False
    is_sparse: bool = False       # 物理 < 声明（稀疏/预分配差）
    note: str = ""

    @property
    def effective_bytes(self) -> int:
        """打包时应按哪个大小计 —— 取声明（逻辑）大小，保守不漏判。"""
        return self.declared_bytes


@dataclass
class PackCheckVerdict:
    """一次打包侧预检的完整结果。"""
    verdict: str = "UNKNOWN"      # OK / OVER_CAPACITY / UNKNOWN
    media_capacity: int = 0       # 介质容量字节
    estimated_total: int = 0      # 所有载荷 effective_bytes 之和 + 开销
    media_sectors: int = 0        # 介质容量折算扇区（512）
    est_sectors: int = 0          # 估算总大小折算扇区
    margin_bytes: int = 0         # 容量 − 估算（正=有富余，负=超）
    payloads: list[PayloadEstimate] = field(default_factory=list)
    worst: str = ""               # 最逼近/超容量的载荷路径
    evidence: list[str] = field(default_factory=list)
    note: str = ""

    @property
    def is_over(self) -> bool:
        """是否超出介质容量（verdict 为 OVER_CAPACITY，打包后会被截断）。"""
        return self.verdict == "OVER_CAPACITY"

    def to_dict(self) -> dict:
        """序列化 PackCheckVerdict 为字典（附带 is_over 判定，供 JSON 输出）。"""
        d = asdict(self)
        d["is_over"] = self.is_over
        return d


def estimate_payload(path: str) -> PayloadEstimate:
    """估算单个载荷的打包前声明大小（ext4 用逻辑尺寸）。"""
    est = PayloadEstimate(path=path)
    try:
        est.physical_bytes = os.path.getsize(path)
    except OSError as e:
        est.note = f"无法 stat {path}: {e}"
        est.declared_bytes = 0
        return est

    stats = read_ext4_superblock(path)
    if stats is not None and stats.total_blocks > 0:
        est.is_ext4 = True
        # ext4 逻辑尺寸 = 总块 × 块大小（这才是 ISO 记录/落盘会用的大小）
        est.declared_bytes = stats.total_blocks * stats.block_size
        if est.physical_bytes < est.declared_bytes:
            est.is_sparse = True
            est.note = (f"ext4 稀疏/预分配：物理 {est.physical_bytes} "
                        f"< 逻辑 {est.declared_bytes}（{est.declared_bytes // (1024*1024)} MiB）")
        else:
            est.note = f"ext4 逻辑 {est.declared_bytes} 字节"
    else:
        # 非 ext4 / 读不出 superblock：保守按物理大小（不漏判"物理就超了"）
        est.declared_bytes = est.physical_bytes
        est.note = "非 ext4 或无 superblock，按物理大小估算"
    return est


def collect_payloads(tree_dir: str) -> list[str]:
    """递归收集 ISO 目录树里的载荷文件（排除引导小文件可选，默认全收）。"""
    out: list[str] = []
    if not os.path.isdir(tree_dir):
        return out
    for root, _dirs, files in os.walk(tree_dir):
        for fn in files:
            out.append(os.path.join(root, fn))
    return out


def check(
    tree_dir: str,
    media_capacity_bytes: int,
    sector_size: int = 512,
) -> PackCheckVerdict:
    """打包前预检：树内所有载荷声明大小之和 + 开销 vs 介质容量。"""
    rep = PackCheckVerdict(media_capacity=media_capacity_bytes)
    if media_capacity_bytes <= 0:
        rep.verdict = "UNKNOWN"
        rep.evidence.append("介质容量 ≤ 0，无法判定")
        return rep

    paths = collect_payloads(tree_dir)
    if not paths:
        rep.verdict = "UNKNOWN"
        rep.evidence.append(f"目录树为空或不存在：{tree_dir}")
        return rep

    total = 0
    worst_eff = 0
    for p in paths:
        est = estimate_payload(p)
        rep.payloads.append(est)
        total += est.effective_bytes
        rep.evidence.append(
            f"  {os.path.relpath(p, tree_dir)}: 物理 {est.physical_bytes}"
            f" / 声明 {est.declared_bytes}"
            + ("（稀疏）" if est.is_sparse else "")
        )
        if est.effective_bytes > worst_eff:
            worst_eff = est.effective_bytes
            rep.worst = p

    rep.estimated_total = total + _ISO_OVERHEAD
    rep.est_sectors = (rep.estimated_total + sector_size - 1) // sector_size
    rep.media_sectors = media_capacity_bytes // sector_size
    rep.margin_bytes = media_capacity_bytes - rep.estimated_total

    if rep.estimated_total <= media_capacity_bytes:
        rep.verdict = "OK"
        rep.note = (f"估算 {rep.estimated_total // (1024*1024)} MiB ≤ 介质 "
                    f"{media_capacity_bytes // (1024*1024)} MiB，"
                    f"余量 {rep.margin_bytes // (1024*1024)} MiB")
        rep.evidence.append(f"  合计估算 {rep.estimated_total} + 开销 {_ISO_OVERHEAD}")
    else:
        rep.verdict = "OVER_CAPACITY"
        over = rep.estimated_total - media_capacity_bytes
        rep.note = (f"估算 {rep.estimated_total}（{rep.est_sectors} 扇区）> 介质 "
                    f"{media_capacity_bytes}（{rep.media_sectors} 扇区），"
                    f"超 {over} 字节（{over // (1024*1024)} MiB）—— 打包后会被截断")
        rep.evidence.append(
            f"  ✗ 最重载荷 {rep.worst}（声明 {worst_eff} 字节）是主要贡献项"
        )
    return rep


def shell_env(rep: PackCheckVerdict) -> str:
    """KEY=VALUE 机读契约（供打包脚本 / CI 侧 grep 消费）。"""
    out = [
        f"PCK_VERDICT={rep.verdict}",
        f"PCK_IS_OVER={1 if rep.is_over else 0}",
        f"PCK_MEDIA_CAPACITY={rep.media_capacity}",
        f"PCK_EST_TOTAL={rep.estimated_total}",
        f"PCK_EST_SECTORS={rep.est_sectors}",
        f"PCK_MEDIA_SECTORS={rep.media_sectors}",
        f"PCK_MARGIN={rep.margin_bytes}",
        f"PCK_WORST={rep.worst}",
        f"PCK_NOTE={rep.note}",
    ]
    return "\n".join(out)


def format_report(rep: PackCheckVerdict) -> str:
    """Format PackCheckVerdict as human-readable pass/fail report.    """
    icon = {"OK": "✓", "OVER_CAPACITY": "✗"}.get(rep.verdict, "?")
    lines = [
        "=" * 52,
        f"ISO 打包侧预检（core/iso_packcheck）  {icon} {rep.verdict}",
        "=" * 52,
        f"  介质容量: {rep.media_capacity} 字节（{rep.media_sectors} × 512 扇区）",
    ]
    for e in rep.evidence:
        lines.append(f"  {e}")
    if rep.note:
        lines.append(f"  结论: {rep.note}")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(
        prog="python3 -m core.iso_packcheck",
        description="ISO 打包侧预检：打包前估算载荷声明大小 vs 介质容量（零依赖）")
    ap.add_argument("tree", help="ISO 目录树根目录（xorriso 的输入树）")
    ap.add_argument("--media", type=int, default=0,
                    help="介质容量字节（0=用 --preset）")
    ap.add_argument("--preset", default="", choices=sorted(MEDIA_PRESETS.keys()),
                    help="介质档位预设（未给 --media 时生效）")
    ap.add_argument("--sector-size", type=int, default=512, help="扇区字节（默认 512）")
    ap.add_argument("--shell", action="store_true", help="输出 KEY=VALUE 契约")
    args = ap.parse_args(argv)

    cap = args.media
    if cap <= 0:
        if args.preset:
            cap = MEDIA_PRESETS[args.preset]
        else:
            print("需给 --media <字节> 或 --preset <档位>", file=sys.stderr)
            return 2

    rep = check(args.tree, cap, sector_size=args.sector_size)
    if args.shell:
        print(shell_env(rep))
    else:
        print(format_report(rep))
    return 0 if rep.verdict == "OK" else (1 if rep.is_over else 2)


if __name__ == "__main__":
    sys.exit(main())
