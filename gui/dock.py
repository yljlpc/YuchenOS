#!/usr/bin/env python3
"""
gui/dock.py — 任务栏 Dock（macOS 风格）
======================================

借鉴 LingmoDE 的 Dock 设计：
- 底部悬浮圆角容器
- 应用图标网格布局
- 鼠标悬停放大效果（scale transform）
- 固定宽度 + 居中对齐

安装器用途：显示当前阶段状态图标 + 导航快捷键提示
"""

from __future__ import annotations
import tkinter as tk
from typing import Optional


class Dock:
    """底部 Dock 栏 —— macOS 风格悬浮应用栏。"""
    
    ICON_SIZE = 40
    SPACING = 8
    
    def __init__(self, parent: tk.Frame):
        self.parent = parent
        
        # Dock 容器（悬浮在底部中央）
        self.frame = tk.Frame(
            parent,
            bg="rgba(255, 255, 255, 0.44)",
            bd=1,
            relief="solid"
        )
        
        # 图标列表
        self._icons: list[tk.Button] = []
    
    def add_icon(
        self,
        icon_text: str,
        tooltip: str = "",
        command: Optional[tk.Callable] = None,
    ) -> tk.Button:
        """添加一个 Dock 图标按钮。"""
        btn = tk.Button(
            self.frame,
            text=icon_text,
            font=("Segoe UI Emoji", self.ICON_SIZE // 2),
            width=2,
            height=1,
            command=command,
            relief="flat",
            bg="transparent",
            activebackground="transparent"
        )
        
        # 绑定 hover 事件
        btn.bind("<Enter>", lambda e, b=btn: self._on_hover(b))
        btn.bind("<Leave>", lambda e, b=btn: self._on_leave(b))
        
        self._icons.append(btn)
        return btn
    
    def pack(self, **kwargs):
        """布局 Dock 容器到底部中央。"""
        self.frame.pack(
            side="bottom",
            padx=20,
            pady=10,
            before=self.parent.winfo_children()[-1] if self.parent.winfo_children() else None
        )
    
    def grid(self, **kwargs):
        self.frame.grid(**kwargs)
    
    def _on_hover(self, widget: tk.Button) -> None:
        """hover 时轻微放大效果。"""
        widget.config(scale=1.1)
    
    def _on_leave(self, widget: tk.Button) -> None:
        """leave 时恢复。"""
        widget.config(scale=1.0)
    
    def clear(self) -> None:
        """清空所有图标。"""
        for btn in self._icons:
            btn.destroy()
        self._icons.clear()


def create_dock_toolbar(parent: tk.Frame) -> tuple[tk.Frame, Dock]:
    """创建底部工具栏 + Dock，返回 (toolbar_frame, dock)。"""
    v = {}  # 主题色占位
    
    # 工具栏容器
    toolbar = tk.Frame(parent, bg=v.get("bg", "#f7f8fb"), height=60)
    toolbar.pack(fill="x", side="bottom")
    toolbar.pack_propagate(False)
    
    # Dock
    dock = Dock(toolbar)
    
    return toolbar, dock
