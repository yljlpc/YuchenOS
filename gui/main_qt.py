#!/usr/bin/env python3
"""
gui/main_qt.py — YuchenOS 图形安装向导（PySide6，Wayland 原生）
================================================================
借鉴 LingmoDE + Aurora DE 融合设计，完全用 PySide6 重写 GUI。
业务逻辑仍通过 core.wizard.Wizard 驱动，保持零耦合。
"""
from __future__ import annotations
import sys
import os

# 确保能从任何目录运行
_script_dir = os.path.dirname(os.path.abspath(__file__))
_project_root = os.path.dirname(_script_dir)
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

from PySide6.QtCore import Qt, QSize, Signal, QTimer
from PySide6.QtGui import QFont, QIcon, QPixmap
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QFrame, QProgressBar,
    QScrollArea, QGroupBox, QTextEdit,
    QComboBox, QLineEdit, QCheckBox, QSpinBox,
    QMessageBox, QWidget,
)
import base64

# 内联图标 SVG（使用已下载的 Lucide/Material Symbols）
ICON_SVGS = {
    "welcome": open("gui/icons/iconoven__welcome-mat.svg").read() if os.path.exists("gui/icons/iconoven__welcome-mat.svg") else None,
    "globe": open("gui/icons/lucide__globe.svg").read() if os.path.exists("gui/icons/lucide__globe.svg") else None,
    "keyboard": open("gui/icons/lucide__keyboard.svg").read() if os.path.exists("gui/icons/lucide__keyboard.svg") else None,
    "disk": open("gui/icons/lucide__hard-drive.svg").read() if os.path.exists("gui/icons/lucide__hard-drive.svg") else None,
    "download": open("gui/icons/lucide__download.svg").read() if os.path.exists("gui/icons/lucide__download.svg") else None,
    "user": open("gui/icons/lucide__user.svg").read() if os.path.exists("gui/icons/lucide__user.svg") else None,
    "settings": open("gui/icons/lucide__settings.svg").read() if os.path.exists("gui/icons/lucide__settings.svg") else None,
    "usb": open("gui/icons/lucide__usb.svg").read() if os.path.exists("gui/icons/lucide__usb.svg") else None,
    "install": open("gui/icons/material-symbols__install-desktop.svg").read() if os.path.exists("gui/icons/material-symbols__install-desktop.svg") else None,
    "check": open("gui/icons/lucide__check.svg").read() if os.path.exists("gui/icons/lucide__check.svg") else None,
    "arrow-left": open("gui/icons/lucide__arrow-left.svg").read() if os.path.exists("gui/icons/lucide__arrow-left.svg") else None,
    "arrow-right": open("gui/icons/lucide__arrow-right.svg").read() if os.path.exists("gui/icons/lucide__arrow-right.svg") else None,
}

def _make_icon(svg_str: str, color: str = "#2e5cf6", size: int = 20) -> QIcon:
    """从 SVG 字符串创建带颜色的 QIcon。"""
    if not svg_str:
        return QIcon()
    # 替换 stroke="currentColor" 为实际颜色
    colored = svg_str.replace('stroke="currentColor"', f'stroke="{color}"')
    b64 = base64.b64encode(colored.encode()).decode()
    pm = QPixmap()
    pm.loadFromData(base64.b64decode(f"data:image/svg+xml;base64,{b64}".encode()))
    if pm.isNull():
        return QIcon()
    return QIcon(pm.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation))

from core import hardware, wizard, peripheral
from gui.theme_qt import get_theme


