#!/usr/bin/env python3
"""
gui/theme.py — Aurora DE 融合主题（纯 Tkinter，零浏览器依赖）
================================================================

从 Aurora DE (de-shell/) 提取的设计令牌落地为 ttk 样式：
- 12 强调色预设（DDE/GNOME/Plasma/UKUI/COSMIC 五大风格融合）
- 明暗双主题（light/dark）
- 4px 间距网格 + 圆角比例（半径 scale 统一控制）
- 字体层级（标题/正文/辅助文字）
- 功能色（成功/警告/危险/信息）

与 web 版无关：本文件不引用任何 HTML/CSS/JS，仅用 Python 标准库。
"""

from __future__ import annotations
import tkinter as tk
from tkinter import ttk


# ================================================================
# 设计令牌定义（对照 tokens.css）
# ================================================================

THEME_NAMES = ["aurora", "dde", "gnome", "plasma", "ukui", "cosmic"]
ACCENT_NAMES = [
    "blue", "violet", "teal", "orange", "rose", "green",
    "cosmic-blue", "cosmic-red", "cosmic-purple", "cosmic-cyan",
    "cosmic-yellow", "cosmic-orange",
]
THEME_MODES = ["light", "dark"]


class ColorScheme:
    """明亮/暗色主题配色表。对照 tokens.css --surface-* / --text-* / --border-*。"""
    
    LIGHT = {
        # Surface layers
        "bg": "#f7f8fb",          # surface-solid
        "surface_1": "#ffffff",   # surface-elev
        "surface_2": "#fafbfd",   # surface-1
        "surface_3": "#f4f5f7",   # sunken
        # Text
        "fg": "#1c2430",          # text-1
        "fg_2": "#566173",        # text-2
        "fg_3": "#8a95a6",        # text-3
        "fg_on_dark": "#ffffff",  # text-on-dark
        # Borders
        "border": "rgba(24, 36, 56, 0.12)",  # border-1
        "border_strong": "rgba(24, 36, 56, 0.2)",  # border-strong
        # Panel/topbar (glass-like)
        "topbar_bg": "rgba(20, 28, 42, 0.40)",
        "panel_bg": "rgba(255, 255, 255, 0.62)",
        "window_bg": "rgba(252, 253, 255, 0.96)",
        "window_header": "rgba(247, 249, 252, 0.92)",
        # Success/Warning/Danger/Info (对照 semantic 功能色)
        "success": "#2eb872",
        "warning": "#e9a23b",
        "danger": "#e5544b",
        "info": "#3a8ee6",
        # Accent container variants
        "accent_container": "hsla(210, 92%, 52%, 0.08)",
        "accent_soft": "hsla(210, 92%, 52%, 0.14)",
    }
    
    DARK = {
        # Surface layers (抬升表面，降低对比)
        "bg": "#202634",          # surface-solid
        "surface_1": "#2a3140",   # surface-elev
        "surface_2": "#262d3a",   # surface-2
        "surface_3": "#1e2532",   # sunken
        # Text
        "fg": "#eef1f6",          # text-1
        "fg_2": "#a7b1c1",        # text-2
        "fg_3": "#727e90",        # text-3
        "fg_on_dark": "#eef1f6",
        # Borders
        "border": "rgba(255, 255, 255, 0.12)",
        "border_strong": "rgba(255, 255, 255, 0.2)",
        # Panel/topbar
        "topbar_bg": "rgba(14, 18, 26, 0.56)",
        "panel_bg": "rgba(30, 36, 48, 0.66)",
        "window_bg": "rgba(30, 35, 46, 0.97)",
        "window_header": "rgba(37, 43, 56, 0.94)",
        # Function colors (调高亮度适配暗色背景)
        "success": "#3dd68a",
        "warning": "#f5b960",
        "danger": "#f06a62",
        "info": "#5aa3f0",
        # Accent container variants
        "accent_container": "hsla(210, 92%, 52%, 0.22)",
        "accent_soft": "hsla(210, 92%, 52%, 0.16)",
    }


# HSL → RGB helper（纯标准库）
def _hsl_to_rgb(h: int, s: float, l: float) -> tuple[int, int, int]:
    """将 HSL (0-360, 0-100, 0-100) 转换为 RGB (0-255)。"""
    s_norm = s / 100.0
    l_norm = l / 100.0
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
    return (
        round((r + m) * 255),
        round((g + m) * 255),
        round((b + m) * 255),
    )


def _rgb_to_hex(r: int, g: int, b: int) -> str:
    return f"#{r:02x}{g:02x}{b:02x}"


def _hsl_to_hex(h: int, s: int, l: int) -> str:
    r, g, b = _hsl_to_rgb(h, s, l)
    return _rgb_to_hex(r, g, b)


# 强调色表（对照 tokens.css data-accent）
ACCENT_TABLE: dict[str, dict] = {
    # Breeze/DDE 系
    "blue": {"h": 210, "s": 92, "l": 52},
    "violet": {"h": 262, "s": 78, "l": 62},
    "teal": {"h": 174, "s": 72, "l": 42},
    "orange": {"h": 24, "s": 92, "l": 56},
    "rose": {"h": 344, "s": 78, "l": 58},
    "green": {"h": 148, "s": 60, "l": 42},
    # COSMIC Epoch（取自 cosmic-theme dark.ron ext_*）
    "cosmic-blue": {"h": 217, "s": 100, "l": 62},
    "cosmic-red": {"h": 337, "s": 94, "l": 60},
    "cosmic-purple": {"h": 278, "s": 100, "l": 74},
    "cosmic-cyan": {"h": 187, "s": 53, "l": 53},
    "cosmic-yellow": {"h": 49, "s": 99, "l": 62},
    "cosmic-orange": {"h": 41, "s": 100, "l": 50},
}


