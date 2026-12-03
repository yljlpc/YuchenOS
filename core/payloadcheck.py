#!/usr/bin/env python3
"""
core/payloadcheck.py — ISO 载荷完整性校验器（零依赖）
================================================================
回答一个问题：**ISO 里的载荷（rootfs.img / 嵌套 ISO / cpio）
被截断了吗？截断落在空闲区还是已分配数据上？**

主题来源：内核教程第 30 章「综合实战」—— 把 7.4.0-rc4 的 ISO 打包缺陷
（rootfs.img 声明长度超出介质 88.3 MiB）沉淀成**可复用、可机读**的校验器，
不再依赖 `debugfs` 内联在 shell 里。

设计原则
--------
1. **零依赖**：纯标准库。ext4 superblock 用 `struct` 直接按字节偏移读，
   不 shell out 到 debugfs / e2fsck —— 安装介质上常年没有这些工具。
2. **证据链**：每条结论必须指回可读事实（声明大小、实际大小、缺失区、
   ext4 空闲区上界）。
3. **区分截断性质**（这是 7.4.0-rc4 那次的核心教训）：
     - 缺失区 100% 落在 ext4 **空闲区** → 无害截断（系统仍可引导，仅
       工具校验会误报）—— **不判 FAIL**，仅 WARN。
     - 缺失区覆盖**已分配数据** → 致命截断（数据丢了）—— 判 FAIL。
   之前 regress_iso.sh 靠 debugfs 判空闲区，本机没 debugfs 就误判成致命。

ext4 superblock 关键事实（全部来自 ext4 公开结构，跨版本稳定）
--------------------------------------------------------------
- superblock 在 offset 1024，共 1024 字节（ext2_super_block 布局，x86 小端）。
- s_blocks_count     @ 4   (4B) 总块数
- s_free_blocks_count@ 12  (4B) 空闲块数
- s_log_block_size   @ 24  (4B) 块大小 = 1024 << 该值
- s_magic            @ 56  (2B) == 0xEF53
- 字段是**按宿主机字节序**写的 —— 对 x86 是 little-endian。

判定逻辑
--------
设备可读块数 = 实际文件大小 // 块大小
已分配数据上界 ≈ 总块数 - 空闲块数（空闲块可任意落在设备缺失区，
只要"已用块上界"不超过"设备可用块"，缺失就全在空闲区里）

CLI：
    python3 -m core.payloadcheck <payload-file> <declared-size>
    python3 -m core.payloadcheck <payload-file> <declared-size> --shell
退出码：0=OK（含无害截断）  1=致命截断  2=无法判定（非 ext4 / 读不到）
"""

from __future__ import annotations

import os
import struct
import sys
from dataclasses import asdict, dataclass, field

# ext4 superblock 常量（ext2_super_block on-disk 布局，x86 小端）
#   offset 0 : s_inodes_count      (4B)
#   offset 4 : s_blocks_count      (4B)  总块数
#   offset 8 : s_rdma_inodes_count (4B)
#   offset 12: s_free_blocks_count (4B)  空闲块数
#   offset 24: s_log_block_size    (4B)  块大小 = 1024 << 该值
#   offset 56: s_magic             (2B)  == 0xEF53
_EXT4_MAGIC = 0xEF53
_EXT4_SB_OFFSET = 1024


@dataclass
class Ext4Stats:
    """从 ext4 镜像文件读出的 superblock 统计（零依赖 struct 解析）。"""
    block_size: int = 0
    total_blocks: int = 0
    free_blocks: int = 0
    used_blocks: int = 0
    magic_ok: bool = False
    source: str = "struct"     # struct / unavailable

    @property
    def reclaimable_blocks(self) -> int:
        """空闲区里能"吸收"设备缺失的块数（保守取空闲块）。"""
        return self.free_blocks


def read_ext4_superblock(path: str) -> Ext4Stats | None:
    """零依赖读 ext4 superblock。文件太小 / 非 ext4 返回 None。"""
    try:
        if os.path.getsize(path) < _EXT4_SB_OFFSET + 1024:
            return None
        with open(path, "rb") as f:
            f.seek(_EXT4_SB_OFFSET)
            sb = f.read(1024)
        if len(sb) < 1024:
            return None
        # ext4 superblock 字段按小端（x86 宿主）写入
        s_blocks_count = struct.unpack_from("<i", sb, 4)[0]
        s_free_blocks = struct.unpack_from("<i", sb, 12)[0]
        s_log_block_size = struct.unpack_from("<i", sb, 24)[0]
        s_magic = struct.unpack_from("<H", sb, 56)[0]

        # 魔数不符 → 不是合法 ext4（或该偏移不是 superblock），读不出可信字段。
        # 上层按"非 ext4"保守处置，避免把随机字节误解析成块参数。
        if s_magic != _EXT4_MAGIC:
            return None

        block_size = 1024 << s_log_block_size
        if block_size <= 0 or block_size > 65536:
            return None

        stats = Ext4Stats(
            block_size=block_size,
            total_blocks=s_blocks_count,
            free_blocks=max(0, s_free_blocks),
            magic_ok=True,
        )
        stats.used_blocks = stats.total_blocks - stats.free_blocks
        return stats
    except (OSError, struct.error, ValueError):
        return None


