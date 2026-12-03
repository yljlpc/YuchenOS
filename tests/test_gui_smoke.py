#!/usr/bin/env python3
"""
tests/test_gui_smoke.py — Headless GUI 冒烟测试（PySide6 offscreen）

覆盖：
  1. QApplication 创建 + offscreen 平台
  2. YuchenInstallerQt 实例化（widget 树完整性）
  3. 10 阶段导航（next/back 全链路）
  4. 主题引擎（light/dark/accent）
  5. 图标引擎（MIUI SVG 加载 + null 检测）
  6. 表单收集（_collect_form 写回 wizard）
  7. 进度条 + 标题同步
  8. 信号槽连接验证
  9. 磁盘页渲染（合成盘）
  10. 安装页命令预览（dry-run）

零外部依赖，合成数据驱动，不需要真实显示环境。
运行：QT_QPA_PLATFORM=offscreen python3 tests/test_gui_smoke.py
"""
from __future__ import annotations

import os
import sys

# 必须在 QApplication 之前设置
os.environ["QT_QPA_PLATFORM"] = "offscreen"

# 项目根
_script_dir = os.path.dirname(os.path.abspath(__file__))
_project_root = os.path.dirname(_script_dir)
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

from PySide6.QtWidgets import QApplication
from gui.main_qt import YuchenInstallerQt
from gui.theme_qt import get_theme
from gui.icon_engine import IconEngine
from core import wizard


def test_qapp_creation():
    """[1] QApplication 在 offscreen 平台创建成功。"""
    app = QApplication.instance() or QApplication(sys.argv)
    assert app is not None
    assert app.platformName() == "offscreen"
    print("[1] ✓ QApplication + offscreen 平台创建成功")


def test_window_instantiation():
    """[2] YuchenInstallerQt 实例化，widget 树完整。"""
    app = QApplication.instance() or QApplication(sys.argv)
    win = YuchenInstallerQt(allow_write=False)
    assert win is not None
    assert win.windowTitle() == "YuchenOS 安装向导 — Qt 版"
    assert win.minimumSize().width() == 800
    assert win.minimumSize().height() == 600
    # 核心 widget 存在
    assert hasattr(win, "title_lbl"), "title_lbl 缺失"
    assert hasattr(win, "progress"), "progress 缺失"
    assert hasattr(win, "back_btn"), "back_btn 缺失"
    assert hasattr(win, "next_btn"), "next_btn 缺失"
    assert hasattr(win, "status_lbl"), "status_lbl 缺失"
    assert hasattr(win, "scroll"), "scroll 缺失"
    assert hasattr(win, "body_layout"), "body_layout 缺失"
    # Wizard 业务逻辑实例化
    assert hasattr(win, "w"), "wizard 实例缺失"
    assert win.w.stage == "WELCOME"
    print("[2] ✓ 主窗口实例化 + widget 树完整 + Wizard 解耦")


