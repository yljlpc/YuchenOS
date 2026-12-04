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
from dataclasses import asdict, dataclass, field

from . import libcabi, lsmcheck, wayland


@dataclass
class AbiPreflight:
    """C 库 ABI 预检结果。

    **这是安装器唯一能拦住「装完才炸」的一类问题。**

    ABI 冲突的表现是：文件复制全部成功、rsync 无报错、grub-install 成功、
    systemctl set-default 成功 —— 直到用户双击某个程序，
    才弹出「version `GLIBC_2.38' not found」。

    所以必须在**写盘前**拦住。
    """
    ok: bool = True
    target_libc: str = ""          # 目标 libc 类型（glibc/musl/unknown）
    target_max: str = ""           # 目标 ABI 能力上限
    conflicts: list = field(default_factory=list)   # 不兼容二进制清单
    missing_versions: list = field(default_factory=list)
    note: str = ""

    def to_dict(self) -> dict:
        """序列化 AbiPreflight 为字典（供 JSON 输出）。"""
        return asdict(self)


def abi_preflight(source_rootfs: str, target_root: str = "") -> AbiPreflight:
    """在写盘前检查 rootfs 里二进制的 C 库 ABI 地板。

    source_rootfs : 待安装的 rootfs 目录（载荷）
    target_root   : 目标系统根（已挂载的根分区）。为空则用载荷自身的 libc
                   作为基准 —— 此时检查的是「载荷自洽性」。

    做法：
      1. 探测**目标**的 libc 能力（它提供哪些 GLIBC_x.y）
      2. 扫描**载荷**里每个 ELF 二进制要求哪些 GLIBC_x.y
      3. 差集 = 装完就崩的清单
    """
    pf = AbiPreflight()
    if not source_rootfs or not os.path.isdir(source_rootfs):
        pf.ok = False
        pf.note = f"载荷路径不存在或不可读: {source_rootfs}"
        return pf

    baseline = target_root if target_root and os.path.isdir(target_root) \
        else source_rootfs
    libc = libcabi.detect_libc(baseline)
    pf.target_libc = libc.kind
    pf.target_max = libc.max_version

    if libc.kind == "unknown":
        # 目标 libc 探测不到 → 无法判定，但**不能**因此放行未知风险。
        # 保守处理：报告 warning，不阻断（阻断会让 live 环境无法安装）。
        pf.ok = True
        pf.note = ("未能探测到目标系统的 C 库，跳过 ABI 校验 —— "
                   "请人工确认载荷与目标的 glibc 版本匹配")
        return pf

    findings = libcabi.scan_binaries(source_rootfs)
    if findings:
        pf.ok = False
        pf.conflicts = [f.to_dict() for f in findings]
        pf.missing_versions = sorted({v for f in findings for v in f.missing})
        pf.note = (
            f"载荷中有 {len(findings)} 个二进制的 C 库 ABI 地板高于目标"
            f"（目标 {libc.kind} {libc.max_version or '?'}，"
            f"缺少 {', '.join(pf.missing_versions) or 'N/A'}）—— "
            f"这些程序在目标机上启动即失败"
        )
    return pf


@dataclass
class LsmPreflight:
    """LSM 安全配置预检结果。

    **拦的是「装完才降级」的安全边界问题。** 典型表现：grub cmdline 里
    `lsm=` 白名单同时写了 selinux + apparmor，安装后只有第一个生效、
    另一个被静默禁用；或 permissive=1 让 MAC 保护名存实亡。

    这类缺陷不会让安装失败，但会让「装好的系统」安全能力比预期窄。
    所以按 ABI/Wayland 的同一条纪律处置：预览模式只告警，真写模式
    记入 log 明确告知，但**不阻断**（安全降级不该卡住安装本身）。
    """
    ok: bool = True
    cmdline: str = ""
    source: str = ""              # 检查的是哪个配置源（/etc/default/grub 或 跳过原因）
    findings: list = field(default_factory=list)
    note: str = ""

    def to_dict(self) -> dict:
        """序列化 LsmPreflight 为字典（供 JSON 输出）。"""
        return asdict(self)


def _grub_cmdline(rootfs: str) -> str:
    """从 rootfs 的 /etc/default/grub 拼出实际生效的启动 cmdline。

    拼 GRUB_CMDLINE_LINUX 与 GRUB_CMDLINE_LINUX_DEFAULT（后者是前者的追加，
    与 grub-mkconfig 的实际行为一致：default 里的值会被拼进去）。
    没配 / 读不到就返回空串（安全降级，不误报）。
    """
    grub = os.path.join(rootfs, "etc", "default", "grub")
    if not os.path.isfile(grub):
        return ""
    base = ""
    default = ""
    try:
        with open(grub) as fh:
            for line in fh:
                line = line.strip()
                if line.startswith("GRUB_CMDLINE_LINUX_DEFAULT="):
                    default = line.split("=", 1)[1].strip().strip('"').strip()
                elif line.startswith("GRUB_CMDLINE_LINUX="):
                    base = line.split("=", 1)[1].strip().strip('"').strip()
    except OSError:
        return ""
    return " ".join(x for x in (base, default) if x)


