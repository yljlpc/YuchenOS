#!/usr/bin/env python3
"""
gui/panel.py — 控制中心抽屉（Control Center Panel）
===================================================

借鉴 LingmoDE 的控制中心设计：
- 右侧滑出面板，覆盖主界面
- 包含：网络、蓝牙、音量、亮度、深色模式快捷开关
- 点击遮罩或 ESC 键收起
- 主题联动：修改设置后实时刷新 UI

安装器用途：提供「高级选项」的图形化入口
"""

from __future__ import annotations
import tkinter as tk
from typing import Callable, Optional


class ControlPanel:
    """控制中心抽屉 —— 从右侧滑入的设置面板。"""
    
    def __init__(
        self,
        parent: tk.Frame,
        close_callback: Optional[Callable] = None,
    ):
        self.parent = parent
        self.close_cb = close_callback
        self.opened = False
        
        # 获取主题值（默认 light + blue）
        from gui.theme import get_theme
        theme = get_theme(mode="light", accent="blue")
        v = theme.values
        
        # 遮罩层（半透明背景）
        self.overlay = tk.Canvas(parent, bg=v["scrim"], cursor="hand2")
        self.overlay.place(relwidth=1, relheight=1)
        self.overlay.bind("<Button-1>", self._close)
        
        # 抽屉面板（右侧 320px 宽）
        self.panel_w = 320
        self.drawer = tk.Frame(
            parent,
            bg=v["surface_1"],
            relief="solid",
            bd=1
        )
        self.drawer.place(
            relx=1.0, rely=0.0,
            anchor="ne",
            relheight=1.0,
            width=self.panel_w
        )
        
        # 标题栏
        title_bar = tk.Frame(self.drawer, bg=v["topbar_bg"], height=40)
        title_bar.pack(fill="x")
        title_bar.pack_propagate(False)
        
        tk.Label(
            title_bar,
            text="⚙ 控制中心",
            font=("Microsoft YaHei", 13, "bold"),
            bg=v["topbar_bg"],
            fg=v["fg"]
        ).pack(side="left", padx=16, pady=10)
        
        tk.Label(
            title_bar,
            text="✕",
            font=("Microsoft YaHei", 14),
            bg=v["topbar_bg"],
            fg=v["fg"],
            cursor="hand2"
        ).pack(side="right", padx=16, pady=10)
        
        # 内容区（可滚动）
        content = tk.Frame(self.drawer, bg=v["surface_1"])
        content.pack(fill="both", expand=True, padx=16, pady=12)
        
        # 模块列表
        self._modules = []
        self._add_module("网络", content, icon="📶", default=True)
        self._add_module("蓝牙", content, icon="🔵", default=False)
        self._add_module("深色模式", content, icon="🌙", default=False)
        self._add_module("音量", content, icon="🔊", default=True)
        
        # 保存引用以便动画打开
        self.drawer_ref = self.drawer
    
    def _add_module(self, name: str, container: tk.Frame, icon: str, default: bool) -> None:
        """添加一个功能模块行。"""
        fr = tk.Frame(container, bg=v["surface_2"], height=44)
        fr.pack(fill="x", pady=4)
        fr.pack_propagate(False)
        
        v = {}  # 从主题取色
        tk.Label(fr, text=f"{icon}  {name}", bg=v.get("surface_2", "#fafbfd"),
                 fg=v.get("fg", "#1c2430")).pack(side="left", padx=12)
        
        # Toggle switch（用 Checkbutton 模拟）
        var = tk.BooleanVar(value=default)
        cb = tk.Checkbutton(
            fr, variable=var, onvalue=True, offvalue=False,
            bg=v.get("surface_2", "#fafbfd"),
            fg=v.get("fg", "#1c2430"),
            selectcolor=v.get("accent", "#15b7ff"),
            command=lambda: self._on_toggle(name, var.get())
        )
        cb.pack(side="right", padx=12)
        
        self._modules.append({"name": name, "var": var})
    
    def _on_toggle(self, name: str, value: bool) -> None:
        """处理切换事件，可扩展为实际设置联动。"""
        print(f"[控制中心] {name} {'开启' if value else '关闭'}")
        # TODO: 联动到 core/install.py 的实际配置
    
    def show(self) -> None:
        """展开抽屉（带动画效果由 caller 控制）。"""
        if self.opened:
            return
        self.opened = True
        # 简单淡入：先隐藏再显示
        self.overlay.lift()
        self.drawer.lift()
        self.drawer.place(relx=1.0, rely=0.0, anchor="ne", relheight=1.0, width=self.panel_w)
    
    def hide(self) -> None:
        """收起抽屉。"""
        if not self.opened:
            return
        self.opened = False
        self.drawer.place_forget()
        self.overlay.place_forget()
        if self.close_cb:
            self.close_cb()
    
    def _close(self, event: tk.Event | None = None) -> None:
        self.hide()
    
    def update_theme(self, mode: str, accent: str) -> None:
        """响应主题变化，刷新面板配色。"""
        from gui.theme import get_theme
        theme = get_theme(mode=mode, accent=accent)
        v = theme.values
        self.drawer.configure(bg=v["surface_1"])
        # 重新应用各子组件配色...


def create_panel_button(master: tk.Frame, callback: Callable) -> tk.Button:
    """在指定容器上创建「打开控制中心」的按钮。"""
    btn = tk.Button(
        master,
        text="⚙",
        font=("Segoe UI Emoji", 16),
        command=callback,
        relief="flat",
        bg="transparent",
        activebackground="transparent",
        width=2
    )
    return btn
