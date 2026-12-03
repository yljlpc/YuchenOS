#!/usr/bin/env python3
"""
gui/dnd.py — Do Not Disturb (DND) 指示器
========================================

借鉴 LingmoDE 的 DND 机制：
- 状态栏显示月亮图标表示勿扰模式开启
- 点击切换状态（开/关）
- 安装完成后自动重置（避免影响用户日常使用）

集成方式：作为独立组件嵌入主窗口底部工具栏
"""

from __future__ import annotations
import tkinter as tk


class DNDIndicator:
    """勿扰模式指示器 —— 安装后提示用户系统已就绪。"""
    
    # 状态常量
    OFF = "off"
    ON = "on"
    
    def __init__(self, parent: tk.Frame):
        self.parent = parent
        self._state = self.OFF
        
        # 创建指示器按钮（月亮图标用文字模拟）
        self.btn = tk.Button(
            parent,
            text="🌙",
            command=self.toggle,
            relief="flat",
            width=3,
            font=("Segoe UI Emoji", 14),
            bg="#f0f0f0",
            activebackground="#e0e0e0"
        )
        
        # 绑定 tooltip
        self.btn.bind("<Enter>", self._show_tooltip)
        self.btn.bind("<Leave>", self._hide_tooltip)
        
        # 浮动 tooltip 窗口
        self._tooltip_win: tk.Toplevel | None = None
    
    def pack(self, **kwargs):
        self.btn.pack(**kwargs)
    
    def grid(self, **kwargs):
        self.btn.grid(**kwargs)
    
    def toggle(self) -> str:
        """切换 DND 状态，返回新状态。"""
        self._state = self.ON if self._state == self.OFF else self.OFF
        self._update_visual()
        return self._state
    
    @property
    def state(self) -> str:
        return self._state
    
    def reset(self) -> None:
        """重置为关闭状态（安装完成后可调用）。"""
        if self._state == self.ON:
            self._state = self.OFF
            self._update_visual()
    
    def _update_visual(self) -> None:
        """根据当前状态更新视觉表现。"""
        if self._state == self.ON:
            self.btn.config(bg="#2a3140", fg="#fff")
            self.btn.config(text="🌙")
        else:
            self.btn.config(bg="#f0f0f0", fg="#333")
            self.btn.config(text="☀️")
    
    def _show_tooltip(self, event: tk.Event) -> None:
        x, y = event.widget.winfo_rootx(), event.widget.winfo_rooty()
        
        tip_text = "勿扰模式" if self._state == self.ON else "允许通知"
        tip_win = tk.Toplevel(self.parent)
        tip_win.wm_overrideredirect(True)
        tip_win.wm_geometry(f"+{x + 20}+{y - 25}")
        tip_win.configure(bg="#2a3140", highlightthickness=0)
        tk.Label(
            tip_win, text=tip_text,
            bg="#2a3140", fg="#ffffff",
            font=("Microsoft YaHei", 9),
            padx=8, pady=2
        ).pack()
        self._tooltip_win = tip_win
        tip_win.after(1500, tip_win.destroy)
    
    def _hide_tooltip(self, event: tk.Event) -> None:
        if self._tooltip_win is not None:
            try:
                self._tooltip_win.destroy()
            except tk.TclError:
                pass
            self._tooltip_win = None


def add_dnd_toolbar(toolbar: tk.Frame) -> DNDIndicator:
    """向工具栏添加 DND 指示器并布局。"""
    dnd = DNDIndicator(toolbar)
    dnd.pack(side="left", padx=(0, 10))
    return dnd
