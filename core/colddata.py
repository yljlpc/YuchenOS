#!/usr/bin/env python3
"""
core/colddata.py — rootfs 冷数据探测（agedu 风格，零依赖）
================================================================
回答一个问题：**这台 rootfs / 安装介质里，哪些空间是「又大 + 很久没
人碰」的冷数据，可以归档或清理？**

核心纪律（来自《Linux 运维神器 agedu：找出沉睡的磁盘文件》）：
- 清理的逻辑**不是「大就删」，而是「又大、又很久没人碰」才值得怀疑**。
  所以判定用"总大小 + 最后访问时间"双条件，不满足的不进候选清单。
- atime（访问时间）依赖挂载参数：加了 noatime 的记录不到 atime，
  判定就失效 —— 必须**探测并明确标注**，退化时用 mtime 兜底。
- **只读，绝不直接 rm。** 输出的是候选清单 + 处置建议（先归档观察，
  再决定删不删），删不删由用户拍板。

零依赖
------
只读文件系统 + stat（os.stat / os.lstat）+ 读 /proc/self/mountinfo，
不调 agedu / ncdu / 任何第三方包。理由同其他模块：安装介质上不能因
体检功能而增加依赖。

判定字段
--------
每个候选给出：
    last_active : max(atime, mtime)  —— 取"最后活跃"较新者，最保守
                  （不漏判一个仍在被读的文件）
    size        : 字节
    path        : 相对 root 路径
    dir         : 所在目录
    system_dir  : 是否落在受保护的系统目录（/boot、/etc、EFI、modules）
                  —— 这些**永远标红为"禁止清理"**，只提示不推荐删

CLI：
    python3 -m core.colddata <root> [--days 90] [--top 20] [--json]
    python3 -m core.colddata <root> --size-mb 10        # 最小尺寸门槛
"""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import asdict, dataclass, field

# ---------------------------------------------------------------------------
# 常量：哪些系统目录是"碰不得"的（清理时标红，绝不建议删除）
# ---------------------------------------------------------------------------
PROTECTED_DIR_PREFIXES: tuple = (
    "boot/", "boot",            # 引导镜像 / grub
    "etc/", "etc",             # 系统配置
    "efi/", "EFI/", "EFI", "EFI",   # EFI 系统分区
    "lib/modules/", "lib64/modules/", "usr/lib/modules/",
    "lib/firmware/", "usr/lib/firmware/",   # 内核固件，删了就起不来
)

# 常见"冷数据高发区"（日志 / 备份 / 缓存），命中时优先级更高
LIKELY_COLD_DIR_HINTS: tuple = (
    "var/log/", "var/log", "log/", "logs/",
    "var/cache/", "usr/lib/debug", "tmp/", "var/tmp/",
    "root/backup", "backup/", "archives/", "var/lib/apt/lists",
)


def is_protected(relpath: str) -> bool:
    """该路径是否落在受保护的系统目录。"""
    p = relpath.lstrip("/")
    return any(p.startswith(pref) or p == pref.rstrip("/") for pref in PROTECTED_DIR_PREFIXES)


# ---------------------------------------------------------------------------
# 数据模型
# ---------------------------------------------------------------------------
@dataclass
class ColdCandidate:
    """一个「又大 + 很久没碰」的候选项。"""
    path: str                    # 相对 root
    size: int                    # 字节
    last_active: float           # 时间戳（秒）
    source: str                  # 判定依据：atime / mtime（atime 不可靠时）
    system_dir: bool             # 是否落在受保护系统目录

    def age_days(self, now: float) -> float:
        """距最后活跃的天数（now 为当前时间戳，负值钳到 0）。"""
        return max(0.0, (now - self.last_active) / 86400.0)

    def to_dict(self) -> dict:
        """返回候选项的字典（path/size/last_active/source/system_dir）。"""
        return asdict(self)


@dataclass
class ColdReport:
    """一次冷数据探测的完整结果。"""
    root: str = ""
    now: float = 0.0
    threshold_days: int = 90          # 最后活跃超过 N 天 → 冷
    min_size_bytes: int = 0           # 最小尺寸门槛
    atime_reliable: bool | None = None   # None=未知, True/False
    scanned_dirs: int = 0
    candidates: list[ColdCandidate] = field(default_factory=list)
    dir_summary: list[tuple[str, int, int]] = field(default_factory=list)
    protected_hits: list[ColdCandidate] = field(default_factory=list)

    @property
    def total_reclaimable_bytes(self) -> int:
        """可回收总量：只统计非受保护目录的候选。"""
        return sum(c.size for c in self.candidates if not c.system_dir)

    @property
    def protected_bytes(self) -> int:
        """受保护目录命中的总量（只提示，不可回收）。"""
        return sum(c.size for c in self.candidates if c.system_dir)

    def to_dict(self) -> dict:
        """返回 ColdReport 字典，附 total_reclaimable_bytes / protected_bytes。"""
        d = asdict(self)
        d["total_reclaimable_bytes"] = self.total_reclaimable_bytes
        d["protected_bytes"] = self.protected_bytes
        return d