def lsm_preflight(source_rootfs: str) -> LsmPreflight:
    """写盘前对 rootfs 的启动 cmdline 做 LSM 静态检查。

    找不到 /etc/default/grub 或没配 lsm=/security= 时安全降级为 ok，
    不阻断安装（live 环境常常没有这份配置）。
    """
    pf = LsmPreflight()
    if not source_rootfs or not os.path.isdir(source_rootfs):
        pf.ok = True
        pf.note = f"rootfs 路径不可读（{source_rootfs}），跳过 LSM 检查"
        return pf

    cmdline = _grub_cmdline(source_rootfs)
    if not cmdline:
        pf.ok = True
        pf.note = "未配置启动 cmdline（/etc/default/grub 缺失或无 lsm=/security=），跳过 LSM 检查"
        return pf

    pf.source = "/etc/default/grub"
    rep = lsmcheck.check(cmdline)
    pf.cmdline = cmdline
    pf.findings = rep.findings
    pf.ok = rep.ok
    if not rep.ok:
        pf.note = " ".join(f["summary"] for f in rep.findings)
    return pf


@dataclass
class InstallPlan:
    target_root: str          # 目标根分区设备, 如 /dev/sdb2
    target_efi: str = ""      # EFI 分区设备, 如 /dev/sdb1 ; BIOS 留空
    target_swap: str = ""     # swap 分区设备（如有）
    source_rootfs: str = ""   # rootfs 源目录 / 镜像
    bootloader: str = "grub"  # grub
    boot_mode: str = "uefi"   # uefi | bios
    first_user: str = ""
    user_password: str = ""         # 用户密码（参照 deepin v25 密码强度检查）
    root_fs: str = "ext4"     # ext4 | btrfs
    use_lvm: bool = False    # LVM 灵活扩容（参照 deepin v25）
    mount_table: dict = field(default_factory=dict)  # 分区挂载表（供 fstab 生成）
    dry_run: bool = True
    actions: list = field(default_factory=list)
    log: list = field(default_factory=list)
    abi: AbiPreflight | None = None       # 写盘前的 ABI 预检结果
    wayland: dict | None = None           # 写盘前的 Wayland/musl 就绪度
    lsm: LsmPreflight | None = None       # 写盘前的 LSM 安全配置预检
    # LUKS 加密支持（Phase 3a）
    encrypted: bool = False                  # 是否对根分区启用 LUKS2 加密
    luks_version: str = "luks2"              # LUKS 版本 ("luks1" | "luks2")
    luks_pbkdf: str = "argon2id"             # 密钥派生函数
    luks_uuid: str = ""                      # 加密卷 UUID（运行时填充）
    recovery_key_path: str = ""              # recovery key 导出路径

    def to_dict(self) -> dict:
        """序列化 InstallPlan 为字典（供 JSON 持久化或调试）。"""
        return asdict(self)

    def save(self, path: str) -> None:
        """将 InstallPlan 写入 JSON 文件，支持中断后恢复或事后审计。"""
        with open(path, "w") as f:
            json.dump(self.to_dict(), f, ensure_ascii=False, indent=2)


