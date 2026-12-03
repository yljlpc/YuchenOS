#!/usr/bin/env python3
"""
gui/components_qt.py — LingmoDE 风格组件（PySide6）
================================================

借鉴 LingmoUI 设计模式实现以下核心组件：
- LingmoWindow: 无边框窗口 + 自定义标题栏
- LingmoAppBar: 顶部工具栏（毛玻璃效果）
- LingmoDock: macOS 风格底部 Dock
- LingmoPanel: 右侧滑入控制面板

所有组件使用 Qt Theme 系统自动适配明暗主题。
"""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import (
    Property,
    QRect,
    QRectF,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QMouseEvent,
    QPainter,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


class LingmoWindow(QWidget):
    """LingmoDE 风格无边框窗口。

    对应 LingmoUI::LingmoWindow，支持：
    - 自定义圆角边框
    - 窗口拖拽（通过标题栏或整窗）
    - Wayland/X11 双模兼容
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._radius = 12
        self._shadow_enabled = True
        self._setup_ui()
        self._apply_theme()

    def _setup_ui(self):
        # 基础窗口设置
        self.setWindowFlags(
            Qt.FramelessWindowHint |
            Qt.WindowSystemMenuHint |
            Qt.WindowMinMaxButtonsHint
        )
        self.setAttribute(Qt.WA_TranslucentBackground)

        # 主布局
        self._main_layout = QVBoxLayout(self)
        self._main_layout.setContentsMargins(0, 0, 0, 0)
        self._main_layout.setSpacing(0)

        # 阴影效果（模拟 LingmoAcrylic）
        if self._shadow_enabled:
            self._shadow_effect = QGraphicsDropShadowEffect(self)
            self._shadow_effect.setBlurRadius(24)
            self._shadow_effect.setOffset(0, 4)
            self._shadow_effect.setColor(QColor(0, 0, 0, 60))
            self.setGraphicsEffect(self._shadow_effect)

    def set_corner_radius(self, radius: int):
        self._radius = radius
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        # 绘制圆角背景
        rect = QRectF(self.rect())
        painter.fillRoundedRect(rect, self._radius, self._radius)

    def mousePressEvent(self, event: QMouseEvent):
        if event.button() == Qt.LeftButton:
            self._drag_pos = event.globalPos() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event: QMouseEvent):
        if event.buttons() & Qt.LeftButton:
            self.move(event.globalPos() - self._drag_pos)
            event.accept()

    def _apply_theme(self):
        """应用当前 QtTheme 配色。"""
        from gui.theme_qt import get_theme
        theme = get_theme()
        self.setStyleSheet(f"""
            LingmoWindow {{
                background-color: {theme.values["bg"]};
                border-radius: {self._radius}px;
            }}
        """)


class LingmoAppBar(QWidget):
    """LingmoDE 风格顶部应用栏。

    对应 LingmoUI::LingmoAppBar，特性：
    - 半透明毛玻璃背景
    - 自定义标题与左侧控制按钮
    - Wayland 窗口管理器集成点
    """

    title_changed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._title = "YuchenOS 安装向导"
        self._setup_ui()
        self._update_title(self._title)

    def _setup_ui(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 8, 16, 8)
        layout.setSpacing(12)

        # 左侧按钮组（模拟 macOS Traffic Lights）
        self._btn_close = QPushButton("✕")
        self._btn_close.setFixedSize(28, 28)
        self._btn_close.setObjectName("closeBtn")
        self._btn_close.clicked.connect(self.close)

        self._btn_maximize = QPushButton("□")
        self._btn_maximize.setFixedSize(28, 28)
        self._btn_maximize.setObjectName("maximizeBtn")

        self._btn_minimize = QPushButton("—")
        self._btn_minimize.setFixedSize(28, 28)
        self._btn_minimize.setObjectName("minimizeBtn")

        # 标题标签
        self._title_label = QLabel(self._title)
        self._title_label.setObjectName("appBarTitle")

        layout.addWidget(self._btn_minimize)
        layout.addWidget(self._btn_maximize)
        layout.addWidget(self._btn_close)
        layout.addStretch()
        layout.addWidget(self._title_label)

    def _update_title(self, title: str):
        self._title = title
        self._title_label.setText(title)
        self.title_changed.emit(title)

    def setTitle(self, title: str):
        self._update_title(title)

    title = Property(str, fget=lambda self: self._title, fset=_update_title)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        # 毛玻璃效果背景
        gradient = QLinearGradient(0, 0, 0, self.height())
        gradient.setColorAt(0, QColor(20, 28, 42, 102))  # rgba(20, 28, 42, 0.4)
        gradient.setColorAt(1, QColor(20, 28, 42, 68))   # rgba(20, 28, 42, 0.27)

        painter.fillRect(self.rect(), gradient)


class LingmoDock(QWidget):
    """macOS 风格底部 Dock 任务栏。

    对应 LingmoDE Shell 的 Dock 组件。
    """

    icon_clicked = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._icons: list[dict] = []
        self._hovered_index = -1
        self._scale_timer = QTimer(self)
        self._scale_timer.setSingleShot(True)
        self._scale_timer.timeout.connect(self._animate_scale)
        self._setup_ui()

    def _setup_ui(self):
        self.setFixedHeight(60)
        self.setObjectName("lingmoDock")

    def add_icon(
        self,
        icon_text: str,
        tooltip: str = "",
        callback: Callable | None = None,
    ):
        """添加一个 Dock 图标按钮。"""
        idx = len(self._icons)
        btn = LingmoDockIcon(
            text=icon_text,
            tooltip=tooltip,
            callback=callback or (lambda i=idx: self.icon_clicked.emit(i))
        )
        self._icons.append(btn)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        # 悬浮 Dock 容器
        x = (self.width() - 320) // 2  # 居中
        y = self.height() - 12
        width, height = 320, 48

        # 半透明背景
        painter.fillRoundedRect(QRect(x, y, width, height), 24, 24)

        # 绘制图标
        icon_size = 40
        spacing = 12
        total_width = len(self._icons) * (icon_size + spacing) - spacing
        start_x = x + (width - total_width) // 2

        for i, btn in enumerate(self._icons):
            btn.setGeometry(
                start_x + i * (icon_size + spacing),
                y + (height - icon_size) // 2,
                icon_size,
                icon_size
            )


class LingmoDockIcon(QPushButton):
    """Dock 单个图标按钮，带悬停放大动画。"""

    def __init__(self, text: str, tooltip: str = "", callback=None):
        super().__init__(text)
        self._base_size = 40
        self._hover_scale = 1.2
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

        if callback:
            self.clicked.connect(callback)

    def enterEvent(self, event):
        self._hovered = True
        self.setStyleSheet(f"""
            QPushButton {{
                background: transparent;
                font-size: 24px;
                transform: scale({self._hover_scale});
            }}
        """)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self.setStyleSheet("")
        super().leaveEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        # 简单的圆形背景（激活指示器）

        # 绘制图标文本
        painter.drawText(
            self.rect(),
            Qt.AlignCenter,
            self.text()
        )


class LingmoPanel(QWidget):
    """LingmoDE 控制中心抽屉（右侧滑入）。"""

    closed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._width = 320
        self._hidden = True
        self._setup_ui()

    def _setup_ui(self):
        # 初始位置（隐藏在屏幕右侧外）
        screen = QApplication.primaryScreen().geometry()
        self.setGeometry(screen.width(), 0, self._width, screen.height())

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        # 标题栏
        title_bar = QHBoxLayout()
        title_bar.setContentsMargins(16, 12, 16, 12)
        title_label = QLabel("⚙ 控制中心")
        title_label.setFont(QFont("Microsoft YaHei", 13, QFont.Bold))
        title_label.setObjectName("panelTitle")

        close_btn = QPushButton("✕")
        close_btn.setFixedSize(28, 28)
        close_btn.clicked.connect(self.hide_panel)
        close_btn.setObjectName("panelCloseBtn")

        title_bar.addWidget(title_label)
        title_bar.addStretch()
        title_bar.addWidget(close_btn)
        layout.addLayout(title_bar)

        # 模块列表
        self._modules_frame = QFrame()
        self._module_layout = QVBoxLayout(self._modules_frame)
        self._module_layout.setSpacing(8)
        self._module_layout.setContentsMargins(16, 16, 16, 16)

        layout.addWidget(self._modules_frame)

        # 添加默认模块
        self.add_module("网络", "📶", default=True)
        self.add_module("蓝牙", "🔵", default=False)
        self.add_module("深色模式", "🌙", default=False)
        self.add_module("音量", "🔊", default=True)

    def add_module(self, name: str, icon: str, default: bool = False):
        """添加一个设置模块行。"""
        row = QFrame()
        row.setFixedHeight(44)
        row.setObjectName("moduleRow")

        layout = QHBoxLayout(row)
        layout.setContentsMargins(12, 0, 12, 0)

        label = QLabel(f"{icon}  {name}")
        label.setObjectName("moduleName")

        toggle = QCheckBox()
        toggle.setChecked(default)
        toggle.setObjectName("moduleToggle")

        layout.addWidget(label)
        layout.addStretch()
        layout.addWidget(toggle)

        self._module_layout.addWidget(row)

    def show_panel(self):
        """显示面板（滑入动画）。"""
        self._hidden = False
        target_x = QApplication.primaryScreen().geometry().width() - self._width
        self.move(target_x, 0)

        # 简单淡入效果
        self.show()
        self.raise_()

    def hide_panel(self):
        """隐藏面板。"""
        self._hidden = True
        self.close()
        self.closed.emit()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        # 半透明遮罩背景
        mask_rect = self.rect()
        painter.fillRect(mask_rect, QColor(0, 0, 0, 80))

        # 面板本体
        panel_x = self.x() + self._width - 320
        panel_rect = QRect(panel_x, 0, 320, self.height())

        bg_color = QColor(self.palette().window().color())
        bg_color.setAlpha(245)
        painter.fillRoundedRect(panel_rect, 16, 16)


# ================================================================
# 样式表常量
# ================================================================

STYLE_SHEET = """
/* LingmoDE 全局样式 */
QWidget#mainWindow {
    background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #f7f8fb, stop:1 #eef1f6);
}