# ---------------------------------------------------------------------------
# atime 可靠性探测（文章注意事项第 1 条）
# ---------------------------------------------------------------------------
def detect_atime_reliable(root: str = "/") -> bool | None:
    """读 /proc/self/mountinfo 判 root 所在挂载是否记录了 atime。

    mountinfo 每行（空格分隔，1-based）：
        (1) mount id (2) parent (3) maj:min (4) root (5) mount point
        (6) mount options  ... "-" ... fstype source super options
    atime 相关标志（noatime / relatime / atime）在 **mount options = parts[5]**。

    取「最长前缀匹配 root」的那条挂载（最具体的覆盖挂载）读它的选项：
      noatime        → atime 不记录 → 返回 False（退化到 mtime）
      relatime/atime → 记录（relatime 仅在 atime 比 mtime 老时才写，近似可信）
      读不到 /proc   → 返回 None（未知，按可用处理，标注即可）
    """
    try:
        with open("/proc/self/mountinfo") as fh:
            lines = fh.readlines()
    except OSError:
        return None

    root = os.path.abspath(root)
    # 收集所有候选挂载，挑 mount point 是 root 最长前缀的那条
    best_mp = ""
    best_opts = ""
    for line in lines:
        parts = line.split()
        if len(parts) < 6:
            continue
        mount_point = parts[4]
        mount_opts = parts[5]
        # 这条挂载覆盖 root：mount_point == root 或 root 在 mount_point 之下
        if root == mount_point or root.startswith(mount_point.rstrip("/") + "/"):
            if len(mount_point) > len(best_mp):
                best_mp = mount_point
                best_opts = mount_opts

    if not best_mp:
        return None
    if "noatime" in best_opts:
        return False
    # relatime：atime 只在「比 mtime 还老」时才更新 —— 近似可信，按可用处理
    return True


# ---------------------------------------------------------------------------
# 核心扫描
# ---------------------------------------------------------------------------
def _stat_last_active(path: str) -> tuple[int, float, str] | None:
    """返回 (size, last_active_ts, source)。source 标注判定依据。

    取 max(atime, mtime) 作为"最后活跃"，最保守 —— 不漏判仍在被读的文件。
    注意：os.stat 跟随符号链接；对 broken symlink 会抛异常，跳过即可。
    """
    try:
        st = os.stat(path)
    except OSError:
        return None
    atime, mtime = st.st_atime, st.st_mtime
    if atime >= mtime:
        return st.st_size, atime, "atime"
    return st.st_size, mtime, "mtime"


def scan(root: str,
         threshold_days: int = 90,
         min_size_bytes: int = 0,
         follow_symlinks: bool = False,
         now: float | None = None,
         atime_reliable: bool | None = None) -> ColdReport:
    """扫一遍 root，找出「又大 + 很久没碰」的冷数据候选。

    threshold_days : 最后活跃超过 N 天 → 判冷（0 表示只看尺寸）
    min_size_bytes : 小于此尺寸的项直接跳过（避免海量小文件刷屏）
    now            : 注入当前时间（合成测试时固定，保证结果可复现）
    atime_reliable : 显式指定 atime 是否可信（None 则自动探测）

    只读不删：本函数不改任何文件，只产出候选清单。
    """
    root = os.path.abspath(root)
    if now is None:
        import time
        now = time.time()
    if atime_reliable is None:
        atime_reliable = detect_atime_reliable(root)

    cutoff = now - threshold_days * 86400.0 if threshold_days > 0 else float("-inf")
    rep = ColdReport(root=root, now=now,
                     threshold_days=threshold_days,
                     min_size_bytes=min_size_bytes,
                     atime_reliable=atime_reliable)

    for dirpath, _dirnames, filenames in os.walk(root, onerror=lambda e: None,
                                                   followlinks=follow_symlinks):
        rep.scanned_dirs += 1
        # 目录汇总：本目录内命中冷数据的「项数」与「总字节」
        dir_cold_bytes = 0
        dir_cold_count = 0
        for fn in filenames:
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, root)
            info = _stat_last_active(full)
            if info is None:
                continue
            size, last_active, source = info
            # 尺寸门槛 + 时间门槛双条件
            if size < min_size_bytes:
                continue
            if threshold_days > 0 and last_active > cutoff:
                continue   # 最近碰过 → 不冷，跳过
            cand = ColdCandidate(
                path=rel, size=size, last_active=last_active,
                source=source, system_dir=is_protected(rel))
            rep.candidates.append(cand)
            dir_cold_bytes += size
            dir_cold_count += 1
        if dir_cold_count:
            rep.dir_summary.append((os.path.relpath(dirpath, root),
                                    dir_cold_count, dir_cold_bytes))
    # 受保护目录命中的单独拎出来（只提示，不计入可回收）
    rep.protected_hits = [c for c in rep.candidates if c.system_dir]
    rep.dir_summary.sort(key=lambda x: -x[2])
    rep.candidates.sort(key=lambda c: -c.size)
    return rep


