#!/usr/bin/env python3
"""
core/partitioning.py — 分区计划生成与执行（安全护栏 + dry-run）
=============================================================

安装器默认 **dry-run**：只生成"分区执行计划"（JSON 化的 parted 命令序列），
不真正落盘。只有 `execute()` 且 `allow_write=True` 且目标盘通过护栏时才执行。

布局（默认，参考 openKylin 安装器的典型布局）：
  - 全盘安装（wipe，需二次确认）：
      p1 EFI System  512M  vfat   /boot/efi
      p2 根分区      剩余  ext4   /
  - 自定义（保留现有分区）：
      用户勾选目标分区 → 格式化 → 挂载点
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from typing import Optional

from . import hardware


@dataclass
class PartitionPlan:
    disk: str
    layout: str            # "wipe" | "custom"
    efi: bool = True
    actions: list = field(default_factory=list)   # 每条: {op, part, ...}
    mount_table: dict = field(default_factory=dict)  # part -> "/boot/efi","/"
    efi_size_mb: int = 512
    # 执行相关
    dry_run: bool = True
    log: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    def save(self, path: str) -> None:
        with open(path, "w") as f:
            json.dump(self.to_dict(), f, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# 护栏
# ---------------------------------------------------------------------------
def _guard(disk: hardware.Disk) -> Optional[str]:
    """返回拦截原因；None 表示允许。"""
    if disk.is_system_disk:
        return f"系统盘 {disk.name}：{disk.guardrail}"
    if disk.is_media_disk:
        return f"安装介质 {disk.name}：{disk.guardrail}"
    return None


def make_plan(disk_name: str, disks: list[hardware.Disk],
              layout: str = "wipe", dry_run: bool = True,
              efi: bool = True) -> PartitionPlan:
    """为目标盘生成分区计划（不执行）。"""
    d = next((x for x in disks if x.name == disk_name), None)
    if d is None:
        raise ValueError(f"找不到磁盘 {disk_name}")
    reason = _guard(d)
    if reason:
        raise PermissionError(reason)

    plan = PartitionPlan(disk=disk_name, layout=layout, efi=efi, dry_run=dry_run)

    if layout == "wipe":
        # 全盘：删所有旧分区 → 建 EFI + 根
        plan.actions.append({"op": "wipe", "disk": disk_name})
        start = 1
        if efi:
            plan.actions.append({
                "op": "mkpart", "label": "EFI System", "fs": "fat32",
                "start": "1", "end": f"{plan.efi_size_mb}M",
                "mount": "/boot/efi",
            })
            plan.mount_table[f"{disk_name}1"] = "/boot/efi"
            start = 2
        plan.actions.append({
            "op": "mkpart", "label": "root", "fs": "ext4",
            "start": f"{plan.efi_size_mb + 1}M" if efi else "1",
            "end": "100%", "mount": "/",
        })
        plan.mount_table[f"{disk_name}{start}"] = "/"
    else:  # custom
        # 由调用方填 plan.actions（保留分区 / 格式化指定分区）
        for par in d.partitions:
            plan.mount_table.setdefault(par.name, "")

    return plan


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
            part_type = "efi" if a.get("fs") == "fat32" else "primary"
            cmd = f"mkpart {a.get('label','')}"
            if a.get("fs") == "fat32":
                cmd += " efi"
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
    # 护栏复检（防止计划被手工篡改）
    disks = hardware.detect()
    d = next((x for x in disks if x.name == disk), None)
    if d is None:
        plan.log.append(f"✗ 目标盘 {disk} 已不存在")
        return plan
    reason = _guard(d)
    if reason:
        plan.log.append(f"✗ 护栏拦截：{reason}")
        return plan

    if plan.dry_run or not allow_write:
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