QMainWindow {
    background-color: transparent;
}

QPushButton#closeBtn,
QPushButton#maximizeBtn,
QPushButton#minimizeBtn {
    border: none;
    border-radius: 14px;
    background-color: rgba(255, 255, 255, 0.1);
    color: white;
    font-size: 14px;
}

QPushButton#closeBtn:hover {
    background-color: rgba(229, 84, 75, 0.8);
}

QPushButton#maximizeBtn:hover {
    background-color: rgba(46, 184, 114, 0.8);
}

QPushButton#minimizeBtn:hover {
    background-color: rgba(233, 162, 59, 0.8);
}

#appBarTitle {
    color: white;
    font-size: 15px;
    font-weight: bold;
    padding: 0 12px;
}

#panelTitle {
    color: #1c2430;
    font-size: 14px;
    font-weight: bold;
}

#panelCloseBtn {
    border: none;
    border-radius: 14px;
    background-color: rgba(0, 0, 0, 0.05);
    color: #566173;
}

#panelCloseBtn:hover {
    background-color: rgba(0, 0, 0, 0.1);
}

#moduleRow {
    background-color: transparent;
    border-bottom: 1px solid rgba(0, 0, 0, 0.05);
}

#moduleName {
    color: #1c2430;
    font-size: 13px;
}