def test_stage_navigation():
    """[3] 10 阶段导航全链路（WELCOME→...→DONE + back）。"""
    app = QApplication.instance() or QApplication(sys.argv)
    win = YuchenInstallerQt(allow_write=False)
    stages = ["WELCOME", "LANGUAGE", "KEYMAP", "DISK", "MIRROR",
              "USER", "ADVANCED", "PERIPHERAL", "INSTALL", "DONE"]
    # 注入合成盘（在 DISK 阶段 validate 需要 target_disk）
    from core.hardware import Disk, Partition
    synthetic_disk = Disk(
        name="sdb", size_bytes=500_000_000_000,
        is_system_disk=False, is_media_disk=False, is_in_use=False,
        guardrail="",
    )
    win.w.disks = [synthetic_disk]
    win.w._disks_loaded = True
    # 正向遍历到 INSTALL（同步执行，QThread 已移除）
    for i, st in enumerate(stages[:-1]):  # 排除 DONE
        assert win.w.stage == st, f"阶段 {i} 期望 {st}，实际 {win.w.stage}"
        win._render()
        title_text = win.title_lbl.text()
        assert st in title_text or "安装向导" in title_text, \
            f"阶段 {st} 标题未更新: {title_text}"
        expected_pct = int(i / (len(wizard.STAGES) - 1) * 100)
        assert win.progress.value() == expected_pct, \
            f"阶段 {st} 进度条 {win.progress.value()} != {expected_pct}"
        if st == "DISK":
            if hasattr(win, '_disk_vars') and win._disk_vars:
                for name, cb in win._disk_vars.items():
                    cb.setChecked(True)
            win.w.target_disk = "sdb"
            win.w.source_rootfs = "/yuchen/rootfs.img"
        if st != "INSTALL":  # INSTALL 不在循环内 _next，单独触发
            win._next()
    # INSTALL → DONE（同步安装，dry-run 很快）
    assert win.w.stage == "INSTALL"
    win._next()  # 触发同步 _start_install → DONE
    assert win.w.stage == "DONE", f"INSTALL 后期望 DONE，实际 {win.w.stage}"
    assert "安装完成" in win.title_lbl.text(), f"DONE 标题: {win.title_lbl.text()}"
    assert win.progress.value() == 100, f"DONE 进度 {win.progress.value()}"
    # 反向遍历
    for st in reversed(stages[:-1]):
        win._back()
        assert win.w.stage == st, f"回退到 {st} 失败，实际 {win.w.stage}"
    print("[3] ✓ 10 阶段导航全链路（正向+反向）+ 进度条同步")


def test_theme_engine():
    """[4] 主题引擎 light/dark + accent 切换。"""
    app = QApplication.instance() or QApplication(sys.argv)
    t_light = get_theme(mode="light", accent="blue")
    assert t_light is not None
    v = t_light.values
    assert "topbar_bg" in v, "light 主题缺 topbar_bg"
    assert "fg" in v, "light 主题缺 fg"
    assert "surface_2" in v, "light 主题缺 surface_2"
    t_dark = get_theme(mode="dark", accent="violet")
    assert t_dark is not None
    v2 = t_dark.values
    assert "topbar_bg" in v2, "dark 主题缺 topbar_bg"
    win = YuchenInstallerQt(allow_write=False)
    assert win._theme is not None
    assert win._theme.values is not None
    print("[4] ✓ 主题引擎（light/dark + accent 切换 + values 字典）")


def test_icon_engine():
    """[5] 图标引擎 MIUI SVG 加载 + null 检测。"""
    app = QApplication.instance() or QApplication(sys.argv)
    engine = IconEngine()
    known = ["welcome", "language", "keyboard", "disk", "mirror",
             "user", "advanced", "peripheral", "install", "done",
             "arrow-left", "arrow-right"]
    for name in known:
        icon = engine.get_icon(name, size=20)
        assert icon is not None, f"图标 {name} 返回 None"
        pixmap = icon.pixmap(20, 20)
        assert pixmap is not None, f"图标 {name} pixmap 为 None"
    unknown = engine.get_icon("nonexistent_icon_xyz", size=20)
    assert unknown is not None, "未知图标返回 None"
    print("[5] ✓ 图标引擎（12 个已知图标 + 未知图标兜底）")


def test_form_collection():
    """[6] _collect_form 写回 wizard 实例。"""
    app = QApplication.instance() or QApplication(sys.argv)
    win = YuchenInstallerQt(allow_write=False)
    win._next()  # WELCOME → LANGUAGE
    assert win.w.stage == "LANGUAGE"
    win.lang_v.setCurrentText("en_US.UTF-8")
    win._collect_form()
    assert win.w.lang == "en_US.UTF-8", f"lang 未写回: {win.w.lang}"
    win._next()
    assert win.w.stage == "KEYMAP"
    win.km_v.setCurrentText("jp")
    win._collect_form()
    assert win.w.keymap == "jp", f"keymap 未写回: {win.w.keymap}"
    print("[6] ✓ 表单收集（语言 + 键盘写回 wizard）")