# ================================================================
# Theme 类：单例式配置，运行时可切换
# ================================================================

class Theme:
    """Aurora DE 融合主题管理器。
    
    提供属性化的色彩访问，以及为 ttk 样式表生成配置的接口。
    不直接修改任何 widget——由调用方按需应用。
    """
    
    def __init__(self, mode: str = "light", accent: str = "blue"):
        self.mode = mode
        self.accent = accent
        self._scheme: dict = {}
        self._accent_color: str = ""
        self._apply()
    
    def set_mode(self, mode: str) -> None:
        if mode not in THEME_MODES:
            raise ValueError(f"mode must be one of {THEME_MODES}, got {mode!r}")
        self.mode = mode
        self._apply()
    
    def set_accent(self, accent: str) -> None:
        if accent not in ACCENT_NAMES:
            raise ValueError(f"accent must be one of {ACCENT_NAMES}, got {accent!r}")
        self.accent = accent
        self._apply()
    
    def _apply(self) -> None:
        base = ColorScheme.DARK if self.mode == "dark" else ColorScheme.LIGHT
        ac = ACCENT_TABLE[self.accent]
        color = _hsl_to_hex(ac["h"], ac["s"], ac["l"])
        hover_l = min(ac["l"] + 6, 90)
        press_l = max(ac["l"] - 7, 10)
        
        self._scheme = {
            **base,
            "accent": color,
            "accent_hover": _hsl_to_hex(ac["h"], ac["s"], hover_l),
            "accent_press": _hsl_to_hex(ac["h"], ac["s"], press_l),
            "accent_soft": color.replace(color[:6], "") + "14",  # placeholder
            "radius_sm": 4,       # --r-sm ≈ 10px * 0.4
            "radius_md": 8,       # --r-md ≈ 14px * 0.4
            "radius_lg": 12,      # --r-lg ≈ 18px * 0.4
            "space_xs": 4,        # --space-1
            "space_sm": 8,        # --space-2
            "space_md": 12,       # --space-3
            "space_lg": 16,       # --space-4
            "font_title": ("Inter", "Noto Sans CJK SC", "Microsoft YaHei", 16, "bold"),
            "font_body": ("Inter", "Noto Sans CJK SC", "Microsoft YaHei", 13),
            "font_mono": ("Cascadia Code", "JetBrains Mono", "Consolas", 12),
        }
    
    @property
    def values(self) -> dict:
        return dict(self._scheme)
    
    def apply_to_style(self, style: ttk.Style) -> None:
        """将当前主题应用到指定的 ttk.Style 对象。"""
        scheme = self._scheme
        
        # 基础样式
        style.configure("TFrame", background=scheme["bg"])
        style.configure("TLabel", 
                        foreground=scheme["fg"],
                        background=scheme["bg"],
                        font=scheme["font_body"])
        style.configure("TLabelframe",
                        background=scheme["surface_2"],
                        bordercolor=scheme["border"])
        style.configure("TLabelframe.Label",
                        background=scheme["surface_2"],
                        foreground=scheme["fg_2"],
                        font=(*scheme["font_body"][:2], "medium"))
        
        # 按钮
        style.configure("Accent.TButton",
                        background=scheme["accent"],
                        foreground=scheme["fg_on_dark"],
                        font=scheme["font_body"])
        style.map("Accent.TButton",
                  background=[("active", scheme["accent_hover"]),
                             ("pressed", scheme["accent_press"])])
        
        # Progressbar
        style.configure("TProgressbar",
                        troughcolor=scheme["surface_3"],
                        background=scheme["accent"],
                        borderwidth=0,
                        thickness=8)
        
        # Treeview（外设体检表格）
        style.configure("Treeview",
                        background=scheme["surface_1"],
                        foreground=scheme["fg"],
                        fieldbackground=scheme["surface_1"],
                        font=scheme["font_body"])
        style.configure("Treeview.Heading",
                        background=scheme["surface_2"],
                        foreground=scheme["fg_2"],
                        font=(*scheme["font_body"][:2], "medium"))
        
        # Entry/Combobox
        style.configure("TEntry",
                        fieldbackground=scheme["surface_1"],
                        foreground=scheme["fg"])
        style.configure("TCombobox",
                        fieldbackground=scheme["surface_1"],
                        foreground=scheme["fg"])
        
        # Radiobutton/Checkbutton
        style.configure("TRadiobutton",
                        background=scheme["bg"],
                        foreground=scheme["fg"])
        style.configure("TCheckbutton",
                        background=scheme["bg"],
                        foreground=scheme["fg"])


# ================================================================
# 便捷函数
# ================================================================

_theme_instance: Theme | None = None


def get_theme(mode: str = "light", accent: str = "blue") -> Theme:
    global _theme_instance
    if _theme_instance is None or _theme_instance.mode != mode or _theme_instance.accent != accent:
        _theme_instance = Theme(mode=mode, accent=accent)
    return _theme_instance


def setup_root(root: tk.Tk, theme: Theme) -> None:
    """对 root 窗口设置基础视觉参数（颜色、尺寸、圆角）。"""
    v = theme.values
    root.configure(bg=v["bg"])
    root.title("YuchenOS 安装向导 — Aurora 融合主题")
    # 窗口最小尺寸适配顶栏+进度条+内容区+底栏的布局
    root.minsize(720, 540)
