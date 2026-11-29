#!/usr/bin/env python3
"""
real_install.py — YuchenOS 真写安装执行器（带护栏预检，默认 dry-run）
=====================================================================

设计目标：
  在本机（无 root / 无 rootfs）可安全"演练"——生成完整命令序列 + 护栏预检结果，
  绝不落盘。拿到有 root、有 rootfs、有空闲目标盘的真机上，加 --execute 才真写。

安全护栏（预检失败即拒绝，退出码 2）：
  1. 非 root 且 --execute      → 拒绝（写整盘需要 root/CAP_MKNOD）
  2. 目标盘被护栏拦截          → 拒绝（系统盘 / Ventoy 介质 / 有活动挂载的盘）
  3. rootfs 源不存在（--execute）→ 拒绝（没有系统可复制）
  4. 目标盘有活动挂载          → 拒绝（wipe 会销毁数据）
  5. --execute 时二次确认       → 需输入目标盘名 + "CONFIRM WIPE" 才继续

用法：
  # 演练（默认，dry-run，只打印命令序列，安全）
  python3 real_install.py --disk sdc --rootfs /path/rootfs.img

  # 真写（需 root + rootfs 存在 + 目标盘空闲，危险）
  sudo python3 real_install.py --disk sdc --rootfs /yuchen/rootfs.img --execute

参数（可选）：
  --layout {wipe,hbsplit}    分区布局（默认 wipe）
  --fs {ext4,btrfs}          根文件系统（默认 ext4）
  --swap {auto,0,<N>G}      交换空间（默认 auto）
  --home-pct <10-90>        hbsplit 时 /home 占比（默认 70）
  --boot {uefi,bios}        引导模式（默认 uefi）
  --user <name>             首个用户（默认 yuchen）
"""

from __future__ import annotations

import argparse
import getpass
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from core import hardware, partitioning, install, wizard  # noqa: E402


# ---------------------------------------------------------------------------
# 预检
# ---------------------------------------------------------------------------
def _root() -> bool:
    return hasattr(os, "geteuid") and os.geteuid() == 0


def _precheck(disk_name: str, rootfs: str, execute: bool) -> tuple[bool, list[str]]:
    """返回 (ok, 护栏说明列表)。execute=True 时做全部硬性检查。"""
    issues: list[str] = []

    disks = hardware.detect()
    target = next((d for d in disks if d.name == disk_name), None)
    if target is None:
        issues.append(f"目标盘 {disk_name} 不存在")
        return False, issues

    # 护栏：系统盘 / 介质盘 / in-use
    if target.is_system_disk:
        issues.append(f"{disk_name} 是系统盘（{target.guardrail}）")
    if target.is_media_disk:
        issues.append(f"{disk_name} 是安装介质（{target.guardrail}）")
    if target.is_in_use:
        issues.append(f"{disk_name} 有活动挂载点（{', '.join(target.mountpoints)}），wipe 会销毁数据")
    if not target.usable():
        issues.append(f"{disk_name} 被护栏整体拦截：{target.guardrail}")

    # 活动挂载点兜底（即使护栏没标记）
    mounted_parts = [p for p in target.partitions if p.mountpoint]
    if mounted_parts:
        issues.append(f"{disk_name} 上仍有 {len(mounted_parts)} 个已挂载分区，需先卸载")

    # rootfs 源
    if execute and not os.path.exists(rootfs):
        issues.append(f"rootfs 源 {rootfs} 不存在（本机无系统可复制）")

    # 权限
    if execute and not _root():
        issues.append("非 root：写整盘需要 root / CAP_MKNOD，请用 sudo 运行")

    if execute and issues:
        return False, issues
    # dry-run 模式：仅把"拦截类"问题当作可提示项（允许演练打印命令）
    blocking = [i for i in issues if any(k in i for k in
              ("系统盘", "安装介质", "护栏", "活动挂载", "已挂载"))]
    if blocking:
        return False, blocking
    return True, issues


# ---------------------------------------------------------------------------
# 执行
# ---------------------------------------------------------------------------
def _run_step(cmd: str, log: list[str]) -> None:
    print(f"  $ {cmd}")
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True, check=False)
    tail = (r.stderr.strip() or r.stdout.strip())[:200]
    log.append(f"$ {cmd}\n  rc={r.returncode}" + (f" {tail}" if tail else ""))
    if r.returncode != 0:
        print(f"    ✗ rc={r.returncode} {tail}")
        raise SystemExit(f"步骤失败：{cmd}\n请检查目标盘是否仍满足护栏条件，勿强行继续。")


