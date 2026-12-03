#!/usr/bin/env python3
"""
gui/theme_qt.py — Aurora DE 融合主题引擎（PySide6/Qt6 版）
=========================================================

从 Aurora DE tokens.css 提取并落地为 Qt 主题系统：

- 语义化设计令牌（colors / typography / space / radius / elevation）
- QPalette + 全局 StyleSheet 双重绑定
- 明暗双主题（light/dark）× 12 强调色预设
- 交互控件全状态样式（hover / pressed / focus / disabled / checked）
- 圆角比例统一控制（radius_scale，对应 --radius-scale）

公共 API（供 main_qt.py / components_qt.py / 未来的 LingmoDE 组件复用）::

    theme = get_theme(mode="dark", accent="cosmic-purple")
    theme.values                 # dict[str, str] hex 色（Tkinter 风格兼容）
    theme.color("accent")        # QColor（绘制/图标用）
    theme.palette()              # QPalette（替代旧私有 _palette）
    theme.stylesheet()           # 完整控件样式表
    theme.apply_to_app(app)      # 一键应用到 QApplication
    theme.font("title")          # CJK 安全字体链
"""

from __future__ import annotations


from dataclasses import dataclass

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

# ================================================================
# 设计令牌定义（对照 tokens.css）
# ================================================================

ACCENT_TABLE: dict[str, dict] = {
    # Breeze/DDE 系
    "blue": {"h": 210, "s": 92, "l": 52},
    "violet": {"h": 262, "s": 78, "l": 62},
    "teal": {"h": 174, "s": 72, "l": 42},
    "orange": {"h": 24, "s": 92, "l": 56},
    "rose": {"h": 344, "s": 78, "l": 58},
    "green": {"h": 148, "s": 60, "l": 42},
    # COSMIC Epoch
    "cosmic-blue": {"h": 217, "s": 100, "l": 62},
    "cosmic-red": {"h": 337, "s": 94, "l": 60},
    "cosmic-purple": {"h": 278, "s": 100, "l": 74},
    "cosmic-cyan": {"h": 187, "s": 53, "l": 53},
    "cosmic-yellow": {"h": 49, "s": 99, "l": 62},
    "cosmic-orange": {"h": 41, "s": 100, "l": 50},
}

THEME_MODES = ["light", "dark"]
ACCENT_NAMES = list(ACCENT_TABLE.keys())

# 字体回退链：live ISO（中文发行版）→ Windows → 通用
_FONT_CHAINS = {
    "title": (("Noto Sans CJK SC", 18, QFont.Bold),
              ("Microsoft YaHei", 18, QFont.Bold),
              ("WenQuanYi Micro Hei", 18, QFont.Bold)),
    "body": (("Noto Sans CJK SC", 13, QFont.Normal),
             ("Microsoft YaHei", 13, QFont.Normal),
             ("WenQuanYi Micro Hei", 13, QFont.Normal)),
    "small": (("Noto Sans CJK SC", 11, QFont.Normal),
              ("Microsoft YaHei", 11, QFont.Normal)),
    "mono": (("Noto Sans Mono CJK SC", 12, QFont.Normal),
             ("Cascadia Code", 12, QFont.Normal),
             ("DejaVu Sans Mono", 12, QFont.Normal),
             ("monospace", 12, QFont.Normal)),
    "accent-label": (("Noto Sans CJK SC", 13, QFont.Bold),
                     ("Microsoft YaHei", 13, QFont.Bold)),
}


# HSL → RGB helper（纯 Python，零依赖）
def _hsl_to_rgb(h: int, s: float, light: float) -> tuple[int, int, int]:
    s_norm = s / 100.0
    l_norm = light / 100.0
    c = (1 - abs(2 * l_norm - 1)) * s_norm
    x = c * (1 - abs((h / 60) % 2 - 1))
    m = l_norm - c / 2
    if h < 60:
        r, g, b = c, x, 0
    elif h < 120:
        r, g, b = x, c, 0
    elif h < 180:
        r, g, b = 0, c, x
    elif h < 240:
        r, g, b = 0, x, c
    elif h < 300:
        r, g, b = x, 0, c
    else:
        r, g, b = c, 0, x
    return (round((r + m) * 255), round((g + m) * 255), round((b + m) * 255))


