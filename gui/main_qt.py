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
sys.path.insert(0, ".")

from PySide6.QtCore import Qt, QSize, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QFrame, QProgressBar,
    QScrollArea, QGroupBox, QRadioButton, QTextEdit,
    QComboBox, QLineEdit, QCheckBox, QSpinBox,
    QTreeWidget, QTreeWidgetItem, QMessageBox,
)

from core import hardware, wizard, peripheral
from gui.theme_qt import get_theme
from gui.components_qt import LingmoWindow, LingmoAppBar, LingmoPanel


class YuchenInstallerQt:
    STAGE_TITLES = {
        "WELCOME": "欢迎", "LANGUAGE": "语言", "KEYMAP": "键盘布局",
        "DISK": "磁盘分区", "MIRROR": "软件源", "USER": "创建用户",
        "ADVANCED": "高级选项", "PERIPHERAL": "设备体检",
        "INSTALL": "确认并安装", "DONE": "安装完成",
    }

    def __init__(self, root: LingmoWindow, allow_write: bool = False):
        self.w = wizard.Wizard(allow_write=allow_write)
        self.allow_write = allow_write
        self.root = root
        self._theme = get_theme(mode="light", accent="blue")
        self._build_shell()
        self._refresh()
        self._render()

    def _build_shell(self):
        v = self._theme.values
        layout = QVBoxLayout(self.root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # 顶部栏
        self.appbar = LingmoAppBar()
        self.appbar.setTitle("YuchenOS 安装向导")
        layout.addWidget(self.appbar)

        # 进度条区域
        progress_frame = QFrame()
        progress_layout = QVBoxLayout(progress_frame)
        self.progress = QProgressBar()
        self.progress.setMaximumHeight(6)
        self.progress.setTextVisible(False)
        progress_layout.addWidget(self.progress)
        layout.addWidget(progress_frame)

        # 主内容区（可滚动）
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setStyleSheet(f"background-color: {v['surface_2']};")
        self.body_container = QWidget()
        self.body_layout = QVBoxLayout(self.body_container)
        self.body_layout.setAlignment(Qt.AlignTop)
        self.body_layout.setContentsMargins(24, 20, 24, 20)
        self.scroll.setWidget(self.body_container)
        layout.addWidget(self.scroll)

        # 底部按钮栏
        bot = QHBoxLayout()
        bot.setContentsMargins(24, 12, 24, 16)
        self.back_btn = QPushButton("← 上一步")
        self.back_btn.clicked.connect(self._back)
        self.next_btn = QPushButton("下一步 →")
        self.next_btn.setObjectName("accentBtn")
        self.next_btn.clicked.connect(self._next)
        self.status_lbl = QLabel()
        bot.addWidget(self.back_btn)
        bot.addStretch()
        bot.addWidget(self.status_lbl, alignment=Qt.AlignRight)
        bot.addWidget(self.next_btn)
        layout.addLayout(bot)

        # 控制面板
        self.control_panel = LingmoPanel(self.root)

    # ---- 导航 ----
    def _refresh(self):
        self.w._refresh()

    def _render(self):
        for i in reversed(range(self.body_layout.count())):
            self.body_layout.itemAt(i).widget().setParent(None)
        st = self.w.stage
        idx = self.w.stage_index()
        self.progress.setValue(idx)
        self.appbar.setTitle(self.STAGE_TITLES[st])
        self.status_lbl.setText("")
        getattr(self, f"_page_{st.lower()}")()
        self.back_btn.setEnabled(idx > 0)
        self.next_btn.setText(
            "开始安装" if st == "INSTALL" else ("完成" if st == "DONE" else "下一步 →")
        )

    def _collect_form(self):
        for attr in ("lang_v", "km_v", "mir_v", "user_v"):
            v = getattr(self, attr, None)
            if v is None:
                continue
            val = v.currentText() if hasattr(v, 'currentText') else v.text()
            if attr == "lang_v": self.w.lang = val
            elif attr == "km_v": self.w.keymap = val
            elif attr == "mir_v": self.w.source_rootfs = val
            elif attr == "user_v": self.w.first_user = val
        if hasattr(self, "layout_v"):
            self.w.disk_layout = self.layout_v.currentText().lower()
        if hasattr(self, "efi_v"):
            self.w.use_efi = self.efi_v.isChecked()
        if hasattr(self, "fs_v"):
            self.w.root_fs = self.fs_v.currentText().lower()
        if hasattr(self, "swap_v"):
            self.w.swap_size = self.swap_v.currentText()
        if hasattr(self, "home_v"):
            self.w.home_pct = self.home_v.value()
        self.w.target_disk = self._selected_disk()

    def _next(self):
        self._collect_form()
        if self.w.stage == "INSTALL":
            self._start_install()
            return
        if self.w.validate():
            self.w.next()
            self._render()
        else:
            self.status_lbl.setText("；".join(self.w.errors))
            self.status_lbl.setStyleSheet("color: #e5544b;")

    def _back(self):
        self._collect_form()
        self.w.back()
        self._render()

    def _selected_disk(self) -> str:
        for d in self.w.disks:
            var = getattr(self, f"dv_{d.name}", None)
            if var and var.isChecked():
                return d.name
        return ""

    # ---- 各阶段页面 ----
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
        v = self._theme.values
        grp = QGroupBox("系统语言")
        grp.setStyleSheet(f"color: {v['fg_2']};")
        lay = QVBoxLayout(grp)
        self.lang_v = QComboBox()
        for l in ["zh_CN.UTF-8", "en_US.UTF-8", "ja_JP.UTF-8"]:
            self.lang_v.addItem(l)
        self.lang_v.setCurrentText(self.w.lang)
        lay.addWidget(self.lang_v)
        self.body_layout.addWidget(grp)

    def _page_keymap(self):
        v = self._theme.values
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
        self._build_part_table_qt()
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
        v = self._theme.values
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

        tree = QTreeWidget()
        tree.setHeaderLabels(["设备", "状态", "VID:PID", "接口类"])
        tree.setColumnWidth(0, 200)
        tree.setColumnWidth(1, 100)
        tree.setColumnWidth(2, 90)
        tree.setColumnWidth(3, 120)
        for a in advices:
            item = QTreeWidgetItem([
                a.device.display_name,
                a.status_text,
                a.device.vid_pid,
                a.device.class_text,
            ])
            color_map = {"ok": "#2eb872", "medium": "#e9a23b", "high": "#e5544b"}
            item.setForeground(1, QColor(color_map.get(a.risk, "#555")))
            tree.addTopLevelItem(item)
        self.body_layout.addWidget(tree)

        detail = QTextEdit()
        detail.setReadOnly(True)
        detail.setText("选中上表中的设备查看详情。")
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

    # ---- 磁盘摘要 ----
    def _disk_summary_qt(self):
        v = self._theme.values
        grp = QGroupBox("可用磁盘")
        lay = QVBoxLayout(grp)
        usable = self.w.usable_disks()
        for d in usable:
            cb = QCheckBox(f"{d.name} ({hardware.format_size(d.size_bytes)})")
            var = getattr(self, f"dv_{d.name}", None)
            if var is None:
                cur = self.w.target_disk == d.name
                var = type('BoolVar', (), {'_val': cur})()
                setattr(self, f"dv_{d.name}", var)
            cb.setChecked(var._val)
            cb.stateChanged.connect(lambda s, dd=d: setattr(getattr(self, f"dv_{dd.name}"), '_val', bool(s)))
            lay.addWidget(cb)
        blocked = [d for d in self.w.disks if not d.usable()]
        for d in blocked:
            lbl = QLabel(f"✗ {d.name} — {d.guardrail}")
            lbl.setStyleSheet(f"color: #e5544b;")
            lay.addWidget(lbl)
        self.body_layout.addWidget(grp)

    def _build_part_table_qt(self):
        grp = QGroupBox("目标盘分区（选中磁盘后显示）")
        lay = QVBoxLayout(grp)
        self.part_table = QTextEdit()
        self.part_table.setReadOnly(True)
        self.part_table.setMaximumHeight(120)
        lay.addWidget(self.part_table)
        self.body_layout.addWidget(grp)
        # 延迟填充
        QTimer.singleShot(50, self._fill_parts_qt)

    def _fill_parts_qt(self):
        name = self._selected_disk()
        if not name:
            self.part_table.setPlainText("(尚未选择目标磁盘)")
            return
        d = next((x for x in self.w.disks if x.name == name), None)
        if d is None:
            self.part_table.setPlainText(f"{name} 不存在")
            return
        lines = []
        for p in d.partitions:
            lines.append(f"  {p.name:<14} {hardware.format_size(p.size_bytes):>8}  "
                        f"{p.fs_type or '未格式化':<8} {p.mountpoint or ''}")
        self.part_table.setPlainText("\n".join(lines) if lines else "（无分区）")


def main():
    allow_write = "--allow-write" in sys.argv
    # Wayland/XCB 兼容
    os.environ.setdefault("QT_QPA_PLATFORM", "wayland;xcb")
    app = QApplication(sys.argv)
    
    theme = get_theme(mode="light", accent="blue")
    theme.apply_to_app(app)
    
    win = LingmoWindow()
    win.setWindowTitle("YuchenOS 安装向导 — Aurora 融合主题")
    installer = YuchenInstallerQt(win, allow_write=allow_write)
    win.resize(800, 640)
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