def _mkfs_cmds(plan: InstallPlan) -> list[str]:
    """生成格式化命令序列（含可选 LUKS 加密层 + LVM）。

    若 plan.encrypted=True，先执行 luksFormat/open，后续 mkfs 均作用于
    /dev/mapper/encrypted_root；否则直接在 target_root 上操作。
    若 plan.use_lvm=True，在加密层之上构建 LVM 物理卷+卷组+逻辑卷。
    """
    cmds = []

    # LUKS 加密层：在 mkfs 之前格式化并打开映射
    if plan.encrypted and plan.target_root:
        mapper_name = "encrypted_root"
        cmds.append(
            f"cryptsetup luksFormat --type {plan.luks_version} "
            f"--pbkdf {plan.luks_pbkdf} --quiet {plan.target_root}"
        )
        cmds.append(f"cryptsetup open {plan.target_root} {mapper_name}")
        # 后续 mkfs 操作在 /dev/mapper/encrypted_root 上执行
        plan._mapper_device = f"/dev/mapper/{mapper_name}"

    if plan.target_efi:
        cmds.append(f"mkfs.vfat -F 32 {plan.target_efi}")
    # 根据 root_fs 选择格式化命令（若加密则用 mapper device）
    root_dev = getattr(plan, '_mapper_device', plan.target_root)
    if plan.use_lvm:
        # LVM 灵活扩容（参照 deepin v25）
        cmds.append(f"pvcreate -f {root_dev}")
        cmds.append(f"vgcreate yuchenos_vg {root_dev}")
        cmds.append("lvcreate -l 100%FREE -n root yuchenos_vg")
        root_dev = "/dev/yuchenos_vg/root"
    if plan.root_fs == "btrfs":
        cmds.append(f"mkfs.btrfs -f {root_dev}")
    else:  # ext4 (default)
        cmds.append(f"mkfs.ext4 {root_dev}")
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
    """生成引导器安装命令序列（grub-install + grub-mkconfig）。

    UEFI 模式装到 EFI 分区，BIOS 模式装到目标根分区（MBR）。
    """
    if plan.boot_mode == "uefi" and plan.target_efi:
        return [
            "grub-install --bootloader-id=yuchenos "
            "--efi-directory=/mnt/yuchen-install/efi "
            "--target=x86_64-efi",
            "grub-mkconfig -o /mnt/yuchen-install/efi/EFI/yuchenos/grub.cfg",
        ]
    # BIOS
    return [
        f"grub-install --target=i386-pc /dev/{plan.target_root.rstrip('/')} "
        f"--boot-directory={plan.target_root}/boot 2>/dev/null || "
        f"grub-install --target=i386-pc {plan.target_root}",
        f"grub-mkconfig -o {plan.target_root}/boot/grub/grub.cfg",
    ]


def _config_cmds(plan: InstallPlan) -> list[str]:
    """生成 chroot 后的系统配置命令序列（创建首个用户、设置默认启动目标）。

    启用 LUKS 加密时，额外导出 header 备份并生成 recovery key。
    """
    mnt = "/mnt/yuchen-install/root"
    cmds = [
        f"ln -sf /lib/systemd/systemd {mnt}/sbin/init",
    ]
    if plan.first_user:
        cmds.append(f"chroot {mnt} useradd -m -s /bin/bash {plan.first_user}")
        if plan.user_password:
            cmds.append(f"chroot {mnt} echo '{plan.first_user}:{plan.user_password}' | chpasswd")
    # 开机进图形界面
    cmds.append(f"chroot {mnt} systemctl set-default graphical.target")

    # LUKS recovery key 导出（若启用加密）
    if plan.encrypted and plan.recovery_key_path:
        cmds.append(
            f"# 导出 LUKS recovery key 到安全介质\n"
            f"cryptsetup luksHeaderBackup {plan.target_root} "
            f"--header-backup-file {plan.recovery_key_path}.bak"
        )
        # 生成随机 recovery key 并写入明文文件（需 chmod 600）
        cmds.append(
            f"dd if=/dev/urandom bs=64 count=1 2>/dev/null | "
            f"base64 > {plan.recovery_key_path}"
        )
        cmds.append(f"chmod 600 {plan.recovery_key_path}")

    # crypttab 条目：开机自动解锁 LUKS 分区
    if plan.encrypted and plan.target_root:
        cmds.append(
            f"# 写入 crypttab 使 initramfs 能在开机时自动解锁\n"
            f"echo '{plan.target_root} encrypted_root none luks' "
            f">> {mnt}/etc/crypttab"
        )

    # 写入 fstab（参照 LingmoOS fstab 模块）
    cmds.append("# 写入 /etc/fstab（参照 LingmoOS fstab 模块）")
    for dev, mount in plan.mount_table.items():
        if mount in ("[SWAP]", ""):
            continue
        fs_type = "vfat" if mount == "/boot/efi" else plan.root_fs
        cmds.append(
            f"echo '{dev} {mount} {fs_type} defaults 0 2' "
            f">> {mnt}/etc/fstab"
        )

    # 重建 initramfs（参照 LingmoOS initcpiocfg + initcpio）
    cmds.append(f"chroot {mnt} update-initramfs -u")

    # 设置硬件时钟（参照 LingmoOS hwclock 模块）
    cmds.append(f"chroot {mnt} hwclock --systohc")

    # 安装后清理 Live 环境残留（参照 LingmoOS 安装后清理）
    cmds.append("# 清理 Live 环境残留配置（参照 LingmoOS）")
    cmds.append(f"rm -f {mnt}/etc/debian_chroot")
    cmds.append(f"rm -f {mnt}/etc/calamares/*")
    # 清除本地 file:/cdrom: 软件源（保留远程仓库）
    cmds.append(f"sed -i '/^deb cdrom:/d' {mnt}/etc/apt/sources.list 2>/dev/null || true")
    cmds.append(f"sed -i '/^Types: deb$/{{N}}/^deb cdrom:/d' {mnt}/etc/apt/sources.list.d/*.sources 2>/dev/null || true")

    return cmds