def _hsl_to_qcolor(h: int, s: int, light: int) -> QColor:
    r, g, b = _hsl_to_rgb(h, s, light)
    return QColor(r, g, b)


def _soften(hex_color: str, alpha: float = 0.14) -> str:
    """把纯色稀释成低强调背景色（rgba 字符串，用于语义色 soft 变体）。

    注意：QColor.name() 默认 HexRgb 会丢 alpha，必须拼 rgba()。
    """
    c = QColor(hex_color)
    if not c.isValid():
        return hex_color
    return f"rgba({c.red()}, {c.green()}, {c.blue()}, {alpha:.2f})"


@dataclass
class ThemeTokens:
    """语义化设计令牌集合（一次构建，主题切换时重建）。"""

    # 背景 / 表面
    bg: str = "#f7f8fb"
    surface_1: str = "#ffffff"          # 卡片 / 输入框
    surface_2: str = "#fafbfd"          # 次级表面
    surface_3: str = "#f4f5f7"           # 三级表面 / 表头
    overlay: str = "rgba(20, 28, 42, 0.45)"   # 遮罩
    topbar_bg: str = "rgba(20, 28, 42, 0.40)"  # 顶栏
    # 文本
    fg: str = "#1c2430"
    fg_2: str = "#566173"
    fg_3: str = "#8a95a6"
    fg_on_accent: str = "#ffffff"        # 强调色上的文字
    fg_on_dark: str = "#ffffff"
    # 边框
    border: str = "rgba(24, 36, 56, 0.12)"
    border_strong: str = "rgba(24, 36, 56, 0.22)"
    # 强调色（由 accent 派生）
    accent: str = "#3d7fd9"
    accent_hover: str = "#4a8fe0"
    accent_press: str = "#2f6cb8"
    accent_disabled: str = "rgba(61, 127, 217, 0.35)"
    accent_soft: str = "rgba(61, 127, 217, 0.12)"
    # 语义色 + soft 变体
    success: str = "#2eb872"
    success_soft: str = "rgba(46, 184, 114, 0.14)"
    warning: str = "#e9a23b"
    warning_soft: str = "rgba(233, 162, 59, 0.14)"
    danger: str = "#e5544b"
    danger_soft: str = "rgba(229, 84, 75, 0.14)"
    info: str = "#3a8ee6"
    info_soft: str = "rgba(58, 142, 230, 0.14)"
    # 圆角 / 间距（px，由 radius_scale 缩放）
    radius_sm: int = 4
    radius_md: int = 8
    radius_lg: int = 12
    radius_pill: int = 999
    space_xs: int = 4
    space_sm: int = 8
    space_md: int = 12
    space_lg: int = 16
    space_xl: int = 24


def _get_base_colors(mode: str) -> dict:
    """根据明暗模式返回基础配色表（hex / rgba 字符串）。"""
    if mode == "dark":
        return {
            "bg": "#202634",
            "surface_1": "#2a3140",
            "surface_2": "#262d3a",
            "surface_3": "#1e2532",
            "fg": "#eef1f6",
            "fg_2": "#a7b1c1",
            "fg_3": "#727e90",
            "fg_on_dark": "#ffffff",
            "border": "rgba(255, 255, 255, 0.12)",
            "border_strong": "rgba(255, 255, 255, 0.22)",
            "topbar_bg": "rgba(14, 18, 26, 0.56)",
            "success": "#3dd68a",
            "warning": "#f5b960",
            "danger": "#f06a62",
            "info": "#5aa3f0",
        }
    return {
        "bg": "#f7f8fb",
        "surface_1": "#ffffff",
        "surface_2": "#fafbfd",
        "surface_3": "#f4f5f7",
        "fg": "#1c2430",
        "fg_2": "#566173",
        "fg_3": "#8a95a6",
        "fg_on_dark": "#ffffff",
        "border": "rgba(24, 36, 56, 0.12)",
        "border_strong": "rgba(24, 36, 56, 0.22)",
        "topbar_bg": "rgba(20, 28, 42, 0.40)",
        "success": "#2eb872",
        "warning": "#e9a23b",
        "danger": "#e5544b",
        "info": "#3a8ee6",
    }


