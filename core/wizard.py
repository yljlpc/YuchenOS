#!/usr/bin/env python3
"""
core/wizard.py — 安装向导状态机（参照 openKylin 图形安装器流程）
================================================================

阶段（与 openKylin / Debian d-i 对齐）：
  WELCOME → LANGUAGE → KEYMAP → DISK → MIRROR → USER → INSTALL → DONE

每个阶段是一个状态对象，含：
  - 可回退（previous）
  - 校验（validate → 能否进入下一阶段）
  - 执行（install → 真正落盘，默认 dry-run）

GUI 只是本状态机的"视图"；CLI 测试可直接驱动同一状态机。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import hardware, install, partitioning, peripheral

STAGES = ["WELCOME", "LANGUAGE", "KEYMAP", "DISK", "MIRROR", "USER",
          "ADVANCED", "PERIPHERAL", "INSTALL", "DONE"]


@dataclass
class Wizard:
    stage: str = "WELCOME"
    # 各阶段用户选择
    lang: str = "zh_CN.UTF-8"
    keymap: str = "us"
    timezone: str = "Asia/Shanghai"  # 时区（参照 openKylin v3.0 世界地图时区选择）
    target_disk: str = ""          # 例 sdb
    disk_layout: str = "wipe"     # wipe | hbsplit | custom | alongside
    hostname: str = "yuchenos"     # 系统主机名（参照 deepin v25 网络配置）
    use_efi: bool = True
    boot_mode: str = "uefi"       # 依硬件自动判定
    mirror: str = ""
    net_iface: str = "auto"         # 网络接口（auto=自动检测，参照 deepin v25）
    first_user: str = "yuchen"
    user_password: str = ""          # 用户密码（参照 deepin v25 密码强度检查）
    auto_login: bool = False        # 不询问密码自动登录（参照 LingmoOS）
    bootloader_location: str = "auto"  # 引导程序位置：auto | mbr | gpt（参照 LingmoOS）
    source_rootfs: str = ""
    allow_write: bool = False
    # 新增扩展选项
    root_fs: str = "ext4"          # ext4 | btrfs
    swap_size: str = "auto"        # 0 | auto | <N>G
    home_pct: int = 70            # hbsplit 模式下根分区百分比
    use_luks: bool = False         # 启用 LUKS2 全盘加密
    use_lvm: bool = False          # LVM 灵活扩容（参照 deepin v25）
    grub_timeout: int = 5          # GRUB 菜单超时（秒）
    grub_theme: str = "auto"       # GRUB 主题：auto | YuchenOS | deepin | simple
    pkg_profile: int = 0           # 软件包配置档：0=标准 1=最小 2=完整
    kernel_version: str = "auto"   # 内核版本：auto | 7.4-rc5 | 6.6-stable（参照 deepin v25）
    use_ab_partition: bool = False  # A/B 分区回滚（参照 deepin v25 全盘安装）
    # 运行时
    disks: list = field(default_factory=list)
    plan: partitioning.PartitionPlan | None = None
    ip: install.InstallPlan | None = None
    errors: list = field(default_factory=list)
    peripherals: list = field(default_factory=list)   # 外设体检结论
    install_log: list = field(default_factory=list)   # 安装日志（实时追加）
    _disks_loaded: bool = False
    _peripherals_scanned: bool = False   # 外设是否已扫过（不能靠列表是否为空判断）

    # ---- 导航 ----
    def next(self) -> str:
        """进入下一阶段：先校验当前阶段，通过则推进并返回新阶段名。"""
        # 纯导航：不做硬件重扫（避免每次"下一步"都重新 detect，
        # 也避免冲掉会话内已建立/注入的 disks 状态）。
        # 硬件刷新由 GUI 在进入磁盘相关页面时显式调用 _refresh()。
        if self.validate():
            idx = STAGES.index(self.stage)
            self.stage = STAGES[min(idx + 1, len(STAGES) - 1)]
        return self.stage

    def back(self) -> str:
        """回退到上一阶段（不校验），返回新阶段名。"""
        idx = STAGES.index(self.stage)
        self.stage = STAGES[max(idx - 1, 0)]
        return self.stage

    def stage_index(self) -> int:
        """返回当前阶段在 STAGES 中的下标。"""
        return STAGES.index(self.stage)

    # ---- 数据 ----
    def _refresh(self) -> None:
        """重新探测磁盘并刷新会话内的 disks 状态（供 GUI 进入磁盘页时调用）。"""
        self.disks = hardware.detect()
        self._disks_loaded = True
        # 依硬件判定 boot_mode（存在可写 EFI 盘则 UEFI，否则 BIOS）。
        # 用户手动切换 UEFI 复选框时由 _collect_form 覆盖此自动判定。
        self.boot_mode = "uefi" if any(
            d.usable() and any(p.fs_type in ("vfat", "fat32")
                               for p in d.partitions)
            for d in self.disks) else "bios"

    def usable_disks(self) -> list[hardware.Disk]:
        """返回未被护栏拦截（可用作安装目标）的磁盘列表。"""
        return [d for d in self.disks if d.usable()]

    def scan_peripherals(self, force: bool = False) -> list:
        """
        扫描 USB 外设并生成兼容性体检结论。

        结果缓存在 self.peripherals：进入 PERIPHERAL 阶段扫一次，
        安装前再扫一次（force=True）以覆盖安装期间接入的设备。

        ⚠ 缓存判定必须用独立的 _peripherals_scanned 标志，**不能**用
        「列表是否为空」。空列表是合法结果（无 USB 设备的环境，比如
        虚拟机 runner），拿它当「未扫描」会导致每次调用都重扫，
        返回的还是新对象 —— 既浪费又不一致。
        """
        if force or not self._peripherals_scanned:
            self.peripherals = peripheral.scan()
            self._peripherals_scanned = True
        return self.peripherals

    def peripheral_summary(self) -> dict:
        """外设体检汇总（供 GUI 状态条与最终报告）。"""
        return peripheral.summary(self.scan_peripherals())

    # ---- 校验（进入下一阶段的门槛）----
    def validate(self) -> bool:
        """校验当前阶段是否满足进入下一阶段的门槛，错误写入 self.errors。"""
        self.errors = []
        if self.stage == "DISK":
            if not self.target_disk:
                self.errors.append("尚未选择目标磁盘")
            else:
                d = next((x for x in self.disks if x.name == self.target_disk), None)
                if d is None:
                    self.errors.append(f"磁盘 {self.target_disk} 不存在")
                elif d.is_system_disk:
                    self.errors.append(f"系统盘 {self.target_disk} 被护栏拦截：{d.guardrail}")
                elif d.is_media_disk:
                    self.errors.append(f"安装介质 {self.target_disk} 被护栏拦截")
            return not self.errors
        if self.stage == "INSTALL":
            if not self.source_rootfs:
                self.errors.append("未指定 rootfs 源（安装介质路径）")
            return not self.errors
        return True

    # ---- 执行 ----
    def install(self) -> bool:
        """生成分区 + 复制 + 引导计划并执行（默认 dry-run）。"""
        if not self.validate():
            return False
        self.install_log = []  # 重置日志
        self.install_log.append(f"语言：{self.lang}  键盘：{self.keymap}  时区：{self.timezone}  主机名：{self.hostname}")
        self.install_log.append(f"网络接口：{self.net_iface}")
        self.install_log.append(f"自动登录：{'是' if self.auto_login else '否'}")
        self.install_log.append(f"引导程序位置：{self.bootloader_location}")
        self.install_log.append(f"内核版本：{self.kernel_version}")
        self.install_log.append(f"A/B 分区回滚：{'是' if self.use_ab_partition else '否'}")
        self.install_log.append(f"用户：{self.first_user}  密码：{'已设置' if self.user_password else '未设置'}")
        # 安装前重扫外设：覆盖安装期间才接入的设备（如中途插上的水冷）
        self.scan_peripherals(force=True)
        self.install_log.append("=== 阶段 1/3：分区 ===")
        # 分区计划
        try:
            self.plan = partitioning.make_plan(
                self.target_disk, self.disks,
                layout=self.disk_layout, dry_run=not self.allow_write,
                efi=self.use_efi, root_fs=self.root_fs,
                swap_size=self.swap_size, home_pct=self.home_pct,
                encrypted=self.use_luks,
                use_ab_partition=self.use_ab_partition,
            )
        except (PermissionError, ValueError) as e:
            self.errors.append(str(e))
            self.install_log.append(f"✗ 分区失败：{e}")
            return False
        partitioning.execute(self.plan, allow_write=self.allow_write)
        self.install_log.extend(self.plan.log)

        self.install_log.append("=== 阶段 2/3：复制系统 ===")
        # 复制 + 引导计划：目标分区 = 计划里的 mount_table 中 "/" 对应设备
        root_dev = next(
            (f"/dev/{k}" for k, v in self.plan.mount_table.items() if v == "/"),
            f"/dev/{self.target_disk}2",
        )
        efi_dev = next(
            (f"/dev/{k}" for k, v in self.plan.mount_table.items()
             if v == "/boot/efi"), ""
        )
        swap_dev = next(
            (f"/dev/{k}" for k, v in self.plan.mount_table.items()
             if v == "[SWAP]"), ""
        )
        self.ip = install.build_plan(
            target_root=root_dev, target_efi=efi_dev, target_swap=swap_dev,
            source_rootfs=self.source_rootfs, boot_mode=self.boot_mode,
            first_user=self.first_user, user_password=self.user_password,
            dry_run=not self.allow_write,
            root_fs=self.root_fs, encrypted=self.use_luks,
            use_lvm=self.use_lvm,
            mount_table=self.plan.mount_table,
        )
        install.execute(self.ip, allow_write=self.allow_write)
        self.install_log.extend(self.ip.log)

        self.install_log.append("=== 阶段 3/3：引导器 ===")
        self.stage = "DONE"
        if self.errors:
            self.install_log.append(f"✗ 安装失败：{'；'.join(self.errors)}")
        else:
            self.install_log.append("✓ 安装完成")
        return not self.errors

    def summary(self) -> dict:
        """汇总向导当前状态与安装报告（供最终报告 / GUI 展示）。"""
        rep = install.report(self.ip) if self.ip else {}
        return {
            "stage": self.stage,
            "lang": self.lang,
            "keymap": self.keymap,
            "timezone": self.timezone,
            "hostname": self.hostname,
            "net_iface": self.net_iface,
            "auto_login": self.auto_login,
            "bootloader_location": self.bootloader_location,
            "target_disk": self.target_disk,
            "layout": self.disk_layout,
            "boot_mode": self.boot_mode,
            "first_user": self.first_user,
            "allow_write": self.allow_write,
            "root_fs": self.root_fs,
            "swap_size": self.swap_size,
            "use_luks": self.use_luks,
            "use_lvm": self.use_lvm,
            "grub_timeout": self.grub_timeout,
            "grub_theme": self.grub_theme,
            "pkg_profile": self.pkg_profile,
            "kernel_version": self.kernel_version,
            "use_ab_partition": self.use_ab_partition,
            "errors": self.errors,
            "partition_log": self.plan.log if self.plan else [],
            "install_report": rep,
            "peripheral_summary": (peripheral.summary(self.peripherals)
                                   if self.peripherals else {}),
        }