class YuchenInstallerQt(QMainWindow):
    """YuchenOS 安装向导 PyQt6 版本。"""
    
    STAGE_TITLES = {
        "WELCOME": "欢迎", "LANGUAGE": "语言", "KEYMAP": "键盘布局",
        "DISK": "磁盘分区", "MIRROR": "软件源", "USER": "创建用户",
        "ADVANCED": "高级选项", "PERIPHERAL": "设备体检",
        "INSTALL": "确认并安装", "DONE": "安装完成",
    }

    def __init__(self, allow_write: bool = False):
        super().__init__()
        self.allow_write = allow_write
        self._theme = get_theme(mode="light", accent="blue")
        self._build_ui()
        self._refresh()
        self._render()

    def _build_ui(self):
        """构建主界面框架。"""
        self.setWindowTitle("YuchenOS 安装向导 — Qt 版")
        self.setMinimumSize(800, 600)
        
        # 中央部件
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        
        v = self._theme.values
        
        # 顶部工具栏
        toolbar = QFrame()
        toolbar.setObjectName("toolbar")
        toolbar.setStyleSheet(f"background-color: {v['topbar_bg']}; padding: 8px;")
        tb_layout = QHBoxLayout(toolbar)
        tb_layout.setContentsMargins(16, 8, 16, 8)
        
        self.title_lbl = QLabel("YuchenOS 安装向导")
        self.title_lbl.setObjectName("titleLbl")
        tb_layout.addWidget(self.title_lbl)
        tb_layout.addStretch()
        
        btn_close = QPushButton("✕")
        btn_close.clicked.connect(self.close)
        tb_layout.addWidget(btn_close)
        layout.addWidget(toolbar)
        
        # 进度条
        progress_frame = QFrame()
        progress_frame.setMaximumHeight(6)
        p_layout = QVBoxLayout(progress_frame)
        self.progress = QProgressBar()
        self.progress.setMaximumHeight(4)
        self.progress.setTextVisible(False)
        p_layout.addWidget(self.progress)
        layout.addWidget(progress_frame)
        
        # 主内容区（可滚动）
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setStyleSheet(f"background-color: {v['surface_2']}; border: none;")
        self.body_container = QWidget()
        self.body_layout = QVBoxLayout(self.body_container)
        self.body_layout.setAlignment(Qt.AlignTop)
        self.body_layout.setContentsMargins(24, 20, 24, 20)
        self.scroll.setWidget(self.body_container)
        layout.addWidget(self.scroll)
        
        # 底部按钮
        bot = QFrame()
        bot.setStyleSheet(f"background-color: {v['bg']}; padding: 12px 24px;")
        bot_layout = QHBoxLayout(bot)

        self.back_btn = QPushButton("← 上一步")
        if ICON_SVGS.get("arrow-left"):
            self.back_btn.setIcon(_make_icon(ICON_SVGS["arrow-left"]))
            self.back_btn.setIconSize(QSize(20, 20))
        self.back_btn.clicked.connect(self._back)
        self.next_btn = QPushButton("下一步 →")
        if ICON_SVGS.get("arrow-right"):
            self.next_btn.setIcon(_make_icon(ICON_SVGS["arrow-right"], "#2e5cf6"))
            self.next_btn.setIconSize(QSize(20, 20))
        self.next_btn.setObjectName("accentBtn")
        self.next_btn.clicked.connect(self._next)
        self.status_lbl = QLabel()

        bot_layout.addWidget(self.back_btn)
        bot_layout.addStretch()
        bot_layout.addWidget(self.status_lbl)
        bot_layout.addWidget(self.next_btn)
        layout.addWidget(bot)

    def _page_welcome(self):
        v = self._theme.values
        lbl = QLabel(
            "<b>YuchenOS 图形安装器</b><br><br>"
            "参照 openKylin / Debian 安装流程研发。<br>"
            "本向导将：探测硬件 → 分区 → 复制系统 → 装引导器 → 完成。<br><br>"
            "默认 DRY-RUN（只生成命令预览，不写盘）。",
            wordWrap=True
        )
        lbl.setFont(QFont("Microsoft YaHei", 13))
        lbl.setStyleSheet(f"color: {v['fg']}; background: transparent;")
        self.body_layout.addWidget(lbl)
        self._disk_summary_qt()

    def _page_language(self):
        grp = QGroupBox("系统语言")
        lay = QVBoxLayout(grp)
        self.lang_v = QComboBox()
        for l in ["zh_CN.UTF-8", "en_US.UTF-8", "ja_JP.UTF-8"]:
            self.lang_v.addItem(l)
        self.lang_v.setCurrentText(self.w.lang)
        lay.addWidget(self.lang_v)
        self.body_layout.addWidget(grp)

    def _page_keymap(self):
        grp = QGroupBox("键盘布局")
        lay = QVBoxLayout(grp)
        self.km_v = QComboBox()
        for k in ["us", "cn", "jp", "colemak"]:
            self.km_v.addItem(k)
        self.km_v.setCurrentText(self.w.keymap)
        lay.addWidget(self.km_v)
        self.body_layout.addWidget(grp)

    def _page_disk(self):
        self._disk_summary_qt()
        grp = QGroupBox("布局")
        lay = QVBoxLayout(grp)
        self.layout_v = QComboBox()
        self.layout_v.addItems(["wipe", "custom"])
        self.layout_v.setCurrentText(self.w.disk_layout)
        lay.addWidget(self.layout_v)
        self.body_layout.addWidget(grp)

    def _page_mirror(self):
        grp = QGroupBox("软件源 / 安装介质（rootfs 来源）")
        lay = QVBoxLayout(grp)
        self.mir_v = QLineEdit(self.w.source_rootfs)
        lay.addWidget(self.mir_v)
        hint = QLabel("示例：/yuchen/rootfs.img（live 环境挂载点）")
        hint.setStyleSheet("color: #8a95a6;")
        lay.addWidget(hint)
        self.body_layout.addWidget(grp)

    def _page_user(self):
        grp = QGroupBox("首个用户名")
        lay = QVBoxLayout(grp)
        self.user_v = QLineEdit(self.w.first_user)
        lay.addWidget(self.user_v)
        self.efi_v = QCheckBox("启用 UEFI 引导（存在 EFI 分区时）")
        self.efi_v.setChecked(self.w.use_efi)
        lay.addWidget(self.efi_v)
        self.body_layout.addWidget(grp)

    def _page_advanced(self):
        # 根文件系统选择
        fs_grp = QGroupBox("根文件系统")
        fs_lay = QVBoxLayout(fs_grp)
        self.fs_v = QComboBox()
        for fs in ["ext4", "btrfs"]:
            self.fs_v.addItem(fs)
        self.fs_v.setCurrentText(self.w.root_fs)
        fs_lay.addWidget(self.fs_v)
        self.body_layout.addWidget(fs_grp)

        # Swap 设置
        sw_grp = QGroupBox("交换空间（Swap）")
        sw_lay = QHBoxLayout(sw_grp)
        self.swap_v = QComboBox()
        self.swap_v.addItems(["auto", "0", "2G", "4G", "8G", "16G"])
        self.swap_v.setCurrentText(self.w.swap_size)
        sw_lay.addWidget(QLabel("大小:"))
        sw_lay.addWidget(self.swap_v)
        self.body_layout.addWidget(sw_grp)

        # Home 分区比例
        hm_grp = QGroupBox("Home 分区比例（仅 hbsplit 模式）")
        hm_lay = QVBoxLayout(hm_grp)
        self.home_v = QSpinBox()
        self.home_v.setRange(10, 90)
        self.home_v.setValue(self.w.home_pct)
        self.home_v.setSuffix(" %")
        hm_lay.addWidget(self.home_v)
        self.body_layout.addWidget(hm_grp)

    def _page_peripheral(self):
        advices = self.w.scan_peripherals()
        s = peripheral.summary(advices)
        v = self._theme.values

        if not advices:
            lbl = QLabel("未检测到 USB 外设。")
            lbl.setStyleSheet(f"color: {v['fg_2']};")
            self.body_layout.addWidget(lbl)
            return

        head = (f"检测到 {s['total']} 个 USB 设备：已有开源驱动 "
                f"{s['has_driver']} 个，内核原生支持 {s['counts']['low']} 个")
        lbl = QLabel(head)
        lbl.setStyleSheet(f"color: {v['fg']}; font-weight: bold;")
        self.body_layout.addWidget(lbl)

        detail = QTextEdit()
        detail.setReadOnly(True)
        detail.setText("选中设备查看详情（功能开发中...）")
        detail.setStyleSheet(f"background: {v['surface_1']}; color: {v['fg']};")
        self.body_layout.addWidget(detail)

    def _page_install(self):
        v = self._theme.values
        self._collect_form()
        
        if getattr(self.w, 'plan', None) and self.w.plan.mount_table:
            lines = ["分区方案："]
            for part, mp in sorted(self.w.plan.mount_table.items()):
                mp_str = "[SWAP]" if mp == "[SWAP]" else mp
                lines.append(f"  {part}  →  {mp_str}")
            lbl = QLabel("\n".join(lines))
            lbl.setStyleSheet(f"color: {v['fg']}; background: transparent;")
            self.body_layout.addWidget(lbl)

        cmd_lbl = QLabel("<b>将执行的分区命令（DRY-RUN 预览）</b>")
        self.body_layout.addWidget(cmd_lbl)
        self.cmd_box = QTextEdit()
        self.cmd_box.setReadOnly(True)
        self.cmd_box.setMaximumHeight(200)
        self.cmd_box.setStyleSheet(f"background: {v['surface_1']}; color: {v['fg']};")
        self.cmd_box.setPlainText("（点击\"开始安装\"后生成）\n")
        self.body_layout.addWidget(self.cmd_box)

    def _page_done(self):
        v = self._theme.values
        rep = self.w.summary()
        lines = [
            f"目标盘：{rep.get('target_disk', '')}",
            f"布局：{rep.get('layout', '')}",
            f"引导：{rep.get('boot_mode', '')}",
            f"首个用户：{rep.get('first_user', '')}",
            f"根文件系统：{rep.get('root_fs', '')}",
            f"Swap：{rep.get('swap_size', 'auto')}",
            f"写盘：{'是' if self.allow_write else '否（dry-run）'}",
        ]
        lbl = QLabel("<br>".join(lines))
        lbl.setStyleSheet(f"color: {v['fg']}; background: transparent;")
        self.body_layout.addWidget(lbl)

        ir = rep.get("install_report", {})
        if ir:
            lbl2 = QLabel(f"下一步：{ir.get('next', '')}")
            self.body_layout.addWidget(lbl2)

        for e in rep.get("errors", []):
            err_lbl = QLabel(f"✗ {e}")
            err_lbl.setStyleSheet("color: #e5544b;")
            self.body_layout.addWidget(err_lbl)

    def _disk_summary_qt(self):
        v = self._theme.values
        grp = QGroupBox("可用磁盘")
        lay = QVBoxLayout(grp)
        usable = self.w.usable_disks()
        self._disk_vars = {}
        for d in usable:
            cb = QCheckBox(f"{d.name} ({hardware.format_size(d.size_bytes)})")
            var = type('Var', (), {'checked': False})()
            setattr(self, f"dv_{d.name}", var)
            cb.toggled.connect(lambda checked, v=var: setattr(v, 'checked', checked))
            lay.addWidget(cb)
            self._disk_vars[d.name] = cb
        blocked = [d for d in self.w.disks if not d.usable()]
        for d in blocked:
            lbl = QLabel(f"✗ {d.name} — {d.guardrail}")
            lbl.setStyleSheet(f"color: #e5544b;")
            lay.addWidget(lbl)
        self.body_layout.addWidget(grp)