class QtTheme:
    """Aurora DE 融合主题管理器（PySide6）。

    对应 LingmoUI.LingmoTheme 的 Python 绑定实现。
    令牌化设计：颜色全部走语义角色，组件不直接硬编码 hex。
    """

    def __init__(self, mode: str = "light", accent: str = "blue",
                 radius_scale: float = 1.0):
        if mode not in THEME_MODES:
            raise ValueError(f"mode must be one of {THEME_MODES}, got {mode!r}")
        if accent not in ACCENT_NAMES:
            raise ValueError(f"accent must be one of {ACCENT_NAMES}, got {accent!r}")
        self.mode = mode
        self.accent = accent
        self.radius_scale = max(0.5, min(2.0, radius_scale))
        self._palette: QPalette | None = None
        self._stylesheet: str = ""
        self._build()

    # ------------------------------------------------------------
    # 令牌构建
    # ------------------------------------------------------------

    def _build(self) -> None:
        base = _get_base_colors(self.mode)
        ac = ACCENT_TABLE[self.accent]
        accent = _hsl_to_qcolor(ac["h"], ac["s"], ac["l"]).name()
        accent_hover = _hsl_to_qcolor(ac["h"], ac["s"], min(ac["l"] + 6, 90)).name()
        accent_press = _hsl_to_qcolor(ac["h"], ac["s"], max(ac["l"] - 7, 10)).name()
        accent_disabled = _soften(accent, 0.35)
        accent_soft = _soften(accent, 0.12)

        t = ThemeTokens()
        t.bg = base["bg"]
        t.surface_1 = base["surface_1"]
        t.surface_2 = base["surface_2"]
        t.surface_3 = base["surface_3"]
        t.topbar_bg = base["topbar_bg"]
        t.fg = base["fg"]
        t.fg_2 = base["fg_2"]
        t.fg_3 = base["fg_3"]
        t.fg_on_dark = base["fg_on_dark"]
        t.border = base["border"]
        t.border_strong = base["border_strong"]
        t.accent = accent
        t.accent_hover = accent_hover
        t.accent_press = accent_press
        t.accent_disabled = accent_disabled
        t.accent_soft = accent_soft
        t.success = base["success"]
        t.warning = base["warning"]
        t.danger = base["danger"]
        t.info = base["info"]
        t.success_soft = _soften(base["success"], 0.14)
        t.warning_soft = _soften(base["warning"], 0.14)
        t.danger_soft = _soften(base["danger"], 0.14)
        t.info_soft = _soften(base["info"], 0.14)
        t.overlay = "rgba(14, 18, 26, 0.45)" if self.mode == "dark" \
            else "rgba(20, 28, 42, 0.45)"
        if self.mode == "dark":
            t.fg_on_accent = "#0d1220"
        else:
            # 强调色亮色模式下文字取白；cosmic-yellow 等亮色强调需深字，
            # 按强调色亮度自适应
            r, g, b = _hsl_to_rgb(ac["h"], ac["s"], ac["l"])
            lum = 0.299 * r + 0.587 * g + 0.114 * b
            t.fg_on_accent = "#1c2430" if lum > 150 else "#ffffff"

        t.radius_sm = round(4 * self.radius_scale)
        t.radius_md = round(8 * self.radius_scale)
        t.radius_lg = round(12 * self.radius_scale)
        t.radius_pill = 999
        t.space_xs = 4
        t.space_sm = 8
        t.space_md = 12
        t.space_lg = 16
        t.space_xl = 24

        self._tokens = t
        self._build_palette()
        self._build_stylesheet()

    def _build_palette(self) -> None:
        """把语义令牌映射进 QPalette（原生控件底色兜底）。"""
        t = self._tokens
        pal = QPalette()
        pal.setColor(QPalette.Window, QColor(t.bg))
        pal.setColor(QPalette.WindowText, QColor(t.fg))
        pal.setColor(QPalette.Base, QColor(t.surface_1))
        pal.setColor(QPalette.AlternateBase, QColor(t.surface_2))
        pal.setColor(QPalette.ToolTipBase, QColor(t.accent))
        pal.setColor(QPalette.ToolTipText, QColor(t.fg_on_dark))
        pal.setColor(QPalette.Text, QColor(t.fg))
        pal.setColor(QPalette.Button, QColor(t.surface_1))
        pal.setColor(QPalette.ButtonText, QColor(t.fg))
        pal.setColor(QPalette.BrightText, QColor(t.danger))
        pal.setColor(QPalette.Highlight, QColor(t.accent))
        pal.setColor(QPalette.HighlightedText, QColor(t.fg_on_accent))
        pal.setColor(QPalette.Link, QColor(t.accent))
        pal.setColor(QPalette.LinkVisited, QColor(t.info))
        self._palette = pal

    def _build_stylesheet(self) -> None:
        """生成覆盖全套常用控件的全局样式表。"""
        t = self._tokens
        r_md, r_lg, r_sm = t.radius_md, t.radius_lg, t.radius_sm
        ss = f"""
        /* ===== 基础 ===== */
        QMainWindow, QDialog {{ background-color: {t.bg}; }}
        QWidget {{ color: {t.fg}; font-size: 13px; }}
        QLabel {{ background: transparent; }}
        QLabel[role="title"] {{ font-size: 18px; font-weight: bold; color: {t.fg}; }}
        QLabel[role="caption"] {{ color: {t.fg_2}; font-size: 11px; }}
        QLabel[role="danger"] {{ color: {t.danger}; }}
        QLabel[role="success"] {{ color: {t.success}; }}
        QLabel[role="warning"] {{ color: {t.warning}; }}
        QLabel:disabled {{ color: {t.fg_3}; }}

        /* ===== 强调按钮 ===== */
        QPushButton {{
            background-color: {t.accent};
            color: {t.fg_on_accent};
            border: none;
            border-radius: {r_md}px;
            padding: {t.space_sm}px {t.space_md}px;
            font-size: 13px;
            font-weight: 500;
        }}
        QPushButton:hover {{ background-color: {t.accent_hover}; }}
        QPushButton:pressed {{ background-color: {t.accent_press}; }}
        QPushButton:disabled {{ background-color: {t.accent_disabled}; color: {t.fg_3}; }}
        QPushButton:flat {{ background: transparent; color: {t.accent}; border: none; }}
        QPushButton:flat:hover {{ background-color: {t.accent_soft}; }}
        QPushButton[danger="true"] {{ background-color: {t.danger}; color: #ffffff; }}
        QPushButton[danger="true"]:hover {{ background-color: {t.danger}; filter: brightness(1.08); }}
        QPushButton[success="true"] {{ background-color: {t.success}; color: #ffffff; }}

        /* ===== 输入控件 ===== */
        QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
            background-color: {t.surface_1};
            color: {t.fg};
            border: 1px solid {t.border};
            border-radius: {r_sm}px;
            padding: {t.space_xs}px {t.space_sm}px;
            selection-background-color: {t.accent};
            selection-color: {t.fg_on_accent};
        }}
        QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus,
        QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{
            border: 1px solid {t.accent};
        }}
        QLineEdit:disabled, QComboBox:disabled {{ background-color: {t.surface_3}; color: {t.fg_3}; }}
        QComboBox::drop-down {{ border: none; width: 22px; }}
        QComboBox QAbstractItemView {{
            background-color: {t.surface_1};
            border: 1px solid {t.border};
            border-radius: {r_sm}px;
            selection-background-color: {t.accent_soft};
            selection-color: {t.fg};
            outline: none;
        }}

        /* ===== 复选 / 单选 ===== */
        QCheckBox, QRadioButton {{ spacing: {t.space_sm}px; }}
        QCheckBox::indicator, QRadioButton::indicator {{
            width: 16px; height: 16px;
            border: 1px solid {t.border_strong};
            border-radius: {r_sm}px;
            background: {t.surface_1};
        }}
        QRadioButton::indicator {{ border-radius: 8px; }}
        QCheckBox::indicator:hover, QRadioButton::indicator:hover {{ border-color: {t.accent}; }}
        QCheckBox::indicator:checked, QRadioButton::indicator:checked {{
            background: {t.accent};
            border-color: {t.accent};
        }}

        /* ===== 滑块 ===== */
        QSlider::groove:horizontal {{ height: 4px; background: {t.surface_3}; border-radius: 2px; }}
        QSlider::handle:horizontal {{
            width: 14px; height: 14px; margin: -6px 0;
            background: {t.accent}; border-radius: 7px;
        }}
        QSlider::handle:horizontal:hover {{ background: {t.accent_hover}; }}

        /* ===== 进度条 ===== */
        QProgressBar {{
            border: none; background: {t.surface_3};
            border-radius: 4px; height: 8px; text-align: center;
            color: {t.fg_2}; font-size: 10px;
        }}
        QProgressBar::chunk {{ background: {t.accent}; border-radius: 4px; }}

        /* ===== 卡片 / 分组 ===== */
        QFrame[card="true"] {{
            background-color: {t.surface_1};
            border: 1px solid {t.border};
            border-radius: {r_lg}px;
        }}
        QGroupBox {{
            border: 1px solid {t.border};
            border-radius: {r_md}px;
            margin-top: {t.space_md}px;
            padding: {t.space_md}px;
            font-weight: bold;
        }}
        QGroupBox::title {{ subcontrol-origin: margin; left: {t.space_md}px; padding: 0 4px; }}

        /* ===== 表格 / 树 ===== */
        QTableWidget, QTreeWidget, QTableView, QTreeView {{
            background-color: {t.surface_1};
            border: 1px solid {t.border};
            border-radius: {r_sm}px;
            gridline-color: {t.border};
            selection-background-color: {t.accent_soft};
            selection-color: {t.fg};
            outline: none;
        }}
        QHeaderView::section {{
            background-color: {t.surface_3};
            color: {t.fg_2};
            padding: 6px 8px;
            border: none;
            border-right: 1px solid {t.border};
            border-bottom: 1px solid {t.border};
            font-weight: bold;
        }}

        /* ===== 滚动条 ===== */
        QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
        QScrollBar::handle:vertical {{
            background: {t.border_strong}; border-radius: 5px; min-height: 30px;
        }}
        QScrollBar::handle:vertical:hover {{ background: {t.fg_3}; }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
        QScrollBar:horizontal {{ background: transparent; height: 10px; }}
        QScrollBar::handle:horizontal {{
            background: {t.border_strong}; border-radius: 5px; min-width: 30px;
        }}
        QScrollBar::handle:horizontal:hover {{ background: {t.fg_3}; }}

        /* ===== 菜单 / 提示 ===== */
        QMenu {{ background-color: {t.surface_1}; border: 1px solid {t.border}; border-radius: {r_md}px; padding: 4px; }}
        QMenu::item {{ padding: 6px 24px 6px 16px; border-radius: {r_sm}px; }}
        QMenu::item:selected {{ background-color: {t.accent_soft}; }}
        QMenu::separator {{ height: 1px; background: {t.border}; margin: 4px 8px; }}
        QToolTip {{ background-color: {t.surface_2}; color: {t.fg}; border: 1px solid {t.border}; border-radius: {r_sm}px; padding: 4px 8px; }}

        /* ===== Tab ===== */
        QTabWidget::pane {{ border: 1px solid {t.border}; border-radius: {r_md}px; top: -1px; }}
        QTabBar::tab {{
            background: transparent; color: {t.fg_2};
            padding: {t.space_xs}px {t.space_md}px;
            border-top-left-radius: {r_sm}px; border-top-right-radius: {r_sm}px;
        }}
        QTabBar::tab:selected {{ color: {t.accent}; border-bottom: 2px solid {t.accent}; }}
        QTabBar::tab:hover:!selected {{ color: {t.fg}; }}
        """
        self._stylesheet = ss.strip()

    # ------------------------------------------------------------
    # 公共访问器
    # ------------------------------------------------------------

    @property
    def values(self) -> dict[str, str]:
        """返回主题值字典（hex 字符串），兼容 Tkinter 风格访问。"""
        t = self._tokens
        return {
            "bg": t.bg,
            "surface_1": t.surface_1,
            "surface_2": t.surface_2,
            "surface_3": t.surface_3,
            "fg": t.fg,
            "fg_2": t.fg_2,
            "fg_3": t.fg_3,
            "fg_on_dark": t.fg_on_dark,
            "fg_on_accent": t.fg_on_accent,
            "border": t.border,
            "border_strong": t.border_strong,
            "topbar_bg": t.topbar_bg,
            "accent": t.accent,
            "accent_hover": t.accent_hover,
            "accent_press": t.accent_press,
            "accent_disabled": t.accent_disabled,
            "accent_soft": t.accent_soft,
            "success": t.success,
            "success_soft": t.success_soft,
            "warning": t.warning,
            "warning_soft": t.warning_soft,
            "danger": t.danger,
            "danger_soft": t.danger_soft,
            "info": t.info,
            "info_soft": t.info_soft,
            "radius_md": str(t.radius_md),
            "space_sm": str(t.space_sm),
            "space_md": str(t.space_md),
        }

    def color(self, role: str) -> QColor:
        """按语义角色取 QColor（绘制 / 图标 / 动态着色用）。

        支持的 role 同 values() 的键（取色值部分）。
        """
        t = self._tokens
        table = {
            "bg": t.bg, "surface_1": t.surface_1, "surface_2": t.surface_2,
            "surface_3": t.surface_3, "fg": t.fg, "fg_2": t.fg_2,
            "fg_3": t.fg_3,             "fg_on_dark": t.fg_on_dark,
            "fg_on_accent": t.fg_on_accent, "border": t.border,
            "border_strong": t.border_strong,
            "accent": t.accent, "accent_hover": t.accent_hover,
            "accent_press": t.accent_press, "accent_soft": t.accent_soft,
            "success": t.success, "warning": t.warning,
            "danger": t.danger, "info": t.info,
        }
        if role not in table:
            raise KeyError(f"unknown color role: {role!r}")
        return QColor(table[role])

    def palette(self) -> QPalette:
        """返回当前 QPalette（公开访问，替代旧私有 _palette）。"""
        return self._palette

    def stylesheet(self) -> str:
        """返回完整控件样式表。"""
        return self._stylesheet

    def font(self, role: str = "body") -> QFont:
        """按角色取字体（CJK 安全回退链）。"""
        chain = _FONT_CHAINS.get(role, _FONT_CHAINS["body"])
        family, size, weight = chain[0]
        f = QFont(family, size, weight)
        # Qt6：一次声明候选家族链，缺字体自动回退
        if hasattr(f, "setFamilies") and len(chain) > 1:
            f.setFamilies([fam for fam, _, _ in chain])
        return f

    def apply_to_app(self, app: QApplication) -> None:
        """将主题应用到整个应用程序。"""
        app.setPalette(self._palette)
        app.setStyleSheet(self._stylesheet)

    # ------------------------------------------------------------
    # 运行时切换
    # ------------------------------------------------------------

    def set_mode(self, mode: str) -> None:
        """切换明暗模式并重建令牌。"""
        if mode not in THEME_MODES:
            raise ValueError(f"mode must be one of {THEME_MODES}, got {mode!r}")
        self.mode = mode
        self._build()

    def set_accent(self, accent: str) -> None:
        """切换强调色并重建令牌。"""
        if accent not in ACCENT_NAMES:
            raise ValueError(f"accent must be one of {ACCENT_NAMES}, got {accent!r}")
        self.accent = accent
        self._build()

    def set_radius_scale(self, scale: float) -> None:
        """调整圆角比例（对应 --radius-scale）。"""
        self.radius_scale = max(0.5, min(2.0, scale))
        self._build()


# 全局单例（mode/accent 命中时复用，避免重复构建）
_current_theme: QtTheme | None = None


def get_theme(mode: str = "light", accent: str = "blue") -> QtTheme:
    """获取全局主题单例；mode/accent 与当前实例一致时直接复用。"""
    global _current_theme
    if (_current_theme is None
            or _current_theme.mode != mode
            or _current_theme.accent != accent):
        _current_theme = QtTheme(mode=mode, accent=accent)
    return _current_theme


def reset_theme() -> None:
    """重置单例（测试隔离用）。"""
    global _current_theme
    _current_theme = None