def test_progress_and_title():
    """[7] 进度条值 + 标题栏同步。"""
    app = QApplication.instance() or QApplication(sys.argv)
    win = YuchenInstallerQt(allow_write=False)
    # 注入合成盘
    from core.hardware import Disk
    win.w.disks = [Disk(name="sdb", size_bytes=500_000_000_000)]
    win.w._disks_loaded = True
    assert win.progress.value() == 0, f"WELCOME 进度 {win.progress.value()}"
    assert "欢迎" in win.title_lbl.text(), f"WELCOME 标题: {win.title_lbl.text()}"
    for _ in range(3):
        win._next()
    assert win.w.stage == "DISK", f"期望 DISK，实际 {win.w.stage}"
    assert win.progress.value() == 33, f"DISK 进度 {win.progress.value()}"
    assert "磁盘" in win.title_lbl.text(), f"DISK 标题: {win.title_lbl.text()}"
    print("[7] ✓ 进度条 + 标题同步（WELCOME 0% → DISK 33%）")


def test_signal_connections():
    """[8] 信号槽连接验证（按钮点击触发导航）。"""
    app = QApplication.instance() or QApplication(sys.argv)
    win = YuchenInstallerQt(allow_write=False)
    # 模拟点击 next_btn → 阶段推进
    win.next_btn.click()
    assert win.w.stage == "LANGUAGE", f"点击 next 后阶段: {win.w.stage}"
    # 模拟点击 back_btn → 阶段回退
    win.back_btn.click()
    assert win.w.stage == "WELCOME", f"点击 back 后阶段: {win.w.stage}"
    print("[8] ✓ 信号槽连接（next_btn/back_btn clicked → 导航）")


def test_disk_page_render():
    """[9] 磁盘页渲染（合成盘数据不崩）。"""
    app = QApplication.instance() or QApplication(sys.argv)
    win = YuchenInstallerQt(allow_write=False)
    # 注入合成盘
    from core.hardware import Disk
    win.w.disks = [Disk(name="sdb", size_bytes=500_000_000_000)]
    win.w._disks_loaded = True
    for _ in range(3):
        win._next()
    assert win.w.stage == "DISK"
    win._render()
    assert win.body_layout.count() > 0, "DISK 页 body_layout 为空"
    print("[9] ✓ 磁盘页渲染（合成数据 + body_layout 有内容）")


def test_install_page_dryrun():
    """[10] 安装页命令预览 + 同步安装到 DONE（dry-run）。"""
    app = QApplication.instance() or QApplication(sys.argv)
    win = YuchenInstallerQt(allow_write=False)
    # 注入合成盘 + 设置 source_rootfs
    from core.hardware import Disk
    win.w.disks = [Disk(name="sdb", size_bytes=500_000_000_000)]
    win.w._disks_loaded = True
    # 导航到 INSTALL
    install_stage = ["WELCOME", "LANGUAGE", "KEYMAP", "DISK", "MIRROR",
                     "USER", "ADVANCED", "PERIPHERAL"]
    for st in install_stage:
        if st == "DISK":
            if hasattr(win, '_disk_vars') and win._disk_vars:
                for name, cb in win._disk_vars.items():
                    cb.setChecked(True)
            win.w.target_disk = "sdb"
            win.w.source_rootfs = "/yuchen/rootfs.img"
        win._next()
    assert win.w.stage == "INSTALL", f"期望 INSTALL，实际 {win.w.stage}"
    win._render()
    assert win.next_btn.text() == "开始安装", \
        f"INSTALL 页按钮文本: {win.next_btn.text()}"
    # 同步触发安装 → DONE（QThread 已移除，安全）
    win._next()
    assert win.w.stage == "DONE", f"安装后期望 DONE，实际 {win.w.stage}"
    print("[10] ✓ 安装页 dry-run + 同步安装到 DONE")


def main():
    tests = [
        test_qapp_creation,
        test_window_instantiation,
        test_stage_navigation,
        test_theme_engine,
        test_icon_engine,
        test_form_collection,
        test_progress_and_title,
        test_signal_connections,
        test_disk_page_render,
        test_install_page_dryrun,
    ]
    for t in tests:
        t()
    print("\n=== Headless GUI 冒烟测试全部通过 ✓ ===")
    return 0


if __name__ == "__main__":
    sys.exit(main())
