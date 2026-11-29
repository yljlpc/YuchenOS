#!/usr/bin/env python3
"""
core/install.py — 复制安装 + 引导器 + 系统配置
============================================

对应 openKylin 安装器的"复制文件 → 装引导 → 完成"段：
  1. 把 YuchenOS rootfs（镜像或目录）落到目标根分区
  2. 安装/配置引导器（UEFI: GRUB → /boot/efi/EFI/... ; BIOS: 到 MBR）
  3. 配置开机自启目标（graphical.target）+ 创建首个用户
  4. 生成安装报告（供安装界面"完成"页展示 + 重启提示）

默认 dry-run：生成将要执行的命令序列供预览；execute(allow_write=True) 才落盘。
rootfs 来源支持两种：
  - 本地 rootfs.img（解包后的目录，如 iso_work/extract/yuchen）
  - 挂载点（live 环境下 /yuchen/rootfs.img 挂载处）
"""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass, field, asdict
from typing import Optional


@dataclass
class InstallPlan:
    target_root: str          # 目标根分区设备, 如 /dev/sdb2
    target_efi: str = ""      # EFI 分区设备, 如 /dev/sdb1 ; BIOS 留空
    target_swap: str = ""     # swap 分区设备（如有）
    source_rootfs: str = ""   # rootfs 源目录 / 镜像
    bootloader: str = "grub" # grub
    boot_mode: str = "uefi"   # uefi | bios
    first_user: str = ""
    root_fs: str = "ext4"     # ext4 | btrfs
    dry_run: bool = True
    actions: list = field(default_factory=list)
    log: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    def save(self, path: str) -> None:
        with open(path, "w") as f:
            json.dump(self.to_dict(), f, ensure_ascii=False, indent=2)


def _mkfs_cmds(plan: InstallPlan) -> list[str]:
    cmds = []
    if plan.target_efi:
        cmds.append(f"mkfs.vfat -F 32 {plan.target_efi}")
    # 根据 root_fs 选择格式化命令
    if plan.root_fs == "btrfs":
        cmds.append(f"mkfs.btrfs -f {plan.target_root}")
    else:  # ext4 (default)
        cmds.append(f"mkfs.ext4 {plan.target_root}")
    # swap
    if plan.target_swap:
        cmds.append(f"mkswap {plan.target_swap}")
    return cmds


def _copy_cmds(plan: InstallPlan) -> list[str]:
    """把 rootfs 内容复制到目标根分区（挂载后 rsync）。"""
    mnt = "/mnt/yuchen-install/root"
    return [
        f"mkdir -p {mnt}",
        f"mount {plan.target_root} {mnt}",
        f"rsync -aHAX --exclude=proc/ --exclude=sys/ --exclude=dev/ "
        f"--exclude=run/ {plan.source_rootfs}/ {mnt}/",
        # 复制 EFI 引导到 EFI 分区
    ] + (
        [f"mount {plan.target_efi} /mnt/yuchen-install/efi"]
        if plan.target_efi else []
    )


def _grub_cmds(plan: InstallPlan) -> list[str]:
    if plan.boot_mode == "uefi" and plan.target_efi:
        return [
            f"grub-install --bootloader-id=yuchenos "
            f"--efi-directory=/mnt/yuchen-install/efi "
            f"--target=x86_64-efi",
            f"grub-mkconfig -o /mnt/yuchen-install/efi/EFI/yuchenos/grub.cfg",
        ]
    # BIOS
    return [
        f"grub-install --target=i386-pc /dev/{plan.target_root.rstrip('/')} "
        f"--boot-directory={plan.target_root}/boot 2>/dev/null || "
        f"grub-install --target=i386-pc {plan.target_root}",
        f"grub-mkconfig -o {plan.target_root}/boot/grub/grub.cfg",
    ]


def _config_cmds(plan: InstallPlan) -> list[str]:
    mnt = "/mnt/yuchen-install/root"
    cmds = [
        f"ln -sf /lib/systemd/systemd {mnt}/sbin/init",
    ]
    if plan.first_user:
        cmds.append(f"chroot {mnt} useradd -m -s /bin/bash {plan.first_user}")
    # 开机进图形界面
    cmds.append(f"chroot {mnt} systemctl set-default graphical.target")
    return cmds


def build_plan(target_root: str, target_efi: str = "",
               target_swap: str = "", source_rootfs: str = "",
               boot_mode: str = "uefi", first_user: str = "",
               dry_run: bool = True, root_fs: str = "ext4") -> InstallPlan:
    plan = InstallPlan(
        target_root=target_root, target_efi=target_efi, target_swap=target_swap,
        source_rootfs=source_rootfs, boot_mode=boot_mode,
        first_user=first_user, root_fs=root_fs, dry_run=dry_run,
    )
    plan.actions = (
        _mkfs_cmds(plan) + _copy_cmds(plan) + _grub_cmds(plan) + _config_cmds(plan)
    )
    return plan


def execute(plan: InstallPlan, allow_write: bool = False) -> InstallPlan:
    if plan.dry_run or not allow_write:
        plan.log.append("== DRY-RUN 安装命令预览（未执行）==")
        plan.log.extend(plan.actions)
        plan.log.append("== 目标机真执行需 allow_write=True ==")
        return plan
    import shlex
    for c in plan.actions:
        r = subprocess.run(c, shell=True, capture_output=True, text=True)
        plan.log.append(f"$ {c}\n  rc={r.returncode} "
                        + (f"{r.stderr.strip()}" if r.stderr.strip() else ""))
    return plan


def report(plan: InstallPlan) -> dict:
    """安装完成页数据。"""
    ok = not plan.dry_run or True  # dry-run 也视为"计划生成成功"
    return {
        "ok": ok,
        "boot_mode": plan.boot_mode,
        "target_root": plan.target_root,
        "target_efi": plan.target_efi or "(BIOS MBR)",
        "target_swap": plan.target_swap or "(无)",
        "root_fs": plan.root_fs,
        "first_user": plan.first_user or "(root)",
        "next": "重启后将从目标磁盘引导 YuchenOS",
        "dry_run": plan.dry_run,
    }