def main() -> int:
    ap = argparse.ArgumentParser(description="YuchenOS 真写安装执行器（默认 dry-run）")
    ap.add_argument("--disk", required=True, help="目标整盘名，如 sdc / nvme1n1")
    ap.add_argument("--rootfs", required=True, help="rootfs 源（解包目录或 rootfs.img 挂载点）")
    ap.add_argument("--layout", default="wipe", choices=["wipe", "hbsplit"])
    ap.add_argument("--fs", default="ext4", choices=["ext4", "btrfs"], dest="fs")
    ap.add_argument("--swap", default="auto", help="auto | 0 | <N>G")
    ap.add_argument("--home-pct", default="70", dest="home_pct")
    ap.add_argument("--boot", default="uefi", choices=["uefi", "bios"])
    ap.add_argument("--user", default="yuchen")
    ap.add_argument("--execute", action="store_true",
                    help="真正写盘（默认 dry-run 只预览）")
    args = ap.parse_args()

    # ---- 预检 ----
    print("=== 护栏预检 ===")
    ok, issues = _precheck(args.disk, args.rootfs, args.execute)
    for i in issues:
        print(f"  ⚠ {i}")
    if not ok:
        if args.execute:
            print("\n✗ 预检未通过，拒绝真写。请解决上述问题后重试。")
            return 2
        print("\n（dry-run 模式：目标盘当前不可作为安装目标，以下为演练命令序列）")

    # ---- 生成计划 ----
    # 目标盘若存在于真实硬件则用真实 Disk（含真实容量，影响 auto swap）；
    # 否则用 0 字节占位（演练模式，容量未知时 auto 退回最小 4G）
    target_disk = next((d for d in hardware.detect() if d.name == args.disk),
                       hardware.Disk(name=args.disk, size_bytes=0))
    plan = partitioning.make_plan(
        args.disk, [target_disk],
        layout=args.layout, efi=(args.boot == "uefi"),
        root_fs=args.fs, swap_size=args.swap, home_pct=int(args.home_pct),
    )
    part_cmds = partitioning.to_parted_commands(plan)
    root_dev = next((f"/dev/{k}" for k, v in plan.mount_table.items() if v == "/"),
                    f"/dev/{args.disk}2")
    efi_dev = next((f"/dev/{k}" for k, v in plan.mount_table.items()
                    if v == "/boot/efi"), "")
    swap_dev = next((f"/dev/{k}" for k, v in plan.mount_table.items()
                     if v == "[SWAP]"), "")
    ip = install.build_plan(
        target_root=root_dev, target_efi=efi_dev, target_swap=swap_dev,
        source_rootfs=args.rootfs, boot_mode=args.boot,
        first_user=args.user, root_fs=args.fs,
    )
    install_cmds = ip.actions

    all_cmds = [f"parted -s /dev/{args.disk} {c.split(': ',1)[-1]}"
                for c in part_cmds if not c.startswith("#")] + install_cmds

    # ---- 二次确认（仅 execute）----
    if args.execute:
        print("\n=== 高危：将 WIPE 目标盘并写入 YuchenOS ===")
        print(f"  目标盘：{args.disk}")
        print(f"  布局  ：{args.layout}  fs={args.fs}  swap={args.swap}  boot={args.boot}")
        print(f"  命令数：{len(all_cmds)} 条\n")
        confirm_disk = input(f"  输入目标盘名 {args.disk} 确认：").strip()
        if confirm_disk != args.disk:
            print("  盘名不符，已取消。")
            return 3
        confirm_word = input('  输入 "CONFIRM WIPE" 最终确认：').strip()
        if confirm_word != "CONFIRM WIPE":
            print("  未确认，已取消。")
            return 3

    # ---- 执行或预览 ----
    if args.execute:
        print("\n=== 开始真写 ===")
        log: list[str] = []
        try:
            for c in all_cmds:
                _run_step(c, log)
            print("\n✓ 全部步骤执行完成。请卸载临时挂载并重启验证。")
        except SystemExit as e:
            print(f"\n✗ 中断：{e}")
            return 4
    else:
        print("\n=== DRY-RUN 待执行命令序列（未落盘）===")
        for c in all_cmds:
            print(f"  {c}")
        print(f"\n共 {len(all_cmds)} 条。真机执行：sudo python3 real_install.py "
              f"--disk {args.disk} --rootfs {args.rootfs} --execute")

    return 0


if __name__ == "__main__":
    sys.exit(main())
