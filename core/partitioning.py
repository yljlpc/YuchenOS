#!/usr/bin/env python3
"""
core/partitioning.py — 分区计划生成与执行（安全护栏 + dry-run）
=============================================================

安装器默认 **dry-run**：只生成"分区执行计划"（JSON 化的 parted 命令序列），
不真正落盘。只有 `execute()` 且 `allow_write=True` 且目标盘通过护栏时才执行。

布局（默认，参考 openKylin 安装器的典型布局）：
  - wipe（全盘，需二次确认）：
      p1 EFI System  512M  vfat   /boot/efi
      p2 root         剩余  ext4   /
      （可选）p3 swap     N     swap   [SWAP]
  - hbsplit（home 分离）：
      p1 EFI System  512M  vfat   /boot/efi
      p2 root         N%    ext4   /
      p3 home        剩余   ext4   /home
      （可选）p4 swap     N     swap   [SWAP]
  - custom（保留现有分区）：
      用户勾选目标分区 → 格式化 → 挂载点
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field

from . import hardware


@dataclass
class PartitionPlan:
    disk: str
    layout: str            # "wipe" | "hbsplit" | "custom"
    efi: bool = True
    actions: list = field(default_factory=list)   # 每条: {op, part, ...}
    mount_table: dict = field(default_factory=dict)  # part -> "/boot/efi","/"
    efi_size_mb: int = 512
    # 扩展选项
    root_fs: str = "ext4"       # ext4 | btrfs
    swap_size: str = ""         # "0" | "auto" | "2G" | "4G" | "8G" | "<N>G"
    home_pct: int = 70          # hbsplit 模式下根分区百分比（剩给 home）
    encrypted: bool = False      # 启用 LUKS2 全盘加密（仅加密根分区）
    use_ab_partition: bool = False  # A/B 分区回滚（参照 deepin v25）
    # 执行相关
    dry_run: bool = True
    log: list = field(default_factory=list)

    def to_dict(self) -> dict:
        """Serialize PartitionPlan to dict for JSON serialization."""
        return asdict(self)

    def save(self, path: str) -> None:
        """Persist PartitionPlan to JSON file for later resume or audit."""
        with open(path, "w") as f:
            json.dump(self.to_dict(), f, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# 护栏
# ---------------------------------------------------------------------------
def _guard(disk: hardware.Disk) -> str | None:
    """返回拦截原因；None 表示允许。

    ⚠ 三类都必须拦：系统盘 / 安装介质盘 / **使用中的盘**。
    历史上 hardware.detect() 已在第三类上打了 is_in_use 标记，但本函数
    只消费了前两个 —— 结果「非系统盘但挂着活动挂载点」的盘能绕过护栏
    被写盘。三个判断缺一不可。
    """
    if disk.is_system_disk:
        return f"系统盘 {disk.name}：{disk.guardrail}"
    if disk.is_media_disk:
        return f"安装介质 {disk.name}：{disk.guardrail}"
    if disk.is_in_use:
        return f"使用中的磁盘 {disk.name}：{disk.guardrail}"
    return None


def make_plan(disk_name: str, disks: list[hardware.Disk],
              layout: str = "wipe", dry_run: bool = True,
              efi: bool = True, root_fs: str = "ext4",
              swap_size: str = "", home_pct: int = 70,
              encrypted: bool = False,
              use_ab_partition: bool = False) -> PartitionPlan:
    """为目标盘生成分区计划（不执行）。

    参数：
        disk_name  目标整盘名，如 sda
        disks      hardware.detect() 返回的列表
        layout     "wipe" | "hbsplit" | "custom"
        root_fs    "/" 的分区文件系统，ext4 或 btrfs
        swap_size  "0"(无), "auto"(按内存自动), "<N>G"(固定大小)
        home_pct   hbsplit 模式下根分区占可用空间的百分比（不含 EFI/Swap）
        encrypted  启用 LUKS2 全盘加密（仅加密根分区，EFI/swap 不加密）
    """
    d = next((x for x in disks if x.name == disk_name), None)
    if d is None:
        raise ValueError(f"找不到磁盘 {disk_name}")
    reason = _guard(d)
    if reason:
        raise PermissionError(reason)

    plan = PartitionPlan(
        disk=disk_name, layout=layout, efi=efi,
        root_fs=root_fs, swap_size=swap_size,
        home_pct=home_pct, encrypted=encrypted,
        use_ab_partition=use_ab_partition, dry_run=dry_run,
    )

    if layout == "wipe" and use_ab_partition:
        _build_ab_partition(plan, disk_name, d.size_bytes)
    elif layout == "wipe":
        _build_wipe(plan, disk_name, d.size_bytes)
    elif layout == "hbsplit":
        _build_hbsplit(plan, disk_name, d.size_bytes)
    elif layout == "alongside":
        _build_alongside(plan, disk_name, d)
    else:  # custom
        for par in d.partitions:
            plan.mount_table.setdefault(par.name, "")

    return plan


# ---------------------------------------------------------------------------
# 布局构建器
# ---------------------------------------------------------------------------
def _resolve_swap_size(disk_bytes: int) -> str:
    """根据总盘容量给出合理的默认 swap 建议。"""
    size_gb = disk_bytes / (1024 ** 3)
    if size_gb < 64:
        return "4G"
    if size_gb < 256:
        return "8G"
    return "16G"


def _parse_swap(swap_size: str, disk_bytes: int) -> str | None:
    """解析 swap_size 参数为 parted end spec 字符串，无则返回 None。"""
    if not swap_size or swap_size == "0":
        return None
    if swap_size == "auto":
        return _resolve_swap_size(disk_bytes)
    # 已形如 "2G"、"4G"、"16G"
    if swap_size.upper().endswith("G"):
        try:
            int(swap_size[:-1])
            return swap_size
        except ValueError:
            pass
    raise ValueError(f"非法 swap_size: {swap_size!r}，应为 0/auto/<N>G")


def _add_efi_action(plan: PartitionPlan, disk_name: str) -> int:
    """添加 EFI 分区 action，返回下一个分区序号。"""
    plan.actions.append({
        "op": "mkpart", "label": "EFI System", "fs": "fat32",
        "start": "1", "end": f"{plan.efi_size_mb}M",
        "mount": "/boot/efi",
    })
    plan.mount_table[f"{disk_name}1"] = "/boot/efi"
    return 2


def _build_wipe(plan: PartitionPlan, disk_name: str, disk_bytes: int = 0) -> None:
    """wipe 布局：EFI + root (+ 可选 swap)。"""
    plan.actions.append({"op": "wipe", "disk": disk_name})
    next_idx = _add_efi_action(plan, disk_name)

    # 加密模式下根分区不设 fs 类型——cryptsetup 在 install 阶段接管
    root_fs_type = "" if plan.encrypted else plan.root_fs
    # 可选 swap
    swap_end = _parse_swap(plan.swap_size, disk_bytes)
    root_start = f"{plan.efi_size_mb + 1}M"
    if swap_end:
        # swap 放根之后：root <root_start> <swap_end_of_root>, swap <start_of_swap> 100%
        # 简化：swap 放最后，root 占可用空间直到 100% - swap
        # parted 不支持相对位置，用简单策略：swap 占最后 X G，其余给 root
        swap_gb = int(swap_end[:-1])
        plan.actions.append({
            "op": "mkpart", "label": "root", "fs": root_fs_type,
            "start": root_start, "end": f"-{swap_gb}G", "mount": "/",
        })
        plan.mount_table[f"{disk_name}{next_idx}"] = "/"
        plan.actions.append({
            "op": "mkpart", "label": "swap", "fs": "linux-swap",
            "start": f"-{swap_gb}G", "end": "100%", "mount": "[SWAP]",
        })
        plan.mount_table[f"{disk_name}{next_idx + 1}"] = "[SWAP]"
    else:
        plan.actions.append({
            "op": "mkpart", "label": "root", "fs": root_fs_type,
            "start": root_start, "end": "100%", "mount": "/",
        })
        plan.mount_table[f"{disk_name}{next_idx}"] = "/"


def _build_hbsplit(plan: PartitionPlan, disk_name: str, disk_bytes: int = 0) -> None:
    """hbsplit 布局：EFI + root(N%) + home(剩余) (+ 可选 swap)。

    parted 分区顺序很重要：先定义的分区在磁盘前端，后定义的在后端。
    策略：EFI | root | home | swap(最后)
    """
    plan.actions.append({"op": "wipe", "disk": disk_name})
    next_idx = _add_efi_action(plan, disk_name)

    pct = max(10, min(90, plan.home_pct))
    root_end_spec = f"{pct}%"
    # 加密模式下 root 不设 fs 类型（cryptsetup 接管），home 仍用 root_fs
    root_fs_type = "" if plan.encrypted else plan.root_fs

    # 无 swap：EFI | root(1..pct%) | home(pct%..100%)
    swap_end = _parse_swap(plan.swap_size, disk_bytes)
    if not swap_end:
        # 简单布局：root 占前 pct%，home 占后 (100-pct)%
        plan.actions.append({
            "op": "mkpart", "label": "root", "fs": root_fs_type,
            "start": f"{plan.efi_size_mb + 1}M", "end": root_end_spec, "mount": "/",
        })
        plan.mount_table[f"{disk_name}{next_idx}"] = "/"
        plan.actions.append({
            "op": "mkpart", "label": "home", "fs": plan.root_fs,
            "start": root_end_spec, "end": "100%", "mount": "/home",
        })
        plan.mount_table[f"{disk_name}{next_idx + 1}"] = "/home"
        return

    # 有 swap：EFI | root(1..X%) | home(X%..Y G) | swap(Y G..100%)
    swap_gb = int(swap_end[:-1])
    # 为保证 home 至少有 10% 空间，调整 root 比例
    effective_root_pct = max(10, min(80, pct))
    home_start_spec = f"{effective_root_pct}%"
    # home 和 swap 的分界点：需要保证 home 非空
    # 简化策略：swap 固定放末尾 swap_gb G，home 从 effective_root_pct% 到 -swap_gb G
    # 如果分区太小（home < 1GB），降级为无 home 布局
    plan.actions.append({
        "op": "mkpart", "label": "root", "fs": root_fs_type,
        "start": f"{plan.efi_size_mb + 1}M", "end": home_start_spec, "mount": "/",
    })
    plan.mount_table[f"{disk_name}{next_idx}"] = "/"
    plan.actions.append({
        "op": "mkpart", "label": "home", "fs": plan.root_fs,
        "start": home_start_spec, "end": f"-{swap_gb}G", "mount": "/home",
    })
    plan.mount_table[f"{disk_name}{next_idx + 1}"] = "/home"
    plan.actions.append({
        "op": "mkpart", "label": "swap", "fs": "linux-swap",
        "start": f"-{swap_gb}G", "end": "100%", "mount": "[SWAP]",
    })
    plan.mount_table[f"{disk_name}{next_idx + 2}"] = "[SWAP]"


def _build_alongside(plan: PartitionPlan, disk_name: str,
                     d: "hardware.Disk") -> None:
    """alongside 布局：双系统共存（不抹除现有分区）。

    参照 openKylin v3.0 / deepin v25 alongside 模式：
    - 不执行 wipe（保留现有分区表）
    - 在空闲空间创建 EFI + root (+ 可选 swap)
    - EFI 分区复用现有 EFI System Partition（若有 vfat 分区）
    - root 占空闲空间的大部分
    """
    # 不 wipe：保留现有分区表
    # 找现有 EFI 分区（vfat/fat32），复用而非新建
    existing_efi = None
    for p in d.partitions:
        if p.fs_type in ("vfat", "fat32") and p.mount_point == "/boot/efi":
            existing_efi = p
            break

    if existing_efi:
        # 复用现有 EFI 分区，不新建
        plan.mount_table[f"{disk_name}{existing_efi.number}"] = "/boot/efi"
        next_idx = max(
            (p.number for p in d.partitions), default=0
        ) + 1
    else:
        # 无现有 EFI，在空闲空间创建
        next_idx = _add_efi_action(plan, disk_name)

    # root 分区占空闲空间
    root_fs_type = "" if plan.encrypted else plan.root_fs
    swap_end = _parse_swap(plan.swap_size, d.size_bytes)

    if swap_end:
        swap_gb = int(swap_end[:-1])
        plan.actions.append({
            "op": "mkpart", "label": "root", "fs": root_fs_type,
            "start": "100% - 50G",  # 留 50G 给 root，至少给 swap 留 swap_gb
            "end": f"-{swap_gb}G", "mount": "/",
        })
        plan.mount_table[f"{disk_name}{next_idx}"] = "/"
        plan.actions.append({
            "op": "mkpart", "label": "swap", "fs": "linux-swap",
            "start": f"-{swap_gb}G", "end": "100%", "mount": "[SWAP]",
        })
        plan.mount_table[f"{disk_name}{next_idx + 1}"] = "[SWAP]"
    else:
        plan.actions.append({
            "op": "mkpart", "label": "root", "fs": root_fs_type,
            "start": "100% - 50G", "end": "100%", "mount": "/",
        })
        plan.mount_table[f"{disk_name}{next_idx}"] = "/"


def _build_ab_partition(plan: PartitionPlan, disk_name: str,
                         disk_bytes: int = 0) -> None:
    """A/B 分区回滚布局（参照 deepin v25 全盘安装 A/B 分区）。

    deepin v25 全盘安装自动分配 A/B 分区：
    - EFI + A 分区（当前系统）+ B 分区（回退系统）+ [swap]
    - 更新时写入非活跃分区，成功后切换活跃分区
    - 失败时 GRUB 菜单回退到上一版本
    """
    plan.actions.append({"op": "wipe", "disk": disk_name})
    next_idx = _add_efi_action(plan, disk_name)

    root_fs_type = "" if plan.encrypted else plan.root_fs
    swap_end = _parse_swap(plan.swap_size, disk_bytes)

    if swap_end:
        swap_gb = int(swap_end[:-1])
        # EFI | A(50%) | B(50%-swap) | swap
        plan.actions.append({
            "op": "mkpart", "label": "system_a", "fs": root_fs_type,
            "start": f"{plan.efi_size_mb + 1}M", "end": "50%", "mount": "/",
        })
        plan.mount_table[f"{disk_name}{next_idx}"] = "/"
        plan.actions.append({
            "op": "mkpart", "label": "system_b", "fs": root_fs_type,
            "start": "50%", "end": f"-{swap_gb}G", "mount": "/.system_b",
        })
        plan.mount_table[f"{disk_name}{next_idx + 1}"] = "/.system_b"
        plan.actions.append({
            "op": "mkpart", "label": "swap", "fs": "linux-swap",
            "start": f"-{swap_gb}G", "end": "100%", "mount": "[SWAP]",
        })
        plan.mount_table[f"{disk_name}{next_idx + 2}"] = "[SWAP]"
    else:
        # EFI | A(50%) | B(50%)
        plan.actions.append({
            "op": "mkpart", "label": "system_a", "fs": root_fs_type,
            "start": f"{plan.efi_size_mb + 1}M", "end": "50%", "mount": "/",
        })
        plan.mount_table[f"{disk_name}{next_idx}"] = "/"
        plan.actions.append({
            "op": "mkpart", "label": "system_b", "fs": root_fs_type,
            "start": "50%", "end": "100%", "mount": "/.system_b",
        })
        plan.mount_table[f"{disk_name}{next_idx + 1}"] = "/.system_b"


def to_parted_commands(plan: PartitionPlan) -> list[str]:
    """把计划翻译成 parted 命令序列（供 dry-run 预览 / 真机执行）。"""
    cmds: list[str] = []
    dev = f"/dev/{plan.disk}"
    for a in plan.actions:
        op = a["op"]
        if op == "wipe":
            cmds.append(f"{dev}: mklabel gpt")
            # parted mklabel 即清整表
        elif op == "mkpart":
            cmd = f"mkpart {a.get('label','')}"
            fs = a.get("fs", "")
            if fs == "fat32":
                cmd += " efi"
            elif fs:
                # 非空 fs 类型才传给 parted（加密模式下 root 的 fs 为空）
                cmd += f" {fs}"
            cmd += f" {a['start']} {a['end']}"
            cmds.append(f"{dev}: {cmd.strip()}")
        else:
            cmds.append(f"# unknown op {op}")
    return cmds


def execute(plan: PartitionPlan, allow_write: bool = False) -> PartitionPlan:
    """
    执行分区。
      - dry_run=True   → 只生成 parted 命令预览，绝不写盘
      - dry_run=False 且 allow_write=True 且 护栏通过 → 调 parted 真写
    """
    disk = plan.disk
    # 预览模式（dry_run 或未授权写入）= 只出命令，不落盘
    preview_only = plan.dry_run or not allow_write

    # 护栏复检（防止计划被手工篡改）
    # ⚠ 顺序要点：护栏复检放在预览分支「之前」判断，但「预览模式只告警不阻断」。
    #   否则在探测不到真实盘的环境（live ISO / 合成盘 / 单元测试）下，
    #   预览会因「目标盘不存在」提前 return，用户根本看不到将要执行的命令。
    #   真写模式仍然严格拦截，护栏强度不变。
    disks = hardware.detect()
    d = next((x for x in disks if x.name == disk), None)
    guard_reason = f"目标盘 {disk} 不存在（可能已被拔出或改名）" if d is None else _guard(d)

    if guard_reason:
        if preview_only:
            plan.log.append(f"⚠ 护栏提示：{guard_reason}"
                            "（预览模式不阻断；真写时会被拒绝）")
        else:
            plan.log.append(f"✗ 护栏拦截：{guard_reason}")
            return plan

    if preview_only:
        plan.log.append("== DRY-RUN：以下为将执行的 parted 命令（未落盘）==")
        plan.log.extend(to_parted_commands(plan))
        plan.log.append("== 确认无误后，以 allow_write=True 重跑方可写入 ==")
        return plan

    # ---- 真写（仅在有设备节点的目标机）----
    import subprocess
    for cmd in to_parted_commands(plan):
        if cmd.startswith("# "):
            continue
        part, cstr = cmd.split(": ", 1)
        r = subprocess.run(["parted", "-s", part, cstr],
                           capture_output=True, text=True, check=False)
        plan.log.append(f"$ parted -s {part} {cstr} → rc={r.returncode}"
                        + (f" {r.stderr.strip()}" if r.stderr.strip() else ""))
    return plan
