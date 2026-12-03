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
    QPalette,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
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
        color = QColor(self.palette().window().color())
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
                background-color: {theme._palette.color(QPalette.Window).name()};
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
        bg_color = QColor(255, 255, 255, 112)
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
        size = min(self.width(), self.height())
        center = size // 2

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