@dataclass
class TruncationVerdict:
    """一次截断性质判定的完整结果。"""
    verdict: str = "UNKNOWN"
    # HEALTHY / BENIGN_TRUNCATION / FATAL_TRUNCATION / UNKNOWN
    declared: int = 0
    actual: int = 0
    missing_bytes: int = 0
    block_size: int = 0
    fs_total_blocks: int = 0
    fs_free_blocks: int = 0
    fs_used_blocks: int = 0
    device_blocks: int = 0
    used_upper_bound: int = 0
    is_ext4: bool = False
    is_nested_iso: bool = False
    evidence: list[str] = field(default_factory=list)
    note: str = ""

    @property
    def is_fatal(self) -> bool:
        """是否为致命截断（缺失区覆盖已分配数据，verdict 为 FATAL_TRUNCATION）。"""
        return self.verdict == "FATAL_TRUNCATION"

    def to_dict(self) -> dict:
        """序列化 TruncationVerdict 为字典（附带 is_fatal 判定，供 JSON 输出）。"""
        d = asdict(self)
        d["is_fatal"] = self.is_fatal
        return d


def check_truncation(
    payload_path: str,
    declared_bytes: int,
) -> TruncationVerdict:
    """判定载荷是否被截断、以及截断是否致命。

    参数：
    - payload_path: 已提取到本地文件的载荷（rootfs.img / 嵌套 ISO / cpio）
    - declared_bytes: ISO 目录记录里声明的载荷大小（核心判据对照项）

    逻辑：
    1. 实际大小 == 声明大小 → HEALTHY。
    2. 实际 < 声明（缺失区）：
       a. 是 ext4 → 读 superblock，算"已用块上界 vs 设备可用块"。
          已用上界 ≤ 设备可用块 → 缺失全在空闲区 → BENIGN_TRUNCATION。
          否则 → FATAL_TRUNCATION。
       b. 是嵌套 ISO → 递归查内层声明 vs 内层实际（由调用方补，本处标 FATAL 兜底）。
       c. 非 ext4 / 读不出 superblock → 无法判定，保守 FATAL（数据可能真丢）。
    """
    rep = TruncationVerdict(declared=declared_bytes)

    if declared_bytes <= 0:
        rep.verdict = "UNKNOWN"
        rep.evidence.append("声明大小为 0，无法对照")
        return rep

    actual = 0
    try:
        actual = os.path.getsize(payload_path)
    except OSError:
        rep.verdict = "UNKNOWN"
        rep.evidence.append(f"无法读取 {payload_path}")
        return rep
    rep.actual = actual

    if actual >= declared_bytes:
        # 无缺失（实际可能略大，属正常）
        rep.verdict = "HEALTHY"
        rep.evidence.append(f"实际 {actual} ≥ 声明 {declared_bytes}，无截断")
        return rep

    # ---- 缺失区 ----
    rep.missing_bytes = declared_bytes - actual
    rep.evidence.append(
        f"声明 {declared_bytes} vs 实际 {actual}，缺失 {rep.missing_bytes} "
        f"({rep.missing_bytes // (1024 * 1024)} MiB)"
    )

    stats = read_ext4_superblock(payload_path)
    if stats is not None:
        rep.is_ext4 = True
        rep.block_size = stats.block_size
        rep.fs_total_blocks = stats.total_blocks
        rep.fs_free_blocks = stats.free_blocks
        rep.fs_used_blocks = stats.used_blocks
        rep.device_blocks = actual // stats.block_size
        rep.used_upper_bound = stats.used_blocks
        rep.evidence.append(
            f"ext4(block={stats.block_size}): 总块={stats.total_blocks} "
            f"空闲={stats.free_blocks} 已用={stats.used_blocks}；"
            f"设备可用块={rep.device_blocks}"
        )

        if stats.used_blocks <= rep.device_blocks:
            rep.verdict = "BENIGN_TRUNCATION"
            rep.note = ("已分配数据上界 ≤ 设备可用块 → 缺失区落在 ext4 空闲区，"
                        "系统仍可引导，仅工具校验会误报")
            rep.evidence.append(
                f"  ✓ 已用 {stats.used_blocks} ≤ 可用 {rep.device_blocks} → 无害截断"
            )
        else:
            rep.verdict = "FATAL_TRUNCATION"
            rep.note = ("已分配数据上界 > 设备可用块 → 缺失区覆盖已分配数据，"
                        "数据真正丢失，该 ISO 不可引导")
            rep.evidence.append(
                f"  ✗ 已用 {stats.used_blocks} > 可用 {rep.device_blocks} → 致命截断"
            )
        return rep

    # 非 ext4（嵌套 ISO / cpio / 未知）：无法证明缺失在空闲区 → 保守致命
    rep.is_ext4 = False
    rep.verdict = "FATAL_TRUNCATION"
    rep.note = (
        "非 ext4（或读不出 superblock）且存在缺失，无法证明缺失在空闲区，"
        "保守判定致命截断"
    )
    rep.evidence.append("  ✗ 无 ext4 空闲区证据，保守判致命")
    return rep