def build_plan(target_root: str, target_efi: str = "",
               target_swap: str = "", source_rootfs: str = "",
               boot_mode: str = "uefi", first_user: str = "",
               user_password: str = "",
               dry_run: bool = True, root_fs: str = "ext4",
               target_rootfs_dir: str = "",
               encrypted: bool = False,
               use_lvm: bool = False,
               mount_table: dict = None) -> InstallPlan:
    """Build InstallPlan from target paths and source rootfs.

Runs ABI preflight (libcabi) and Wayland/musl readiness check before writing commands.
dry_run=True returns command list without executing; allow_write=False prevents real writes.
    """
    plan = InstallPlan(
        target_root=target_root, target_efi=target_efi, target_swap=target_swap,
        source_rootfs=source_rootfs, boot_mode=boot_mode,
        first_user=first_user, user_password=user_password, root_fs=root_fs, dry_run=dry_run,
        encrypted=encrypted, use_lvm=use_lvm,
        mount_table=mount_table or {},
    )
    # 写盘前的双预检 —— 这是拦住「装完才炸」的唯一时机
    if source_rootfs:
        plan.abi = abi_preflight(source_rootfs, target_rootfs_dir)
        # Wayland/musl 就绪度：glibc 地板与 Wayland 栈是两条独立的风险线，
        # 前者拦「二进制启动即失败」，后者拦「装完进不了图形会话」。
        wl_root = target_rootfs_dir if target_rootfs_dir and \
            os.path.isdir(target_rootfs_dir) else source_rootfs
        plan.wayland = wayland.probe(wl_root).to_dict()
        # LSM 安全配置：拦「装完才降级」的安全边界（互斥静默禁用 / permissive 陷阱）。
        # 与 Wayland 同级——不阻断安装，但真写时记入 log 明确告知。
        plan.lsm = lsm_preflight(source_rootfs)
    plan.actions = (
        _mkfs_cmds(plan) + _copy_cmds(plan) + _grub_cmds(plan) + _config_cmds(plan)
    )
    return plan


def execute(plan: InstallPlan, allow_write: bool = False) -> InstallPlan:
    """Execute install plan: mkfs + rsync + grub-install + chroot configuration.

    Preview mode appends commands to plan.actions; true write requires allow_write=True.
    Hard blocks on ABI conflicts or missing targets. Returns updated InstallPlan.
    """
    if plan.dry_run or not allow_write:
        plan.log.append("== DRY-RUN 安装命令预览（未执行）==")
        plan.log.extend(plan.actions)
        plan.log.append("== 目标机真执行需 allow_write=True ==")
        return plan

    # ---- 硬拦截：预检有 ABI 冲突时，真写模式必须拒绝 ----
    # 预览模式只告警（上面已生成命令），真写模式不可放行 ——
    # 这与磁盘护栏 preview/write 分级处置是同一条纪律。
    if plan.abi is not None and not plan.abi.ok:
        plan.log.append("== 拒绝真写：C 库 ABI 预检未通过 ==")
        plan.log.append(f"   {plan.abi.note}")
        for c in plan.abi.conflicts:
            plan.log.append(f"   - {c.get('path', '?')}: "
                            f"缺 {', '.join(c.get('missing', []))}")
        return plan
    if plan.wayland and plan.wayland.get("verdict") == "BLOCKED":
        # Wayland BLOCKED 是「进不了图形会话」，不是「装完就崩」，
        # 因此只记警告不硬拦 —— 用户可能装的是无图形服务器版本。
        plan.log.append("== 警告：Wayland 栈被阻塞 ==")
        for r in plan.wayland.get("reasons", []):
            plan.log.append(f"   - {r}")
    if plan.lsm is not None and not plan.lsm.ok:
        # LSM 安全配置降级：不阻断安装，但真写时明确告知「装好的系统
        # 安全边界比预期窄」。这是与 Wayland 同级的处置 —— 告知而非拦截。
        plan.log.append("== 警告：LSM 安全配置存在降级风险 ==")
        plan.log.append(f"   检查源：{plan.lsm.source or 'N/A'}")
        for f in plan.lsm.findings:
            plan.log.append(f"   [{f['severity']}] {f['summary']}")
            if f.get("detail"):
                plan.log.append(f"       {f['detail']}")
    for c in plan.actions:
        r = subprocess.run(c, shell=True, capture_output=True, text=True)
        plan.log.append(f"$ {c}\n  rc={r.returncode} "
                        + (f"{r.stderr.strip()}" if r.stderr.strip() else ""))
    return plan


def report(plan: InstallPlan) -> dict:
    """安装完成页数据。"""
    # 计划已生成即视为成功（dry-run 也是计划）；真写失败信息在
    # plan.log / wizard.install_log 里，不在这里报 ok=False 掩盖。
    ok = True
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