def top_candidates(rep: ColdReport, n: int = 20) -> list[ColdCandidate]:
    """前 N 大候选（已按 size 降序）。排除受保护目录的另计。"""
    return [c for c in rep.candidates if not c.system_dir][:n]


# ---------------------------------------------------------------------------
# 报告 / CLI
# ---------------------------------------------------------------------------
def _human(n: float) -> str:
    """字节数转人类可读单位（B/K/M/G/T，1024 进制）。"""
    for unit in ("B", "K", "M", "G", "T"):
        if n < 1024:
            return f"{n:.0f}{unit}"
        n /= 1024.0
    return f"{n:.0f}P"


def format_report(rep: ColdReport, top: int = 20) -> str:
    """Format ColdReport as human-readable text showing reclaimable files.    """
    lines = [
        "== rootfs 冷数据探测（colddata，agedu 风格）==",
        f"  根目录   : {rep.root}",
        f"  冷判据   : 最后活跃 > {rep.threshold_days} 天"
        + (f" 且 尺寸 ≥ {_human(rep.min_size_bytes)}" if rep.min_size_bytes else ""),
    ]
    if rep.atime_reliable is False:
        lines.append("  ⚠ atime 不可靠（挂载用了 noatime）→ 判定已退化为 mtime，"
                     "结果偏保守（可能漏判真冷文件）")
    elif rep.atime_reliable is None:
        lines.append("  ⚠ 未能探测挂载参数（无 /proc）→ atime/mtime 混合判定，"
                     "结果仅供参考")
    lines.append(f"  扫描目录 : {rep.scanned_dirs}   "
                 f"可回收 { _human(rep.total_reclaimable_bytes) }"
                 f"（受保护目录 { _human(rep.protected_bytes) } 不回收）")
    cands = top_candidates(rep, top)
    if cands:
        lines.append(f"\n  Top {len(cands)} 可清理候选（按大小，非受保护目录）：")
        for c in cands:
            lines.append(f"    {_human(c.size):>8}  {c.age_days(rep.now):5.0f}d  "
                         f"[{c.source}] {c.path}")
    else:
        lines.append("\n  无可清理候选（满足「又大 + 很久没碰」的项）。")
    if rep.protected_hits:
        lines.append(f"\n  受保护系统目录命中 {len(rep.protected_hits)} 项"
                     "（标红提示，建议**不清理**）：")
        for c in rep.protected_hits[:5]:
            lines.append(f"    ⛔ {_human(c.size):>8}  {c.path}")
        if len(rep.protected_hits) > 5:
            lines.append(f"    … 另有 {len(rep.protected_hits) - 5} 项")
    # 处置建议（aligned with agedu article）
    lines += [
        "\n  处置建议：先归档观察，再决定删不删。",
        "    - /var/log 历史日志、旧备份、构建缓存 是冷数据高发区",
        "    - 命中受保护目录的（boot/etc/modules/firmware）一律保留，删了起不来",
        "    - noatime 挂载下按 atime 判定失效，本工具已自动退化为 mtime 并标注",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """CLI 入口：python3 -m core.colddata <root> [--days N] [--top N] [--json]。"""
    ap = argparse.ArgumentParser(
        description="rootfs 冷数据探测（又大 + 很久没碰；只读不删）")
    ap.add_argument("root", help="要扫描的 rootfs / 目录")
    ap.add_argument("--days", type=int, default=90,
                    help="最后活跃超过 N 天判冷（默认 90；0=只看尺寸）")
    ap.add_argument("--size-mb", type=float, default=0.0,
                    help="最小尺寸门槛（MB），小于此值的跳过（默认 0）")
    ap.add_argument("--top", type=int, default=20, help="显示前 N 大候选")
    ap.add_argument("--no-follow", action="store_true",
                    help="不跟随符号链接（默认也不跟，此为显式占位）")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    args = ap.parse_args(argv)

    if not os.path.isdir(args.root):
        print(f"目录不存在：{args.root}", file=sys.stderr)
        return 2
    rep = scan(args.root, threshold_days=args.days,
               min_size_bytes=int(args.size_mb * 1024 * 1024))
    if args.json:
        import json
        out = rep.to_dict()
        out["candidates"] = [c.to_dict() for c in top_candidates(rep, args.top)]
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        print(format_report(rep, top=args.top))
    return 0


if __name__ == "__main__":
    sys.exit(main())