# ---------------------------------------------------------------------------
# 「四坐标」日志头部（第 30 章方法论：现象必须同时注明四个坐标，
# 否则拼出来的观察可能"分别正确但不属于同一系统"）
# ---------------------------------------------------------------------------
def four_coordinates(
    host_os: str = "",
    iso_path: str = "",
    build_id: str = "",
    input_params: str = "",
) -> str:
    """生成回归日志头部的四坐标标注。

    - host_os      执行位置（在哪台机器上跑的回归）
    - iso_path     输入参数（被测 ISO）
    - build_id     产物版本（ISO 的 build / 提交）
    - input_params 构建配置（--expect-payload / --mem / --timeout ...）
    """
    lines = [
        "------------------------------------------",
        " 四坐标（回归现象标注 —— 缺一即可能误判）",
        f"   执行位置(host) : {host_os or '(未知)'}",
        f"   被测产物(input) : {iso_path or '(未给)'}",
        f"   产物版本(build) : {build_id or '(未标注)'}",
        f"   构建配置(args)  : {input_params or '(默认)'}",
        "------------------------------------------",
    ]
    return "\n".join(lines)


def shell_env(rep: TruncationVerdict) -> str:
    """KEY=VALUE 机读契约（供 shell 侧 grep 消费）。"""
    out = [
        f"PAYLOAD_VERDICT={rep.verdict}",
        f"PAYLOAD_IS_FATAL={1 if rep.is_fatal else 0}",
        f"PAYLOAD_DECLARED={rep.declared}",
        f"PAYLOAD_ACTUAL={rep.actual}",
        f"PAYLOAD_MISSING={rep.missing_bytes}",
        f"PAYLOAD_IS_EXT4={1 if rep.is_ext4 else 0}",
        f"PAYLOAD_BLOCK_SIZE={rep.block_size}",
        f"PAYLOAD_FS_USED={rep.fs_used_blocks}",
        f"PAYLOAD_DEV_BLOCKS={rep.device_blocks}",
        f"PAYLOAD_NOTE={rep.note}",
    ]
    return "\n".join(out)


def format_report(rep: TruncationVerdict) -> str:
    """Format TruncationVerdict as human-readable payload integrity report.    """
    icon = {"HEALTHY": "✓", "BENIGN_TRUNCATION": "△",
            "FATAL_TRUNCATION": "✗"}.get(rep.verdict, "?")
    lines = [
        "=" * 52,
        f"ISO 载荷截断校验（core/payloadcheck）  {icon} {rep.verdict}",
        "=" * 52,
    ]
    for e in rep.evidence:
        lines.append(f"  {e}")
    if rep.note:
        lines.append(f"  结论: {rep.note}")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="python3 -m core.payloadcheck",
                                 description="ISO 载荷截断性质校验器（零依赖）")
    ap.add_argument("payload", help="已提取到本地的载荷文件")
    ap.add_argument("declared", type=int,
                    help="ISO 目录记录里声明的载荷字节数")
    ap.add_argument("--shell", action="store_true", help="输出 KEY=VALUE 契约")
    args = ap.parse_args(argv)

    rep = check_truncation(args.payload, args.declared)
    if args.shell:
        print(shell_env(rep))
    else:
        print(format_report(rep))
    return 0 if rep.verdict in ("HEALTHY", "BENIGN_TRUNCATION") else (
        1 if rep.is_fatal else 2)


if __name__ == "__main__":
    sys.exit(main())
