#!/usr/bin/env python3
"""
gui/main_qt.py — YuchenOS 图形安装向导（PySide6，Wayland 原生）
================================================================
借鉴 LingmoDE + Aurora DE 融合设计，完全用 PySide6 重写 GUI。
业务逻辑仍通过 core.wizard.Wizard 驱动，保持零耦合。
图标风格参考 Lucide（线性）、elementary OS、Breeze 规范。
"""
from __future__ import annotations

import os
import sys

_script_dir = os.path.dirname(os.path.abspath(__file__))
_project_root = os.path.dirname(_script_dir)
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)


from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core import hardware, peripheral, wizard
from gui.icon_engine import IconEngine
from gui.theme_qt import get_theme


class YuchenInstallerQt(QMainWindow):
    """YuchenOS 安装向导 PyQt6 版本。"""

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
        self._build_ui()
        self._refresh()
        self._render()

    def _make_icon(self, name: str, color: str | None = None, size: int = 20) -> QIcon:
        """从图标引擎获取 MIUI 风格图标

        Args:
            name: 图标名称（对应 ui_style/*.svg）
            color: 颜色覆盖（MIUI 图标自带渐变，默认不使用）
            size: 目标尺寸

        Returns:
            QIcon 对象
        """
        return self._icon_engine.get_icon(name, size=size)

    def _update_stage_title(self):
        """更新标题栏显示当前阶段图标+名称。"""
        stage = getattr(self.w, 'stage', 'WELCOME')
        title = self.STAGE_TITLES.get(stage, stage)
        icon_name = self.STAGE_ICONS.get(stage)
        if icon_name:
            icon = self._make_icon(icon_name, size=20)
            if not icon.isNull():
                self.title_lbl.setPixmap(icon.pixmap(20, 20))
        self.title_lbl.setText(f"YuchenOS 安装向导 — {title}")

    def _build_ui(self):
        """构建主界面框架。"""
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
        toolbar.setStyleSheet(f"background-color: {v['topbar_bg']}; padding: 8px 16px;")
        tb_layout = QHBoxLayout(toolbar)
        tb_layout.setContentsMargins(16, 8, 16, 8)

        logo_lbl = QLabel("💿 ")
        logo_lbl.setFont(QFont("Segoe UI Emoji", 18))
        tb_layout.addWidget(logo_lbl)

        self.title_lbl = QLabel("YuchenOS 安装向导")
        self.title_lbl.setObjectName("titleLbl")
        self.title_lbl.setFont(QFont("Microsoft YaHei", 14, QFont.Bold))
        tb_layout.addWidget(self.title_lbl)
        tb_layout.addStretch()

        btn_close = QPushButton("✕")
        btn_close.setStyleSheet("""
            QPushButton { background: transparent; border: none; color: #5f6368; font-size: 14px; }
            QPushButton:hover { background: #e8eaed; border-radius: 4px; }
        """)
        btn_close.clicked.connect(self.close)
        tb_layout.addWidget(btn_close)
        layout.addWidget(toolbar)

        # 进度条
        progress_frame = QFrame()
        progress_frame.setMaximumHeight(4)
        p_layout = QVBoxLayout(progress_frame)
        self.progress = QProgressBar()
        self.progress.setMaximumHeight(4)
        self.progress.setTextVisible(False)
        self.progress.setStyleSheet("""
            QProgressBar::chunk { background-color: #2e5cf6; border-radius: 2px; }
        """)
        p_layout.addWidget(self.progress)
        layout.addWidget(progress_frame)

        # 主内容区
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setStyleSheet(f"background-color: {v['surface_2']}; border: none;")
        self.body_container = QWidget()
        self.body_layout = QVBoxLayout(self.body_container)
        self.body_layout.setAlignment(Qt.AlignTop)
        self.body_layout.setContentsMargins(24, 24, 24, 24)
        self.scroll.setWidget(self.body_container)
        layout.addWidget(self.scroll)

        # 底部按钮
        bot = QFrame()
        bot.setStyleSheet(f"background-color: {v['bg']}; padding: 16px 24px; border-top: 1px solid {v['border']}")
        bot_layout = QHBoxLayout(bot)

        self.back_btn = QPushButton("← 上一步")
        back_icon = self._make_icon("arrow-left", color=v['fg_2'], size=18)
        if not back_icon.isNull():
            self.back_btn.setIcon(back_icon)
            self.back_btn.setIconSize(QSize(18, 18))
        self.back_btn.clicked.connect(self._back)

        self.next_btn = QPushButton("下一步 →")
        next_icon = self._make_icon("arrow-right", color="#2e5cf6", size=18)
        if not next_icon.isNull():
            self.next_btn.setIcon(next_icon)
            self.next_btn.setIconSize(QSize(18, 18))
        self.next_btn.setObjectName("accentBtn")
        self.next_btn.clicked.connect(self._next)

        self.status_lbl = QLabel("")
        self.status_lbl.setStyleSheet(f"color: {v['fg_2']};")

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
        grp = QGroupBox("软件源 / 安装介质")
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
        fs_grp = QGroupBox("根文件系统")
        fs_lay = QVBoxLayout(fs_grp)
        self.fs_v = QComboBox()
        for fs in ["ext4", "btrfs"]:
            self.fs_v.addItem(fs)
        self.fs_v.setCurrentText(self.w.root_fs)
        fs_lay.addWidget(self.fs_v)
        self.body_layout.addWidget(fs_grp)

        sw_grp = QGroupBox("交换空间（Swap）")
        sw_lay = QHBoxLayout(sw_grp)
        self.swap_v = QComboBox()
        self.swap_v.addItems(["auto", "0", "2G", "4G", "8G", "16G"])
        self.swap_v.setCurrentText(self.w.swap_size)
        sw_lay.addWidget(QLabel("大小:"))
        sw_lay.addWidget(self.swap_v)
        self.body_layout.addWidget(sw_grp)

        hm_grp = QGroupBox("Home 分区比例")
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
        cmd_lbl = QLabel("<b>分区命令预览（DRY-RUN）</b>")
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
            lbl.setStyleSheet("color: #e5544b;")
            lay.addWidget(lbl)
        self.body_layout.addWidget(grp)

    # ------------------------------------------------------------------
    # 导航与状态同步（对应 Tkinter 版 _refresh / _render / _next / _back）
    # ------------------------------------------------------------------
    def _refresh(self) -> None:
        """从 Wizard 同步硬件/外设数据到当前会话。"""
        self.w._refresh()
        self.status_lbl.setText("")

    def _render(self) -> None:
        """清空内容区并重绘当前阶段页面 + 更新按钮状态。"""
        # 清空 body_layout 中的 widget（保留 layout 本身）
        while self.body_layout.count():
            item = self.body_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        st = self.w.stage
        idx = self.w.stage_index()
        # 进度条：WELCOME=0 → DONE=9，映射为 0..100
        self.progress.setValue(int(idx / (len(wizard.STAGES) - 1) * 100))
        # 标题栏图标+名称
        self._update_stage_title()
        # 动态生成当前页
        page_method = getattr(self, f"_page_{st.lower()}", None)
        if page_method:
            page_method()
        else:
            QLabel(f"⚠ 未实现页面: {st}")
        # 底部按钮状态
        self.back_btn.setEnabled(idx > 0)
        if st == "INSTALL":
            self.next_btn.setText("开始安装")
            self.next_btn.setObjectName("accentBtn")
        elif st == "DONE":
            self.next_btn.setText("完成")
            self.next_btn.setEnabled(False)
        else:
            self.next_btn.setText("下一步 →")
            self.next_btn.setObjectName("accentBtn")
        self.status_lbl.setText("")

    def _collect_form(self) -> None:
        """将 UI 控件的值写回 wizard 实例。"""
        w = self.w
        # LANGUAGE 页
        if hasattr(self, 'lang_v'):
            w.lang = self.lang_v.currentText()
        # KEYMAP 页
        if hasattr(self, 'km_v'):
            w.keymap = self.km_v.currentText()
        # DISK 页
        if hasattr(self, '_disk_vars'):
            selected = next((name for name, cb in self._disk_vars.items()
                             if getattr(cb, 'isChecked', lambda: False)()), "")
            w.target_disk = selected
            w.disks = self.w.disks  # 刷新列表
        # MIRROR 页
        if hasattr(self, 'mir_v'):
            w.source_rootfs = self.mir_v.text()
        # USER 页
        if hasattr(self, 'user_v'):
            w.first_user = self.user_v.text() or "yuchen"
        if hasattr(self, 'efi_v'):
            w.use_efi = self.efi_v.isChecked()
        # ADVANCED 页
        if hasattr(self, 'fs_v'):
            w.root_fs = self.fs_v.currentText()
        if hasattr(self, 'swap_v'):
            w.swap_size = self.swap_v.currentText()
        if hasattr(self, 'home_v'):
            w.home_pct = self.home_v.value()
        # 布局
        if hasattr(self, 'layout_v'):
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
            self.status_lbl.setText("；".join(self.w.errors))
            self.status_lbl.setStyleSheet("color: #e5544b;")

    def _back(self) -> None:
        self._collect_form()
        self.w.back()
        self._render()

    def _start_install(self) -> None:
        """执行安装（dry-run 或真写取决于 allow_write）。"""
        if not self.w.target_disk:
            QMessageBox.warning(self, "提示", "请先在磁盘页选择目标盘")
            return
        if self.allow_write:
            ok, _msg = QMessageBox.question(
                self, "确认写盘",
                f"将以【真实写盘】模式执行！\n目标盘 {self.w.target_disk} 上的数据将被清除。\n确认继续？",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
            )
            if ok != QMessageBox.Yes:
                return
        self.next_btn.setEnabled(False)
        self.back_btn.setEnabled(False)
        self.status_lbl.setText("安装中，请稍候...")
        # 异步执行（防止阻塞事件循环）
        from PySide6.QtCore import QThread, Signal
        class InstallThread(QThread):
            finished = Signal(bool, str)
            def __init__(self, wizard_inst):
                super().__init__()
                self._w = wizard_inst
            def run(self):
                ok = self._w.install()
                self.finished.emit(ok, self._w.stage)
        th = InstallThread(self.w)
        th.finished.connect(self._on_install_finished)
        th.start()

    def _on_install_finished(self, ok: bool, final_stage: str) -> None:
        self.next_btn.setEnabled(True)
        if ok:
            self.status_lbl.setText("✅ 安装计划已生成（dry-run 模式）")
            self.status_lbl.setStyleSheet("color: #2eb872;")
            self.w.stage = "DONE"
            self._render()
        else:
            self.status_lbl.setText("❌ 安装失败：" + "；".join(self.w.errors))
            self.status_lbl.setStyleSheet("color: #e5544b;")

    # ------------------------------------------------------------------
    # CLI 入口
    # ------------------------------------------------------------------
def main(argv=None):
    app = QApplication.instance() or QApplication(argv or sys.argv)
    # 设置 Wayland/X11 兼容
    os.environ.setdefault("QT_QPA_PLATFORM", "wayland;xcb")
    win = YuchenInstallerQt(allow_write=False)
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