#moduleToggle {
    spacing: 8px;
}
"""


# ================================================================
# 安装向导核心组件（消费主题令牌，零硬编码颜色）
# ================================================================

class LingmoStepper(QWidget):
    """阶段指示器：横向点阵 + 阶段名，对应 10 阶段状态机。

    状态渲染：
    - 已完成：强调色实心点
    - 当前：强调色描边大点 + 加粗标签
    - 未到达：弱化色小点
    """

    def __init__(self, stages: list[str], parent: QWidget | None = None):
        super().__init__(parent)
        self._stages = list(stages)
        self._current = 0
        self.setFixedHeight(44)

    def set_current(self, index: int) -> None:
        """设置当前阶段下标（0-based），越界自动钳制。"""
        self._current = max(0, min(index, len(self._stages) - 1))
        self.update()

    def paintEvent(self, event):
        from gui.theme_qt import get_theme
        v = get_theme().values
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        w = self.width()
        n = max(1, len(self._stages))
        slot = w / n

        for i, name in enumerate(self._stages):
            cx = slot * (i + 0.5)
            cy = 16
            if i < self._current:
                # 已完成：实心强调点
                painter.setBrush(QColor(v["accent"]))
                painter.setPen(Qt.NoPen)
                painter.drawEllipse(QRectF(cx - 5, cy - 5, 10, 10))
            elif i == self._current:
                # 当前：描边大点
                painter.setBrush(QColor(v["accent_soft"]))
                painter.setPen(QColor(v["accent"]))
            else:
                # 未到达：弱化小点
                painter.setBrush(QColor(v["surface_3"]))
                painter.setPen(Qt.NoPen)
                painter.drawEllipse(QRectF(cx - 3, cy - 3, 6, 6))
                continue
            if i == self._current:
                painter.drawEllipse(QRectF(cx - 7, cy - 7, 14, 14))
            # 阶段名
            font = QFont("Microsoft YaHei", 9)
            font.setBold(i == self._current)
            painter.setFont(font)
            painter.setPen(QColor(v["fg"] if i <= self._current else v["fg_3"]))
            painter.drawText(
                QRectF(slot * i, cy + 12, slot, 18),
                Qt.AlignHCenter | Qt.AlignVCenter,
                name,
            )


class LingmoCard(QFrame):
    """带标题的卡片容器（磁盘列表 / 镜像列表 / 汇总信息）。

    用法::

        card = LingmoCard("可用磁盘")
        card.add_widget(QCheckBox("sda ..."))
    """

    def __init__(self, title: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setProperty("card", True)  # 命中 stylesheet 的 QFrame[card="true"]
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 16)
        lay.setSpacing(8)

        head = QHBoxLayout()
        head.setSpacing(8)
        t = QLabel(title)
        f = QFont("Microsoft YaHei", 12)
        f.setBold(True)
        t.setFont(f)
        head.addWidget(t)
        head.addStretch()
        self._body = QVBoxLayout()
        self._body.setSpacing(8)
        lay.addLayout(head)
        lay.addLayout(self._body)

    def add_widget(self, widget: QWidget) -> None:
        """向卡片正文追加控件。"""
        self._body.addWidget(widget)

    def add_layout(self, layout) -> None:
        """向卡片正文追加子布局。"""
        self._body.addLayout(layout)


class LingmoTile(QPushButton):
    """可选磁贴（语言 / 键盘 / 磁盘选择）。

    可选中态：强调色描边 + soft 背景；未选中：中性表面。
    点击发射 clicked（QPushButton 原生），选中态通过 checked 属性读取。
    """

    def __init__(self, text: str, icon: str | None = None,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setText(text)
        self.setIconSize(self.iconSize())
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumHeight(56)
        self._apply_state()

    def _apply_state(self) -> None:
        from gui.theme_qt import get_theme
        v = get_theme().values
        if self.isChecked():
            self.setStyleSheet(
                f"QPushButton {{ background: {v['accent_soft']};"
                f" border: 2px solid {v['accent']};"
                f" border-radius: {v['radius_md']}px;"
                f" color: {v['fg']}; font-weight: bold; padding: 8px 12px; }}"
                f"QPushButton:hover {{ background: {v['accent_soft']}; }}"
            )
        else:
            self.setStyleSheet(
                f"QPushButton {{ background: {v['surface_1']};"
                f" border: 2px solid {v['border']};"
                f" border-radius: {v['radius_md']}px;"
                f" color: {v['fg']}; padding: 8px 12px; }}"
                f"QPushButton:hover {{ border-color: {v['accent']}; }}"
            )

    def toggle(self) -> None:
        """切换选中态（exclusive 组由外部互斥管理）。"""
        self.setChecked(not self.isChecked())
        self._apply_state()


class LingmoToast(QLabel):
    """瞬时通知条（成功 / 警告 / 危险 / 信息）。

    用法::

        LingmoToast.show(on_parent, "已生成分区命令预览", "success")
    """

    _TIMEOUT_MS = 3200

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setAlignment(Qt.AlignCenter)
        self.setVisible(False)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

    @staticmethod
    def _colors(kind: str) -> tuple[str, str]:
        from gui.theme_qt import get_theme
        v = get_theme().values
        return {
            "success": (v["success_soft"], v["success"]),
            "warning": (v["warning_soft"], v["warning"]),
            "danger": (v["danger_soft"], v["danger"]),
            "info": (v["info_soft"], v["info"]),
        }.get(kind, (v["surface_2"], v["fg_2"]))

    @staticmethod
    def show(parent: QWidget, message: str, kind: str = "info") -> LingmoToast:
        """在父容器顶部弹出一条通知，timeout 后自动消失。"""
        from gui.theme_qt import get_theme
        toast = LingmoToast(parent)
        bg, fg = toast._colors(kind)
        toast.setText(message)
        toast.setStyleSheet(
            f"background: {bg}; color: {fg};"
            f" border-radius: {get_theme().values['radius_md']}px;"
            f" padding: 10px 16px; font-weight: bold;"
        )
        lay = parent.layout()
        if lay is not None:
            lay.insertWidget(0, toast)
        toast.adjustSize()
        toast.setVisible(True)
        toast._timer.start(LingmoToast._TIMEOUT_MS)
        return toast


class LingmoDialog(QDialog):
    """主题化模态确认对话框（危险操作二次确认用）。

    用法::

        dlg = LingmoDialog(self, "确认抹盘？",
                          "这将清除 /dev/sdb 上的全部数据。", danger=True)
        dlg.exec()
        if dlg.result == LingmoDialog.CONFIRMED: ...
    """

    CONFIRMED = 1
    CANCELLED = 0

    def __init__(self, parent: QWidget | None = None, title: str = "",
                 message: str = "", danger: bool = False):
        super().__init__(parent)
        from gui.theme_qt import get_theme
        v = get_theme().values
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(380)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 20, 20, 16)
        lay.setSpacing(12)

        t = QLabel(title)
        f = QFont("Microsoft YaHei", 14)
        f.setBold(True)
        t.setFont(f)
        lay.addWidget(t)

        m = QLabel(message)
        m.setWordWrap(True)
        m.setStyleSheet(f"color: {v['fg_2']};")
        lay.addWidget(m)

        row = QHBoxLayout()
        row.addStretch()
        cancel = QPushButton("取消")
        cancel.clicked.connect(lambda: self.done(LingmoDialog.CANCELLED))
        confirm = QPushButton("确认")
        if danger:
            confirm.setProperty("danger", True)
            confirm.setText("确认抹除")
        confirm.clicked.connect(lambda: self.done(LingmoDialog.CONFIRMED))
        row.addWidget(cancel)
        row.addWidget(confirm)
        lay.addLayout(row)


class LingmoProgress(QWidget):
    """带标签的主题化进度条（安装进度 / 任务进度）。"""

    def __init__(self, parent: QWidget | None = None,
                 label: str = ""):
        super().__init__(parent)
        from gui.theme_qt import get_theme
        v = get_theme().values
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self._lbl = QLabel(label)
        self._lbl.setStyleSheet(f"color: {v['fg_2']}; font-size: 11px;")
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(8)
        self.bar.setStyleSheet(
            f"QProgressBar {{ background: {v['surface_3']};"
            f" border-radius: 4px; }}"
            f"QProgressBar::chunk {{ background: {v['accent']};"
            f" border-radius: 4px; }}"
        )
        lay.addWidget(self._lbl)
        lay.addWidget(self.bar)

    def set_label(self, text: str) -> None:
        self._lbl.setText(text)

    def set_value(self, pct: int) -> None:
        self.bar.setValue(max(0, min(100, int(pct))))


class LingmoButtonRow(QWidget):
    """底部操作行：上一步 + 状态 + 主按钮。

    主按钮文字随阶段变化（下一步 / 开始安装 / 完成）。
    """

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        from gui.theme_qt import get_theme
        v = get_theme().values
        self.setStyleSheet(
            f"background: {v['bg']};"
            f" border-top: 1px solid {v['border']};"
        )
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(12)

        self.back_btn = QPushButton("← 上一步")
        self.back_btn.setEnabled(False)
        self.status_lbl = QLabel("")
        self.status_lbl.setStyleSheet(f"color: {v['fg_2']};")
        self.next_btn = QPushButton("下一步 →")
        lay.addWidget(self.back_btn)
        lay.addStretch()
        lay.addWidget(self.status_lbl)
        lay.addWidget(self.next_btn)

    def set_status(self, text: str, kind: str = "info") -> None:
        """设置状态文字（info/success/warning/danger 上色）。"""
        from gui.theme_qt import get_theme
        v = get_theme().values
        color = {"success": v["success"], "warning": v["warning"],
                 "danger": v["danger"]}.get(kind, v["fg_2"])
        self.status_lbl.setStyleSheet(f"color: {color};")
        self.status_lbl.setText(text)

    def set_nav_state(self, can_back: bool, next_text: str,
                      next_enabled: bool = True) -> None:
        self.back_btn.setEnabled(can_back)
        self.next_btn.setText(next_text)
        self.next_btn.setEnabled(next_enabled)
