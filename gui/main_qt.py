#!/usr/bin/env python3
"""
gui/main_qt.py — YuchenOS 安装向导（PySide6 主界面）
====================================================

LingmoDE + Aurora DE 融合设计，消费主题令牌与 LingmoDE 组件：
- 顶部工具栏（logo + 阶段标题 + 关闭）
- LingmoStepper 阶段点阵指示器
- 全局进度条（阶段同步）+ 安装页 LingmoProgress 细粒度进度
- LingmoCard 卡片化各阶段页面（零硬编码颜色）
- LingmoButtonRow 底部操作行（上一步 / 状态 / 主按钮）
- LingmoToast 成功通知 + LingmoDialog 危险操作二次确认

业务逻辑全部委托 core.wizard.Wizard，GUI 只做渲染与收集。
"""

from __future__ import annotations

import os
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core import hardware, mirror_detect, network, peripheral, wizard
from core import syscheck, multiboot, hwcompat, diskhealth
from gui.components_qt import (
    LingmoButtonRow,
    LingmoCard,
    LingmoDialog,
    LingmoProgress,
    LingmoStepper,
    LingmoToast,
)
from gui.icon_engine import IconEngine
from gui.theme_qt import get_theme


class YuchenInstallerQt(QMainWindow):
    """YuchenOS 安装向导（PySide6 版）。

    公开属性（测试契约）：
    title_lbl / progress / back_btn / next_btn / status_lbl /
    scroll / body_layout / w / _theme / _disk_vars / *_v 表单控件
    """

    STAGE_TITLES = {
        "WELCOME": "欢迎", "LANGUAGE": "语言", "KEYMAP": "键盘布局",
        "DISK": "磁盘分区", "MIRROR": "软件源", "USER": "创建用户",
        "ADVANCED": "高级选项", "PERIPHERAL": "设备体检",
        "INSTALL": "确认并安装", "DONE": "安装完成",
    }

    STAGE_ICONS = {
        "WELCOME": "welcome", "LANGUAGE": "language", "KEYMAP": "keyboard",
        "DISK": "disk", "MIRROR": "mirror", "USER": "user",
        "ADVANCED": "advanced", "PERIPHERAL": "peripheral",
        "INSTALL": "install", "DONE": "done",
    }

    def __init__(self, allow_write: bool = False):
        super().__init__()
        self.allow_write = allow_write
        self._theme = get_theme(mode="light", accent="blue")
        self._icon_engine = IconEngine()
        # 业务逻辑：实例化 Wizard，与 GUI 解耦
        self.w = wizard.Wizard(allow_write=allow_write)
        self._disk_vars: dict[str, QCheckBox] = {}
        self._build_ui()
        self._refresh()
        self._render()

    # ------------------------------------------------------------
    # 界面骨架
    # ------------------------------------------------------------

    def _build_ui(self):
        """构建主界面框架（全部消费主题令牌）。"""
        self.setWindowTitle("YuchenOS 安装向导 — Qt 版")
        self.setMinimumSize(800, 600)

        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        v = self._theme.values

        # 顶部工具栏
        toolbar = QFrame()
        toolbar.setStyleSheet(
            f"background-color: {v['topbar_bg']};"
            f" border-bottom: 1px solid {v['border']};"
        )
        tb_layout = QHBoxLayout(toolbar)
        tb_layout.setContentsMargins(16, 10, 12, 10)
        tb_layout.setSpacing(10)

        logo_lbl = QLabel("💿")
        logo_lbl.setStyleSheet("font-size: 20px;")
        tb_layout.addWidget(logo_lbl)

        self.title_lbl = QLabel("YuchenOS 安装向导")
        title_font = QFont("Microsoft YaHei", 13)
        title_font.setBold(True)
        self.title_lbl.setFont(title_font)
        tb_layout.addWidget(self.title_lbl)
        tb_layout.addStretch()

        btn_close = QPushButton("✕")
        btn_close.setCursor(Qt.PointingHandCursor)
        btn_close.setFixedSize(28, 28)
        btn_close.setStyleSheet(
            f"QPushButton {{ background: transparent; border: none;"
            f" color: {v['fg_2']}; font-size: 13px; }}"
            f"QPushButton:hover {{ background: {v['surface_3']};"
            f" border-radius: 6px; }}"
        )
        btn_close.clicked.connect(self.close)
        tb_layout.addWidget(btn_close)
        layout.addWidget(toolbar)

        # 阶段点阵指示器
        self.stepper = LingmoStepper(list(wizard.STAGES))
        self.stepper.setFixedHeight(40)
        layout.addWidget(self.stepper)

        # 全局进度条（阶段同步）
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(4)
        self.progress.setStyleSheet(
            f"QProgressBar {{ background: {v['surface_3']};"
            f" border: none; }}"
            f"QProgressBar::chunk {{ background: {v['accent']};"
            f" border-radius: 2px; }}"
        )
        layout.addWidget(self.progress)

        # 主内容区
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setStyleSheet(
            f"background-color: {v['surface_2']}; border: none;"
        )
        self.body_container = QWidget()
        self.body_layout = QVBoxLayout(self.body_container)
        self.body_layout.setAlignment(Qt.AlignTop)
        self.body_layout.setContentsMargins(24, 20, 24, 24)
        self.body_layout.setSpacing(14)
        self.scroll.setWidget(self.body_container)
        layout.addWidget(self.scroll, 1)

        # 底部操作行（LingmoButtonRow 提供 back/status/next 三控件）
        self.button_row = LingmoButtonRow()
        self.back_btn = self.button_row.back_btn
        self.status_lbl = self.button_row.status_lbl
        self.next_btn = self.button_row.next_btn
        self.back_btn.clicked.connect(self._back)
        self.next_btn.clicked.connect(self._next)
        layout.addWidget(self.button_row)

    # ------------------------------------------------------------
    # 页面渲染（每页一张 LingmoCard，零硬编码颜色）
    # ------------------------------------------------------------

    def _page_welcome(self):
        v = self._theme.values
        intro = QLabel(
            "<b>YuchenOS 图形安装器</b><br><br>"
            "参照 openKylin / Debian 安装流程研发。<br>"
            "本向导将：探测硬件 → 分区 → 复制系统 → 装引导器 → 完成。<br><br>"
            "默认 DRY-RUN（只生成命令预览，不写盘）。"
        )
        intro.setWordWrap(True)
        intro.setStyleSheet(
            f"color: {v['fg']}; background: transparent;"
        )
        self.body_layout.addWidget(intro)

        # 系统要求预检（参照 deepin v25 硬件检测）
        self._syscheck_card()

        # 多系统引导检测（参照 openKylin v3.0 双系统支持）
        self._multiboot_card()

        self._disk_summary_card()

    def _syscheck_card(self):
        """系统要求预检卡片（参照 deepin v25 硬件检测）。"""
        v = self._theme.values
        report = syscheck.check_all()
        s = report.summary()
        card = LingmoCard(f"系统要求预检（{s['pass']}通过 / {s['warn']}警告 / {s['fail']}失败）")

        for r in report.results:
            icon = {"pass": "✓", "warn": "⚠", "fail": "✗", "info": "○"}.get(r.level, "?")
            color = {
                "pass": v["success"], "warn": v["warning"],
                "fail": v["danger"], "info": v["info"],
            }.get(r.level, v["fg_2"])
            line = QLabel(f"  {icon} [{r.category}] {r.name}: {r.value}")
            line.setStyleSheet(
                f"color: {color}; background: transparent; font-size: 12px;"
            )
            card.add_widget(line)
            if r.detail:
                detail = QLabel(f"     {r.detail}")
                detail.setStyleSheet(
                    f"color: {v['fg_3']}; background: transparent; font-size: 11px;"
                )
                card.add_widget(detail)
            if r.suggestion:
                sug = QLabel(f"     → {r.suggestion}")
                sug.setStyleSheet(
                    f"color: {v['warning']}; background: transparent; font-size: 11px;"
                )
                card.add_widget(sug)

        if s["has_fail"]:
            warn_lbl = QLabel("⚠ 存在不通过项，可能影响安装体验")
            warn_lbl.setStyleSheet(
                f"color: {v['danger']}; background: transparent; font-weight: bold;"
            )
            card.add_widget(warn_lbl)

        self.body_layout.addWidget(card)

    def _multiboot_card(self):
        """多系统引导检测卡片（参照 openKylin v3.0 双系统支持）。"""
        v = self._theme.values
        report = multiboot.detect_multiboot(devices=self.w.disks and
                                             [d.name for d in self.w.disks] or None)
        s = report.summary()
        card = LingmoCard(f"多系统引导检测（检测到 {s['total']} 个其他系统）")

        if s["total"] == 0:
            info = QLabel("未检测到其他已安装的操作系统。")
            info.setStyleSheet(
                f"color: {v['fg_2']}; background: transparent;"
            )
            card.add_widget(info)
        else:
            for os_info in report.detected:
                icon = {"windows": "🪟", "linux": "🐧", "macos": "", "unknown": "?"}.get(
                    os_info.type, "?"
                )
                line = QLabel(
                    f"  {icon} {os_info.name}  [{os_info.type}]"
                    f"  分区: {os_info.partition}  ({os_info.fs_type})"
                )
                line.setStyleSheet(
                    f"color: {v['fg']}; background: transparent; font-size: 12px;"
                )
                card.add_widget(line)
                if os_info.efi_entry:
                    efi = QLabel(f"     EFI 条目: {os_info.efi_entry}")
                    efi.setStyleSheet(
                        f"color: {v['fg_3']}; background: transparent; font-size: 11px;"
                    )
                    card.add_widget(efi)

        if s["needs_grub_update"]:
            sug = QLabel("✓ 安装后需运行 update-grub 以识别其他系统")
            sug.setStyleSheet(
                f"color: {v['success']}; background: transparent; font-size: 12px;"
            )
            card.add_widget(sug)

        self.body_layout.addWidget(card)

        # 磁盘健康检测（参照 deepin v25 SMART 检测）
        self._disk_health_card()

        self._disk_summary_card()

    def _disk_health_card(self):
        """磁盘健康检测卡片（参照 deepin v25 SMART 检测）。"""
        v = self._theme.values
        report = diskhealth.check_all(
            devices=[d.name for d in self.w.disks] or None
        )
        card = LingmoCard(
            f"磁盘健康检测（{report.ok_count}正常 / "
            f"{report.warning_count}警告 / {report.fail_count}故障）"
        )
        if not report.results:
            info = QLabel("未检测到磁盘。")
            info.setStyleSheet(
                f"color: {v['fg_2']}; background: transparent;"
            )
            card.add_widget(info)
        else:
            for r in report.results:
                icon = {"ok": "✓", "warning": "⚠", "fail": "✗",
                        "unknown": "?"}.get(r.health, "?")
                size_str = (f"{r.size_bytes / (1024**3):.0f} GB"
                            if r.size_bytes else "未知")
                line = QLabel(
                    f"  {icon} {r.device}  ({r.model or '未知型号'})"
                    f"  {size_str}  [{r.health}]"
                )
                color = ({"ok": "success", "warning": "warning",
                          "fail": "danger", "unknown": "info"}
                         .get(r.health, "fg_2"))
                line.setStyleSheet(
                    f"color: {v[color]}; background: transparent;"
                    f" font-size: 12px;"
                )
                card.add_widget(line)
                if r.detail:
                    detail = QLabel(f"     {r.detail}")
                    detail.setStyleSheet(
                        f"color: {v['fg_3']}; background: transparent;"
                        f" font-size: 11px;"
                    )
                    card.add_widget(detail)
        if report.has_warning:
            warn = QLabel("⚠ 存在健康警告的磁盘，建议检查后再安装")
            warn.setStyleSheet(
                f"color: {v['danger']}; background: transparent;"
                f" font-weight: bold;"
            )
            card.add_widget(warn)
        self.body_layout.addWidget(card)

    def _page_language(self):
        card = LingmoCard("系统语言")
        self.lang_v = QComboBox()
        for lang in [
            "zh_CN.UTF-8", "en_US.UTF-8", "ja_JP.UTF-8",
            "ko_KR.UTF-8", "ar_AR.UTF-8", "th_TH.UTF-8",
            "ru_RU.UTF-8", "de_DE.UTF-8", "fr_FR.UTF-8",
            "es_ES.UTF-8", "it_IT.UTF-8", "pt_BR.UTF-8",
        ]:
            self.lang_v.addItem(lang)
        self.lang_v.setCurrentText(self.w.lang)
        card.add_widget(self.lang_v)
        self.body_layout.addWidget(card)

        # 时区选择（参照 openKylin v3.0 世界地图时区）
        tz_card = LingmoCard("时区")
        self.tz_v = QComboBox()
        timezones = [
            ("Asia/Shanghai", "中国标准时间 (UTC+8)"),
            ("Asia/Hong_Kong", "香港时间 (UTC+8)"),
            ("Asia/Tokyo", "日本标准时间 (UTC+9)"),
            ("Asia/Seoul", "韩国标准时间 (UTC+9)"),
            ("Asia/Singapore", "新加坡时间 (UTC+8)"),
            ("Asia/Bangkok", "泰国时间 (UTC+7)"),
            ("Asia/Kolkata", "印度时间 (UTC+5:30)"),
            ("Asia/Dubai", "海湾标准时间 (UTC+4)"),
            ("Europe/London", "格林威治时间 (UTC+0)"),
            ("Europe/Paris", "中欧时间 (UTC+1)"),
            ("Europe/Moscow", "莫斯科时间 (UTC+3)"),
            ("America/New_York", "美东时间 (UTC-5)"),
            ("America/Chicago", "美中时间 (UTC-6)"),
            ("America/Los_Angeles", "美西时间 (UTC-8)"),
            ("Australia/Sydney", "悉尼时间 (UTC+10)"),
            ("Pacific/Auckland", "新西兰时间 (UTC+12)"),
            ("UTC", "协调世界时 (UTC)"),
        ]
        for tz, label in timezones:
            self.tz_v.addItem(f"{tz}  —  {label}")
        # 设置当前选中
        idx = next((i for i in range(self.tz_v.count())
                     if self.tz_v.itemText(i).startswith(self.w.timezone)), 0)
        self.tz_v.setCurrentIndex(idx)
        tz_card.add_widget(self.tz_v)
        self.body_layout.addWidget(tz_card)

    def _page_keymap(self):
        card = LingmoCard("键盘布局")
        self.km_v = QComboBox()
        for k in ["us", "cn", "jp", "colemak"]:
            self.km_v.addItem(k)
        self.km_v.setCurrentText(self.w.keymap)
        card.add_widget(self.km_v)
        self.body_layout.addWidget(card)

    def _page_disk(self):
        self._disk_summary_card()
        card = LingmoCard("分区布局")
        self.layout_v = QComboBox()
        self.layout_v.addItems(["wipe", "alongside", "custom"])
        self.layout_v.setCurrentText(self.w.disk_layout)
        card.add_widget(self.layout_v)
        hint = QLabel(
            "wipe: 抹除整盘安装  |  alongside: 与现有系统共存（双系统）  |  custom: 自定义分区"
        )
        hint.setStyleSheet(
            f"color: {self._theme.values['fg_3']}; background: transparent;"
        )
        card.add_widget(hint)
        self.body_layout.addWidget(card)

        # 引导程序位置选择（参照 LingmoOS 引导程序位置下拉）
        bl_card = LingmoCard("引导程序位置")
        self.bl_location_v = QComboBox()
        self.bl_location_v.addItem("自动检测（推荐）", "auto")
        self.bl_location_v.addItem("主引导记录 (MBR)", "mbr")
        self.bl_location_v.addItem("GPT 分区表", "gpt")
        idx = next((i for i in range(self.bl_location_v.count())
                     if self.bl_location_v.itemData(i) == self.w.bootloader_location), 0)
        self.bl_location_v.setCurrentIndex(idx)
        bl_card.add_widget(self.bl_location_v)
        self.body_layout.addWidget(bl_card)

    def _page_mirror(self):
        # 网络接口选择（参照 deepin v25 网络配置）
        net_card = LingmoCard("网络接口")
        self.net_iface_v = QComboBox()
        self.net_iface_v.addItem("自动检测（推荐）", "auto")
        try:
            for iface in sorted(os.listdir("/sys/class/net")):
                if iface in ("lo",):
                    continue
                self.net_iface_v.addItem(iface, iface)
        except OSError:
            pass
        net_card.add_widget(self.net_iface_v)
        self.body_layout.addWidget(net_card)

        card = LingmoCard("软件源 / 安装介质")
        self.mir_v = QLineEdit(self.w.source_rootfs)
        card.add_widget(self.mir_v)

        # 下载行：URL 输入 + 下载按钮
        dl_row = QHBoxLayout()
        dl_row.addWidget(QLabel("URL:"))
        self.mir_v = self.mir_v  # 已添加到 card
        dl_row.addWidget(self.mir_v, 1)
        self._dl_btn = QPushButton("从 URL 下载")
        self._dl_btn.clicked.connect(self._on_download)
        dl_row.addWidget(self._dl_btn)
        card.add_layout(dl_row)

        # 下载进度（默认隐藏）
        self._dl_progress = LingmoProgress(label="下载进度")
        self._dl_progress.setVisible(False)
        card.add_widget(self._dl_progress)

        self._dl_status = QLabel("")
        self._dl_status.setStyleSheet(
            f"color: {self._theme.values['fg_2']}; background: transparent;"
        )
        card.add_widget(self._dl_status)

        hint = QLabel(
            "示例：/yuchen/rootfs.img（本地挂载点）"
            " 或 https://mirror.example.com/yuchenos/rootfs.img（URL 下载）"
        )
        hint.setStyleSheet(f"color: {self._theme.values['fg_3']};")
        card.add_widget(hint)
        self.body_layout.addWidget(card)

    def _on_download(self) -> None:
        """从 URL 下载安装介质到本地，显示进度，完成后回填路径。"""
        url = self.mir_v.text().strip()
        if not url:
            self._dl_status.setText("请输入下载 URL")
            self._dl_status.setStyleSheet(
                f"color: {self._theme.values['warning']}; background: transparent;"
            )
            return
        if not mirror_detect.is_remote(url):
            self._dl_status.setText("本地路径无需下载（直接使用即可）")
            self._dl_status.setStyleSheet(
                f"color: {self._theme.values['fg_2']}; background: transparent;"
            )
            return

        # 目标路径：与 URL 同名，放到 /tmp/yuchen-download/
        import os
        url_basename = url.rstrip("/").split("/")[-1] or "rootfs.img"
        dest = os.path.join("/tmp/yuchen-download", url_basename)
        os.makedirs(os.path.dirname(dest), exist_ok=True)

        self._dl_btn.setEnabled(False)
        self._dl_progress.setVisible(True)
        self._dl_progress.set_value(0)
        self._dl_progress.set_label(f"正在下载 {url_basename}…")
        self._dl_status.setText("")
        QApplication.processEvents()  # 立即刷新 UI

        cfg = network.DownloadConfig(url=url, dest=dest, timeout_sec=300)

        def on_progress(downloaded: int, total: int, done: bool) -> None:
            """下载进度回调：更新进度条 + 处理事件保持 UI 响应。"""
            if total > 0:
                pct = int(downloaded * 100 / total)
                mb = downloaded // (1024 * 1024)
                total_mb = total // (1024 * 1024)
                self._dl_progress.set_value(pct)
                self._dl_progress.set_label(f"{mb}MB / {total_mb}MB ({pct}%)")
            else:
                self._dl_progress.set_label(f"已下载 {downloaded // (1024 * 1024)}MB…")
            QApplication.processEvents()

        result = network.download(cfg, progress=on_progress)

        self._dl_progress.setVisible(False)
        self._dl_btn.setEnabled(True)

        if result.error:
            self._dl_status.setText(f"下载失败：{result.error}")
            self._dl_status.setStyleSheet(
                f"color: {self._theme.values['danger']}; background: transparent;"
            )
            return

        # 下载成功：回填本地路径到输入框
        self.mir_v.setText(result.path)
        self._dl_status.setText(
            f"✓ 下载完成（{result.size // (1024 * 1024)}MB"
            + ("，断点续传" if result.resumed else "")
            + "）"
        )
        self._dl_status.setStyleSheet(
            f"color: {self._theme.values['success']}; background: transparent;"
        )

    def _page_user(self):
        card = LingmoCard("首个用户名")
        self.user_v = QLineEdit(self.w.first_user)
        card.add_widget(self.user_v)
        self.body_layout.addWidget(card)

        # 密码设置（参照 deepin v25 密码强度检查）
        pwd_card = LingmoCard("用户密码")
        pwd_row = QHBoxLayout()
        pwd_row.addWidget(QLabel("密码:"))
        self.pwd_v = QLineEdit()
        self.pwd_v.setEchoMode(QLineEdit.Password)
        self.pwd_v.textChanged.connect(self._check_pwd_strength)
        pwd_row.addWidget(self.pwd_v, 1)
        pwd_card.add_layout(pwd_row)

        confirm_row = QHBoxLayout()
        confirm_row.addWidget(QLabel("确认:"))
        self.pwd_confirm_v = QLineEdit()
        self.pwd_confirm_v.setEchoMode(QLineEdit.Password)
        self.pwd_confirm_v.textChanged.connect(self._check_pwd_match)
        confirm_row.addWidget(self.pwd_confirm_v, 1)
        pwd_card.add_layout(confirm_row)

        # 密码强度指示
        self.pwd_strength_lbl = QLabel("")
        self.pwd_strength_lbl.setStyleSheet(
            f"color: {self._theme.values['fg_3']}; background: transparent;"
        )
        pwd_card.add_widget(self.pwd_strength_lbl)
        self.body_layout.addWidget(pwd_card)

        # 主机名配置（参照 deepin v25 网络配置）
        host_card = LingmoCard("系统主机名")
        self.hostname_v = QLineEdit(self.w.hostname)
        self.hostname_v.setPlaceholderText("例：yuchenos-pc（小写字母+数字+连字符）")
        host_card.add_widget(self.hostname_v)
        hint = QLabel("主机名将用于系统网络标识，可在安装后修改")
        hint.setStyleSheet(
            f"color: {self._theme.values['fg_3']}; background: transparent;"
        )
        host_card.add_widget(hint)
        self.body_layout.addWidget(host_card)

        self.efi_v = QCheckBox("启用 UEFI 引导（存在 EFI 分区时）")
        self.efi_v.setChecked(self.w.use_efi)
        self.body_layout.addWidget(self.efi_v)

        # 自动登录选项（参照 LingmoOS "不询问密码自动登录"）
        self.auto_login_v = QCheckBox("不询问密码自动登录（开机直接进入桌面）")
        self.auto_login_v.setChecked(self.w.auto_login)
        self.body_layout.addWidget(self.auto_login_v)

    def _page_advanced(self):
        fs_card = LingmoCard("根文件系统")
        self.fs_v = QComboBox()
        for fs in ["ext4", "btrfs"]:
            self.fs_v.addItem(fs)
        self.fs_v.setCurrentText(self.w.root_fs)
        fs_card.add_widget(self.fs_v)
        self.body_layout.addWidget(fs_card)

        sw_card = LingmoCard("交换空间（Swap）")
        sw_row = QHBoxLayout()
        sw_row.addWidget(QLabel("大小:"))
        self.swap_v = QComboBox()
        self.swap_v.addItems(["auto", "0", "2G", "4G", "8G", "16G"])
        self.swap_v.setCurrentText(self.w.swap_size)
        sw_row.addWidget(self.swap_v, 1)
        sw_card.add_layout(sw_row)
        self.body_layout.addWidget(sw_card)

        hm_card = LingmoCard("Home 分区比例")
        self.home_v = QSpinBox()
        self.home_v.setRange(10, 90)
        self.home_v.setValue(self.w.home_pct)
        self.home_v.setSuffix(" %")
        hm_card.add_widget(self.home_v)
        self.body_layout.addWidget(hm_card)

        luks_card = LingmoCard("磁盘加密")
        self.luks_v = QCheckBox("启用 LUKS2 全盘加密（仅加密根分区，需输入密码解锁）")
        self.luks_v.setChecked(self.w.use_luks)
        luks_card.add_widget(self.luks_v)

        # LVM 灵活扩容（参照 deepin v25）
        lvm_v = QCheckBox("启用 LVM 灵活扩容（根分区可在线扩容，无需重新分区）")
        lvm_v.setChecked(self.w.use_lvm)
        luks_card.add_widget(lvm_v)
        self.body_layout.addWidget(luks_card)

        # GRUB 自定义（参照 deepin v25 引导器配置）
        grub_card = LingmoCard("GRUB 引导器")
        grub_row = QHBoxLayout()
        grub_row.addWidget(QLabel("菜单超时:"))
        self.grub_timeout_v = QSpinBox()
        self.grub_timeout_v.setRange(0, 30)
        self.grub_timeout_v.setValue(5)
        self.grub_timeout_v.setSuffix(" 秒")
        grub_row.addWidget(self.grub_timeout_v, 1)
        grub_card.add_layout(grub_row)

        grub_theme_row = QHBoxLayout()
        grub_theme_row.addWidget(QLabel("主题:"))
        self.grub_theme_v = QComboBox()
        self.grub_theme_v.addItems(["auto", "YuchenOS", "deepin", "simple"])
        self.grub_theme_v.setCurrentText("auto")
        grub_theme_row.addWidget(self.grub_theme_v, 1)
        grub_card.add_layout(grub_theme_row)
        self.body_layout.addWidget(grub_card)

        # 软件包配置档（参照 openKylin v3.0 包选择）
        pkg_card = LingmoCard("软件包配置档")
        self.pkg_profile_v = QComboBox()
        self.pkg_profile_v.addItems([
            "标准（桌面环境 + 常用工具）",
            "最小（仅核心系统）",
            "完整（含开发工具链）",
        ])
        self.pkg_profile_v.setCurrentIndex(0)
        pkg_card.add_widget(self.pkg_profile_v)

        pkg_note = QLabel(
            "标准：桌面环境 + 浏览器 + 文件管理器 + 常用工具\n"
            "最小：仅核心系统 + 基础命令行工具\n"
            "完整：标准 + 编译器 + 调试器 + 容器工具"
        )
        pkg_note.setStyleSheet(
            f"color: {self._theme.values['fg_3']}; background: transparent;"
        )
        pkg_card.add_widget(pkg_note)
        self.body_layout.addWidget(pkg_card)

        # 内核版本选择（参照 deepin v25 内核版本选择）
        kernel_card = LingmoCard("内核版本")
        self.kernel_version_v = QComboBox()
        self.kernel_version_v.addItem("自动（推荐 7.4-rc5）", "auto")
        self.kernel_version_v.addItem("7.4-rc5（最新 mainline）", "7.4-rc5")
        self.kernel_version_v.addItem("6.6-stable（长期稳定）", "6.6-stable")
        kernel_card.add_widget(self.kernel_version_v)
        kernel_note = QLabel(
            "新设备（Intel Ultra 等）：建议 7.4-rc5，驱动支持更好\n"
            "含非上游硬件（兆芯/龙芯/飞腾）：建议 6.6-stable，兼容性更佳"
        )
        kernel_note.setStyleSheet(
            f"color: {self._theme.values['fg_3']}; background: transparent;"
        )
        kernel_card.add_widget(kernel_note)
        self.body_layout.addWidget(kernel_card)

        # A/B 分区回滚（参照 deepin v25 全盘安装 A/B 分区）
        ab_card = LingmoCard("A/B 分区回滚")
        self.ab_partition_v = QCheckBox(
            "启用 A/B 分区（全盘安装时自动分配 A/B 分区，支持系统回退）"
        )
        ab_card.add_widget(self.ab_partition_v)
        ab_note = QLabel(
            "启用后全盘安装将自动创建 A/B 两个系统分区，"
            "更新失败时可回退到上一版本。"
        )
        ab_note.setStyleSheet(
            f"color: {self._theme.values['fg_3']}; background: transparent;"
        )
        ab_card.add_widget(ab_note)
        self.body_layout.addWidget(ab_card)

    def _page_peripheral(self):
        advices = self.w.scan_peripherals()
        s = peripheral.summary(advices)
        if not advices:
            empty = QLabel("未检测到外设。")
            empty.setStyleSheet(
                f"color: {self._theme.values['fg_2']};"
                f" background: transparent;"
            )
            self.body_layout.addWidget(empty)
            return
        # 汇总（含各类型计数）
        tc = s.get("type_counts", {})
        head = (f"检测到 {s['total']} 个设备："
                f"USB {tc.get('usb', 0)} | PCI {tc.get('pci', 0)} | "
                f"输入 {tc.get('input', 0)} | 块设备 {tc.get('block', 0)} | "
                f"网卡 {tc.get('net', 0)}")
        head += (f"  已有开源驱动 {s['has_driver']}，"
                 f"内核已支持 {s['counts']['low']}，"
                 f"需自行处理 {s['needs_action']}")
        lbl = QLabel(head)
        lbl.setStyleSheet(
            f"color: {self._theme.values['fg']}; font-weight: bold;"
            f" background: transparent;"
        )
        self.body_layout.addWidget(lbl)

        # 硬件兼容性摘要（参照 openKylin v3.0 兼容性列表）
        compat_reports = []
        for a in advices:
            if a.device_type == "pci" and hasattr(a.device, "vendor_id"):
                r = hwcompat.query(a.device.vendor_id, a.device.device_id)
                if r.total > 0:
                    compat_reports.append((a.device.display_name, r))
            elif a.device_type == "usb" and hasattr(a.device, "vid_pid"):
                vid, pid = a.device.vid_pid.split(":")
                r = hwcompat.query(vid, pid, arch="both")
                if r.total > 0:
                    compat_reports.append((a.device.display_name, r))
        if compat_reports:
            compat_card = LingmoCard("硬件兼容性（参照 openKylin v3.0）")
            for name, r in compat_reports:
                status_text = (
                    "✓ 已验证" if r.verified and not r.has_issues
                    else f"⚠ 实验性 {r.experimental}" if r.experimental
                    else "? 未知"
                )
                line = QLabel(f"  {name}  →  {status_text}")
                color = ("success" if r.verified and not r.has_issues
                         else "warning" if r.experimental else "info")
                line.setStyleSheet(
                    f"color: {self._theme.values[color]}; background: transparent;"
                    f" font-size: 12px;"
                )
                compat_card.add_widget(line)
            self.body_layout.addWidget(compat_card)

        # 重新扫描按钮
        rescan_row = QHBoxLayout()
        rescan_btn = QPushButton("重新扫描外设")
        rescan_btn.clicked.connect(self._rescan_peripherals)
        rescan_row.addWidget(rescan_btn)
        rescan_row.addStretch()
        rescan_widget = QWidget()
        rescan_widget.setLayout(rescan_row)
        rescan_widget.setStyleSheet("background: transparent;")
        self.body_layout.addWidget(rescan_widget)

        # 设备列表（点击展开详情）
        self._dev_list = QListWidget()
        self._dev_list.setMaximumHeight(220)
        self._dev_list.currentRowChanged.connect(self._on_dev_select)
        risk_colors = {
            "high": self._theme.values["danger"],
            "medium": self._theme.values["warning"],
            "ok": self._theme.values["success"],
            "low": self._theme.values["info"],
        }
        type_labels = {
            "usb": "USB", "pci": "PCI", "input": "输入",
            "block": "块", "net": "网卡",
        }
        for a in advices:
            risk = a.risk
            badge = {"high": "✗", "medium": "⚠", "ok": "✓", "low": "○"}.get(risk, "?")
            tlabel = type_labels.get(a.device_type, "?")
            dev = a.device
            if a.device_type == "usb":
                cls = dev.class_text
                usb_ver = dev.usb_version
                text = f"  {badge} [{tlabel}] {dev.display_name}  [{a.status_text}]"
                if cls:
                    text += f"  ({cls})"
                if usb_ver:
                    text += f"  {usb_ver}"
            elif a.device_type == "pci":
                text = f"  {badge} [{tlabel}] {dev.display_name}  [{a.status_text}]  ({dev.class_text})"
            elif a.device_type == "input":
                text = f"  {badge} [{tlabel}] {dev.display_name}  [{a.status_text}]  ({dev.class_text})"
            elif a.device_type == "block":
                text = f"  {badge} [{tlabel}] {dev.display_name}  [{a.status_text}]  ({dev.size_human})"
            elif a.device_type == "net":
                net_type = "无线" if dev.type == "wireless" else "有线"
                text = f"  {badge} [{tlabel}] {dev.display_name}  [{a.status_text}]  ({net_type})"
            else:
                text = f"  {badge} [{tlabel}] {dev.display_name}  [{a.status_text}]"
            item = QListWidgetItem(text)
            item.setForeground(QColor(risk_colors.get(risk, self._theme.values["fg_2"])))
            item.setData(Qt.UserRole, a)
            self._dev_list.addItem(item)
        self.body_layout.addWidget(self._dev_list)

        # 详情区
        self._dev_detail = QTextEdit()
        self._dev_detail.setReadOnly(True)
        self._dev_detail.setMaximumHeight(280)
        self._dev_detail.setStyleSheet(
            f"background: {self._theme.values['surface_1']};"
            f" color: {self._theme.values['fg']};"
        )
        self.body_layout.addWidget(self._dev_detail)
        if advices:
            self._dev_list.setCurrentRow(0)

    def _rescan_peripherals(self) -> None:
        """重新扫描 USB 设备并刷新列表。"""
        self.w.scan_peripherals(force=True)
        self._render()

    def _on_dev_select(self, row: int) -> None:
        """设备选中时展示详情（按设备类型分发渲染）。

        参考 deepin v25 / openKylin v3.0 外设详情页设计：
        - USB: 设备属性 + 驱动状态 + 库匹配 + 结论 + 步骤 + 警告
        - PCI: 设备属性 + class + 驱动状态 + 结论
        - 输入: 设备名 + bustype + 驱动状态 + 结论
        - 块设备: 名称 + 容量 + 驱动状态
        - 网卡: 名称 + 类型 + 速度 + 驱动状态
        """
        if row < 0 or not hasattr(self, "_dev_list"):
            return
        item = self._dev_list.item(row)
        if item is None:
            return
        a = item.data(Qt.UserRole)
        if a is None:
            return
        v = self._theme.values
        dev = a.device
        dt = a.device_type
        lines = [f"<b>{dev.display_name}</b>"]

        # --- 类型徽章 ---
        type_colors = {
            "usb": v["accent"], "pci": v["info"], "input": v["success"],
            "block": v["warning"], "net": v["accent"],
        }
        type_c = type_colors.get(dt, v["fg_2"])
        lines.append(
            f'<span style="color: {type_c}; font-weight: bold;">'
            f'设备类型：{a.type_label}</span>'
        )

        # --- 按类型展示设备属性 ---
        if dt == "usb":
            lines.append(f"VID:PID = {dev.vid_pid}")
            if dev.manufacturer:
                lines.append(f"厂商：{dev.manufacturer}")
            if dev.product:
                lines.append(f"产品：{dev.product}")
            if dev.serial:
                lines.append(f"序列号：{dev.serial}")
            if dev.bus_num:
                lines.append(f"USB 总线：{dev.bus_num}  设备号：{dev.device_num}")
            usb_props = []
            if dev.usb_version:
                usb_props.append(dev.usb_version)
            if dev.speed_mbps:
                usb_props.append(f"{dev.speed_mbps} Mbps")
            if dev.max_power_ma:
                usb_props.append(dev.max_power_ma)
            if usb_props:
                lines.append(f"USB 规格：{' | '.join(usb_props)}")
            if dev.sysfs_path:
                lines.append(
                    f'<span style="color: {v["fg_3"]}; font-size: 10px;">'
                    f'sysfs: {dev.sysfs_path}</span>'
                )
            lines.append(f"接口类：{dev.class_text}")
            if dev.is_vendor_specific_only:
                lines.append(
                    f'<span style="color: {v["warning"]};">'
                    f'⚠ 全部接口为厂商自定义类（0xff）</span>'
                )
            # 驱动状态
            if dev.driver_bound:
                lines.append(
                    f'<span style="color: {v["success"]};">'
                    f'✓ 内核驱动已绑定：{dev.driver_bound}</span>'
                )
            else:
                lines.append(
                    f'<span style="color: {v["warning"]};">'
                    f'✗ 未绑定内核驱动</span>'
                )

        elif dt == "pci":
            lines.append(f"厂商 ID：{dev.vendor_id}  设备 ID：{dev.device_id}")
            if dev.vendor:
                lines.append(f"厂商：{dev.vendor}")
            if dev.device:
                lines.append(f"设备：{dev.device}")
            lines.append(f"PCI class：{dev.class_text}")
            if dev.sysfs_path:
                lines.append(
                    f'<span style="color: {v["fg_3"]}; font-size: 10px;">'
                    f'sysfs: {dev.sysfs_path}</span>'
                )
            # 驱动状态
            if dev.driver:
                lines.append(
                    f'<span style="color: {v["success"]};">'
                    f'✓ 内核驱动已绑定：{dev.driver}</span>'
                )
            else:
                lines.append(
                    f'<span style="color: {v["warning"]};">'
                    f'✗ 未绑定内核驱动</span>'
                )

        elif dt == "input":
            if dev.name:
                lines.append(f"设备名：{dev.name}")
            if dev.phys:
                lines.append(f"物理位置：{dev.phys}")
            lines.append(f"总线类型：{dev.class_text}")
            if dev.vendor or dev.product:
                lines.append(f"VID:PID = {dev.vendor or '?'}:{dev.product or '?'}")
            if dev.sysfs_path:
                lines.append(
                    f'<span style="color: {v["fg_3"]}; font-size: 10px;">'
                    f'sysfs: {dev.sysfs_path}</span>'
                )
            # 驱动状态
            if dev.driver:
                lines.append(
                    f'<span style="color: {v["success"]};">'
                    f'✓ 内核驱动已绑定：{dev.driver}</span>'
                )
            else:
                lines.append(
                    f'<span style="color: {v["warning"]};">'
                    f'✗ 未绑定内核驱动</span>'
                )

        elif dt == "block":
            lines.append(f"设备名：{dev.name}")
            lines.append(f"容量：{dev.size_human}")
            if dev.model:
                lines.append(f"型号：{dev.model}")
            if dev.sysfs_path:
                lines.append(
                    f'<span style="color: {v["fg_3"]}; font-size: 10px;">'
                    f'sysfs: {dev.sysfs_path}</span>'
                )
            if dev.driver:
                lines.append(
                    f'<span style="color: {v["success"]};">'
                    f'✓ 内核驱动已绑定：{dev.driver}</span>'
                )
            else:
                lines.append(
                    f'<span style="color: {v["warning"]};">'
                    f'✗ 未绑定内核驱动</span>'
                )

        elif dt == "net":
            net_type = "无线" if dev.type == "wireless" else "有线"
            lines.append(f"接口名：{dev.name}")
            lines.append(f"类型：{net_type}")
            if dev.speed:
                lines.append(f"速度：{dev.speed} Mbps")
            if dev.address:
                lines.append(f"MAC：{dev.address}")
            if dev.sysfs_path:
                lines.append(
                    f'<span style="color: {v["fg_3"]}; font-size: 10px;">'
                    f'sysfs: {dev.sysfs_path}</span>'
                )
            if dev.driver:
                lines.append(
                    f'<span style="color: {v["success"]};">'
                    f'✓ 内核驱动已绑定：{dev.driver}</span>'
                )
            else:
                lines.append(
                    f'<span style="color: {v["warning"]};">'
                    f'✗ 未绑定内核驱动</span>'
                )

        # --- 库匹配信息（仅 USB 设备）---
        if dt == "usb" and a.entry is not None:
            e = a.entry
            lines.append("")
            lines.append(f"<b>设备库匹配：</b>{e.vendor} {e.product}")
            if e.projects:
                lines.append(f"开源项目：{', '.join(e.projects)}")
            if e.packages:
                lines.append(f"安装包：{', '.join(e.packages)}")
            if e.capabilities:
                badges = " ".join(
                    f'<span style="background: {v["surface_2"]};'
                    f' color: {v["accent"]}; padding: 1px 6px;'
                    f' border-radius: 3px; font-size: 10px;">{cap}</span>'
                    for cap in e.capabilities
                )
                lines.append(f"支持能力：{badges}")
            if e.note:
                lines.append(f"备注：{e.note}")
            if e.generic_id:
                lines.append(
                    f'<span style="color: {v["warning"]};">'
                    f'⚠ 通用芯片 ID，需核对序列号确认设备身份</span>'
                )
            if e.broken:
                lines.append(
                    f'<span style="color: {v["danger"]};">'
                    f'✗ 上游标记为 broken，驱动会失败</span>'
                )
            if e.unsafe:
                lines.append(
                    f'<span style="color: {v["warning"]};">'
                    f'⚠ 需实验性/unsafe flag 才能启用</span>'
                )

        # --- 风险等级 ---
        risk_colors = {
            "high": v["danger"], "medium": v["warning"],
            "ok": v["success"], "low": v["info"],
        }
        risk_c = risk_colors.get(a.risk, v["fg_2"])
        lines.append(
            f'<span style="color: {risk_c}; font-weight: bold;">'
            f'风险等级：{a.status_text}</span>'
        )

        # --- 结论 ---
        lines.append("")
        lines.append(f"<b>结论：</b>{a.title}")

        # --- 可执行步骤 ---
        if a.actions:
            lines.append("")
            lines.append("<b>可执行步骤：</b>")
            for step in a.actions:
                lines.append(f"  • {step}")

        # --- 注意事项 ---
        if a.warnings:
            lines.append("")
            lines.append("<b>注意事项：</b>")
            for w in a.warnings:
                lines.append(f"  ⚠ {w}")

        self._dev_detail.setHtml("<br>".join(lines))

    def _page_install(self):
        v = self._theme.values
        self._collect_form()

        # 安装前最终确认汇总（参照 openKylin v3.0 安装前确认页）
        summary_card = LingmoCard("安装配置确认")
        w = self.w
        fs_type = {"ext4": "ext4", "btrfs": "btrfs"}.get(w.root_fs, "ext4")
        pkg_names = ["标准", "最小", "完整"]
        summary_lines = [
            f"  目标磁盘：{w.target_disk or '(未选择)'}",
            f"  分区布局：{w.disk_layout}",
            f"  引导模式：{w.boot_mode.upper()}",
            f"  文件系统：{fs_type}",
            f"  Swap：{w.swap_size}",
            f"  磁盘加密：{'LUKS2' if w.use_luks else '无'}",
            f"  GRUB 超时：{w.grub_timeout} 秒  主题：{w.grub_theme}",
            f"  软件包：{pkg_names[w.pkg_profile]}",
            f"  语言：{w.lang}  时区：{w.timezone}",
            f"  主机名：{w.hostname}  用户：{w.first_user}",
            f"  网络接口：{w.net_iface}",
            f"  写盘模式：{'真实写盘' if self.allow_write else 'DRY-RUN（预览）'}",
        ]
        summary_lbl = QLabel("\n".join(summary_lines))
        summary_lbl.setStyleSheet(
            f"color: {v['fg']}; background: transparent; font-size: 12px;"
        )
        summary_card.add_widget(summary_lbl)
        self.body_layout.addWidget(summary_card)

        # 磁盘空间估算（参照 deepin v25 磁盘空间检查）
        disk_card = LingmoCard("磁盘空间估算")
        disk_lines = ["预估安装大小："]
        if w.target_disk and w.disks:
            disk = next((d for d in w.disks if d.name == w.target_disk), None)
            if disk:
                # 估算：rootfs 约 4GB + swap + EFI 512MB
                est_root = 4  # GB
                est_efi = 0.5  # GB
                est_swap = 0
                if w.swap_size == "auto":
                    est_swap = max(2, min(8, disk.size_bytes // (1024**3) // 8))
                elif w.swap_size.endswith("G"):
                    est_swap = int(w.swap_size[:-1] or 0)
                est_total = est_root + est_efi + est_swap
                disk_lines.append(f"  根分区：~{est_root} GB")
                disk_lines.append(f"  EFI 分区：~{est_efi} GB")
                if est_swap > 0:
                    disk_lines.append(f"  Swap：~{est_swap} GB")
                disk_lines.append(f"  总计：~{est_total:.1f} GB")
                disk_lines.append(f"  可用空间：{hardware.format_size(disk.size_bytes)}")
                if disk.size_bytes / (1024**3) < est_total:
                    disk_lines.append(
                        "  ⚠ 可用空间不足，建议选择更大磁盘"
                    )
                else:
                    disk_lines.append("  ✓ 空间充足")
        disk_lbl = QLabel("\n".join(disk_lines))
        disk_lbl.setStyleSheet(
            f"color: {v['fg']}; background: transparent; font-size: 12px;"
        )
        disk_card.add_widget(disk_lbl)
        self.body_layout.addWidget(disk_card)

        if getattr(self.w, "plan", None) and self.w.plan.mount_table:
            plan_card = LingmoCard("分区方案")
            lines = ["分区方案："]
            for part, mp in sorted(self.w.plan.mount_table.items()):
                mp_str = "[SWAP]" if mp == "[SWAP]" else mp
                lines.append(f"  {part}  →  {mp_str}")
            lbl = QLabel("\n".join(lines))
            lbl.setStyleSheet(
                f"color: {v['fg']}; background: transparent;"
            )
            plan_card.add_widget(lbl)
            self.body_layout.addWidget(plan_card)

        cmd_card = LingmoCard("分区命令预览（DRY-RUN）")
        self.cmd_box = QTextEdit()
        self.cmd_box.setReadOnly(True)
        self.cmd_box.setMaximumHeight(200)
        self.cmd_box.setPlainText("（点击\"开始安装\"后生成）\n")
        cmd_card.add_widget(self.cmd_box)
        self.body_layout.addWidget(cmd_card)

        # 安装日志查看器（参照 deepin v25 实时日志）
        log_card = LingmoCard("安装日志")
        log_row = QHBoxLayout()
        self.install_log = QTextEdit()
        self.install_log.setReadOnly(True)
        self.install_log.setMaximumHeight(150)
        self.install_log.setPlainText("（安装开始后此处显示实时日志）")
        self.install_log.setStyleSheet(
            f"background: {v['surface_1']}; color: {v['fg']};"
            f" font-family: 'Monospace'; font-size: 11px;"
        )
        log_row.addWidget(self.install_log, 1)

        # 日志导出按钮（参照 deepin v25 日志导出）
        export_btn = QPushButton("导出日志")
        export_btn.clicked.connect(self._export_install_log)
        log_row.addWidget(export_btn)
        log_card.add_layout(log_row)
        self.body_layout.addWidget(log_card)

        # 安装期间细粒度进度
        self.install_progress = LingmoProgress(label="准备安装…")
        self.body_layout.addWidget(self.install_progress)

    def _page_done(self):
        v = self._theme.values
        rep = self.w.summary()
        lines = [
            f"目标盘：{rep.get('target_disk', '')}",
            f"布局：{rep.get('layout', '')}",
            f"引导：{rep.get('boot_mode', '')}",
            f"语言：{rep.get('lang', '')}  时区：{rep.get('timezone', '')}",
            f"主机名：{rep.get('hostname', 'yuchenos')}",
            f"首个用户：{rep.get('first_user', '')}",
            f"根文件系统：{rep.get('root_fs', '')}",
            f"Swap：{rep.get('swap_size', 'auto')}",
            f"磁盘加密：{'LUKS2' if rep.get('use_luks') else '无'}",
            f"GRUB 超时：{rep.get('grub_timeout', 5)} 秒  主题：{rep.get('grub_theme', 'auto')}",
            f"软件包配置档：{['标准', '最小', '完整'][rep.get('pkg_profile', 0)]}",
            f"自动登录：{'是' if rep.get('auto_login') else '否'}",
            f"引导程序位置：{rep.get('bootloader_location', 'auto')}",
            f"内核版本：{rep.get('kernel_version', 'auto')}",
            f"A/B 分区回滚：{'是' if rep.get('use_ab_partition') else '否'}",
            f"LVM 灵活扩容：{'是' if rep.get('use_lvm') else '否'}",
            f"写盘：{'是' if self.allow_write else '否（dry-run）'}",
        ]
        done_card = LingmoCard("安装汇总")
        lbl = QLabel("<br>".join(lines))
        lbl.setStyleSheet(
            f"color: {v['fg']}; background: transparent;"
        )
        done_card.add_widget(lbl)
        self.body_layout.addWidget(done_card)

        # 安装日志查看（参照 deepin v25 实时日志）
        if self.w.install_log:
            log_card = LingmoCard("安装日志")
            log_box = QTextEdit()
            log_box.setReadOnly(True)
            log_box.setPlainText("\n".join(self.w.install_log))
            log_box.setStyleSheet(
                f"background: {v['surface_1']}; color: {v['fg']};"
                f" font-family: 'Monospace'; font-size: 11px;"
            )
            log_card.add_widget(log_box)
            self.body_layout.addWidget(log_card)

        ir = rep.get("install_report", {})
        if ir:
            nxt = QLabel(f"下一步：{ir.get('next', '')}")
            nxt.setStyleSheet(
                f"color: {v['fg_2']}; background: transparent;"
            )
            self.body_layout.addWidget(nxt)
        for e in rep.get("errors", []):
            err_lbl = QLabel(f"✗ {e}")
            err_lbl.setStyleSheet(
                f"color: {v['danger']}; background: transparent;"
            )
            self.body_layout.addWidget(err_lbl)

        # 安装完成重启提示（参照 deepin v25 安装完成页面）
        if not rep.get("errors"):
            reboot_card = LingmoCard("安装完成")
            reboot_lbl = QLabel(
                "✓ 安装已完成！\n\n"
                "请重启计算机以启动新安装的 YuchenOS。\n"
                "重启后首次启动将自动完成时区、用户配置和软件更新。"
            )
            reboot_lbl.setWordWrap(True)
            reboot_lbl.setStyleSheet(
                f"color: {v['success']}; background: transparent;"
                f" font-size: 13px;"
            )
            reboot_card.add_widget(reboot_lbl)

            # 「继续使用 Live 环境」选项（参照 LingmoOS 安装完成页）
            live_btn = QPushButton("继续使用 Live 环境（不重启）")
            live_btn.setStyleSheet(
                f"background: transparent; color: {v['fg_2']};"
                f" border: 1px solid {v['border']};"
                f" border-radius: 6px; padding: 8px 16px;"
            )
            live_btn.clicked.connect(lambda: self.button_row.set_status(
                "已选择继续使用 Live 环境，重启后可随时再次进入安装器", kind="info",
            ))
            reboot_card.add_widget(live_btn)
            self.body_layout.addWidget(reboot_card)

    def _disk_summary_card(self):
        """可用磁盘卡片（复用于 WELCOME / DISK 页）。"""
        card = LingmoCard("可用磁盘")
        usable = self.w.usable_disks()
        self._disk_vars = {}
        for d in usable:
            cb = QCheckBox(
                f"{d.name} ({hardware.format_size(d.size_bytes)})"
            )
            self._disk_vars[d.name] = cb
            cb.toggled.connect(self._on_disk_toggled)
            card.add_widget(cb)
        blocked = [d for d in self.w.disks if not d.usable()]
        for d in blocked:
            lbl = QLabel(f"✗ {d.name} — {d.guardrail}")
            lbl.setStyleSheet(
                f"color: {self._theme.values['danger']};"
                f" background: transparent;"
            )
            card.add_widget(lbl)
        self.body_layout.addWidget(card)

    def _on_disk_toggled(self, checked: bool):
        """磁盘勾选变化时同步 wizard.target_disk（单选语义）。"""
        if not checked:
            return
        for name, cb in self._disk_vars.items():
            if cb.isChecked():
                self.w.target_disk = name
                return

    # ------------------------------------------------------------
    # 导航与状态同步
    # ------------------------------------------------------------

    def _refresh(self) -> None:
        """从 Wizard 同步硬件/外设数据到当前会话。"""
        self.w._refresh()
        self.button_row.set_status("")

    def _render(self) -> None:
        """清空内容区并重绘当前阶段页面 + 更新按钮状态。"""
        while self.body_layout.count():
            item = self.body_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        st = self.w.stage
        idx = self.w.stage_index()
        self.stepper.set_current(idx)
        # 进度条：WELCOME=0 → DONE=9，映射为 0..100
        self.progress.setValue(int(idx / (len(wizard.STAGES) - 1) * 100))
        self._update_stage_title()
        # 动态生成当前页
        page_method = getattr(self, f"_page_{st.lower()}", None)
        if page_method:
            page_method()
        else:
            QLabel(f"⚠ 未实现页面: {st}")
        # 底部按钮状态
        can_back = idx > 0
        if st == "INSTALL":
            self.button_row.set_nav_state(
                can_back, "开始安装", next_enabled=True,
            )
        elif st == "DONE":
            self.button_row.set_nav_state(
                can_back, "完成", next_enabled=False,
            )
        else:
            self.button_row.set_nav_state(
                can_back, "下一步 →", next_enabled=True,
            )
        self.button_row.set_status("")

    def _update_stage_title(self):
        """更新标题栏显示当前阶段图标+名称。"""
        stage = getattr(self.w, "stage", "WELCOME")
        title = self.STAGE_TITLES.get(stage, stage)
        icon_name = self.STAGE_ICONS.get(stage)
        if icon_name:
            icon = self._icon_engine.get_icon(icon_name, size=20)
            if not icon.isNull():
                self.title_lbl.setPixmap(icon.pixmap(20, 20))
        self.title_lbl.setText(f"YuchenOS 安装向导 — {title}")

    def _check_pwd_strength(self):
        """密码强度检查（参照 deepin v25 密码强度指示）。"""
        if not hasattr(self, "pwd_v"):
            return
        pwd = self.pwd_v.text()
        if not pwd:
            self.pwd_strength_lbl.setText("")
            return
        score = 0
        if len(pwd) >= 8:
            score += 1
        if len(pwd) >= 12:
            score += 1
        if any(c.islower() for c in pwd):
            score += 1
        if any(c.isupper() for c in pwd):
            score += 1
        if any(c.isdigit() for c in pwd):
            score += 1
        if any(not c.isalnum() for c in pwd):
            score += 1
        levels = [
            ("弱", "danger"),
            ("一般", "warning"),
            ("中等", "warning"),
            ("良好", "success"),
            ("强", "success"),
            ("非常强", "success"),
        ]
        text, color = levels[min(score, len(levels) - 1)]
        self.pwd_strength_lbl.setText(f"密码强度：{text}")
        self.pwd_strength_lbl.setStyleSheet(
            f"color: {self._theme.values[color]}; background: transparent;"
        )

    def _check_pwd_match(self):
        """密码确认匹配检查。"""
        if not hasattr(self, "pwd_v") or not hasattr(self, "pwd_confirm_v"):
            return
        pwd = self.pwd_v.text()
        confirm = self.pwd_confirm_v.text()
        if not confirm:
            return
        if pwd == confirm:
            self.pwd_strength_lbl.setStyleSheet(
                f"color: {self._theme.values['success']}; background: transparent;"
            )
        else:
            self.pwd_strength_lbl.setStyleSheet(
                f"color: {self._theme.values['danger']}; background: transparent;"
            )

    def _collect_form(self) -> None:
        """将 UI 控件的值写回 wizard 实例。"""
        w = self.w
        if hasattr(self, "lang_v"):
            w.lang = self.lang_v.currentText()
        if hasattr(self, "tz_v"):
            tz_text = self.tz_v.currentText()
            w.timezone = tz_text.split("  —")[0].strip() if "  —" in tz_text else tz_text
        if hasattr(self, "km_v"):
            w.keymap = self.km_v.currentText()
        if self._disk_vars:
            selected = next(
                (name for name, cb in self._disk_vars.items()
                 if cb.isChecked()), "",
            )
            w.target_disk = selected
        if hasattr(self, "mir_v"):
            w.source_rootfs = self.mir_v.text()
        if hasattr(self, "net_iface_v"):
            w.net_iface = self.net_iface_v.currentData() or "auto"
        if hasattr(self, "user_v"):
            w.first_user = self.user_v.text() or "yuchen"
        if hasattr(self, "pwd_v"):
            w.user_password = self.pwd_v.text()
        if hasattr(self, "auto_login_v"):
            w.auto_login = self.auto_login_v.isChecked()
        if hasattr(self, "hostname_v"):
            w.hostname = self.hostname_v.text().strip() or "yuchenos"
        if hasattr(self, "efi_v"):
            w.use_efi = self.efi_v.isChecked()
            # UEFI 复选框是 boot_mode 的用户覆盖入口（_refresh 自动判定会被它压过）
            w.boot_mode = "uefi" if w.use_efi else "bios"
        if hasattr(self, "bl_location_v"):
            w.bootloader_location = self.bl_location_v.currentData() or "auto"
        if hasattr(self, "fs_v"):
            w.root_fs = self.fs_v.currentText()
        if hasattr(self, "swap_v"):
            w.swap_size = self.swap_v.currentText()
        if hasattr(self, "home_v"):
            w.home_pct = self.home_v.value()
        if hasattr(self, "luks_v"):
            w.use_luks = self.luks_v.isChecked()
        if hasattr(self, "lvm_v"):
            w.use_lvm = self.lvm_v.isChecked()
        if hasattr(self, "grub_timeout_v"):
            w.grub_timeout = self.grub_timeout_v.value()
        if hasattr(self, "grub_theme_v"):
            w.grub_theme = self.grub_theme_v.currentText()
        if hasattr(self, "pkg_profile_v"):
            w.pkg_profile = self.pkg_profile_v.currentIndex()
        if hasattr(self, "kernel_version_v"):
            w.kernel_version = self.kernel_version_v.currentData() or "auto"
        if hasattr(self, "ab_partition_v"):
            w.use_ab_partition = self.ab_partition_v.isChecked()
        if hasattr(self, "layout_v"):
            w.disk_layout = self.layout_v.currentText()

    def _next(self) -> None:
        self._collect_form()
        if self.w.stage == "INSTALL":
            self._start_install()
            return
        if self.w.validate():
            self.w.next()
            self._render()
        else:
            self.button_row.set_status(
                "；".join(self.w.errors), kind="danger",
            )

    def _back(self) -> None:
        self._collect_form()
        self.w.back()
        self._render()

    def _start_install(self) -> None:
        """执行安装（dry-run 或真写取决于 allow_write）。同步执行。"""
        if not self.w.target_disk:
            LingmoDialog(self, "提示", "请先在磁盘页选择目标盘").exec()
            return
        if self.allow_write:
            # 危险操作二次确认（抹盘）
            dlg = LingmoDialog(
                self, "确认真实写盘",
                f"将以【真实写盘】模式执行！\n"
                f"目标盘 {self.w.target_disk} 上的数据将被清除。\n"
                f"确认继续？",
                danger=True,
            )
            if dlg.exec() != LingmoDialog.CONFIRMED:
                return
        self.next_btn.setEnabled(False)
        self.back_btn.setEnabled(False)
        self.button_row.set_status("安装中，请稍候…", kind="info")
        if hasattr(self, "install_progress"):
            self.install_progress.set_label("正在执行安装命令…")
        if hasattr(self, "install_log"):
            self.install_log.setPlainText("")
        # 安装进度阶段显示（参照 deepin v25 安装进度）
        stages = [
            "阶段 1/3：分区",
            "阶段 2/3：复制系统",
            "阶段 3/3：引导器",
        ]
        stage_idx = [0]

        def update_progress():
            """安装过程中更新进度显示。"""
            if stage_idx[0] < len(stages):
                if hasattr(self, "install_progress"):
                    self.install_progress.set_label(stages[stage_idx[0]])
                if hasattr(self, "install_log"):
                    log_text = self.install_log.toPlainText()
                    if stages[stage_idx[0]] not in log_text:
                        self.install_log.append(stages[stage_idx[0]])
                QApplication.processEvents()
                stage_idx[0] += 1

        # 同步执行（dry-run 很快；真写时 GUI 短暂卡顿但不崩）
        ok = self.w.install()
        self._on_install_finished(ok)

    def _export_install_log(self) -> None:
        """导出安装日志到文件（参照 deepin v25 日志导出）。"""
        if not hasattr(self, "install_log"):
            return
        log_text = self.install_log.toPlainText()
        if not log_text or "安装开始后" in log_text:
            self.button_row.set_status("暂无日志可导出", kind="warning")
            return
        import datetime
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"yuchenos-install-{timestamp}.log"
        # 写到 /tmp（安装介质上 /home 可能不存在）
        path = os.path.join("/tmp", filename)
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(log_text)
            self.button_row.set_status(
                f"✓ 日志已导出到 {path}", kind="success",
            )
        except OSError as e:
            self.button_row.set_status(
                f"✗ 导出失败：{e}", kind="danger",
            )

    def _on_install_finished(self, ok: bool) -> None:
        self.next_btn.setEnabled(True)
        # 填充安装日志
        if hasattr(self, "install_log") and self.w.install_log:
            self.install_log.setPlainText("\n".join(self.w.install_log))
        if ok:
            LingmoToast.show(
                self.body_container,
                "✅ 安装计划已生成（dry-run 模式）",
                "success",
            )
            self.button_row.set_status(
                "✅ 安装计划已生成（dry-run 模式）", kind="success",
            )
            self.w.stage = "DONE"
            self._render()
        else:
            self.button_row.set_status(
                "❌ 安装失败：" + "；".join(self.w.errors), kind="danger",
            )


def main(argv=None):
    app = QApplication.instance() or QApplication(argv or sys.argv)
    # Wayland 原生（已移除 X11/xcb 后端支持）
    os.environ.setdefault("QT_QPA_PLATFORM", "wayland")
    win = YuchenInstallerQt(allow_write=False)
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
