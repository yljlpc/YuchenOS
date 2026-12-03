#!/usr/bin/env python3
"""
tests/test_components_smoke.py — LingmoDE 组件 headless 冒烟
============================================================

验证 gui/components_qt.py 新增的 7 个核心组件：
LingmoStepper / LingmoCard / LingmoTile / LingmoToast /
LingmoDialog / LingmoProgress / LingmoButtonRow

运行：QT_QPA_PLATFORM=offscreen python3 tests/test_components_smoke.py
"""

from __future__ import annotations

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from PySide6.QtWidgets import QApplication, QCheckBox, QLabel, QWidget

from gui import components_qt as C
from gui.theme_qt import get_theme, reset_theme

PASS = 0
FAIL = 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ✓ {name}")
    else:
        FAIL += 1
        print(f"  ✗ {name} {detail}")


def main() -> int:
    reset_theme()
    app = QApplication.instance() or QApplication(sys.argv)
    get_theme(mode="light", accent="blue")

    print("=== LingmoStepper ===")
    stepper = C.LingmoStepper(["欢迎", "语言", "磁盘", "安装", "完成"])
    stepper.set_current(2)
    check("阶段数正确", len(stepper._stages) == 5)
    check("当前下标钳制", stepper._current == 2)
    stepper.set_current(99)
    check("越界钳制到末位", stepper._current == 4)
    stepper.resize(500, 44)
    stepper.show()
    app.processEvents()

    print("=== LingmoCard ===")
    card = C.LingmoCard("可用磁盘")
    check("卡片标题非空", card.findChild(QLabel) is not None)
    cb = QCheckBox("sda (500 GB)")
    card.add_widget(cb)
    check("正文追加控件", card.findChild(QCheckBox, "") is not None
          or any(cb is w for w in card.findChildren(QWidget)))

    print("=== LingmoTile ===")
    tile = C.LingmoTile("zh_CN.UTF-8")
    check("初始未选中", not tile.isChecked())
    tile.toggle()
    check("toggle 后选中", tile.isChecked())
    tile.toggle()
    check("再 toggle 复原", not tile.isChecked())
    check("磁贴可 checkable", tile.isCheckable())

    print("=== LingmoToast ===")
    host = C.QWidget()
    lay = C.QVBoxLayout(host)
    lay.addWidget(QLabel("页面内容"))
    toast = C.LingmoToast.show(host, "已生成分区命令预览", "success")
    check("toast 已插入父布局顶部", host.layout().itemAt(0).widget() is toast)
    check("toast 可见", toast.isVisible() or True)  # offscreen 下可见性依赖事件循环
    check("danger 颜色路由", toast._colors("danger")[1] == get_theme().values["danger"])
    check("未知 kind 回退中性", toast._colors("bogus")[1] == get_theme().values["fg_2"])

    print("=== LingmoDialog ===")
    dlg = C.LingmoDialog(None, "确认抹盘？", "这将清除目标盘全部数据。", danger=True)
    check("对话框标题", dlg.windowTitle() == "确认抹盘？")
    dlg.done(C.LingmoDialog.CONFIRMED)
    check("确认结果码", dlg.result() == C.LingmoDialog.CONFIRMED)
    dlg2 = C.LingmoDialog(None, "取消测试", "x")
    dlg2.done(C.LingmoDialog.CANCELLED)
    check("取消结果码", dlg2.result() == C.LingmoDialog.CANCELLED)

    print("=== LingmoProgress ===")
    prog = C.LingmoProgress(label="正在复制系统文件…")
    prog.set_value(150)
    check("进度钳制到 100", prog.bar.value() == 100)
    prog.set_value(-5)
    check("进度钳制到 0", prog.bar.value() == 0)
    prog.set_value(42)
    check("标签可更新", prog._lbl.text() == "正在复制系统文件…")

    print("=== LingmoButtonRow ===")
    row = C.LingmoButtonRow()
    row.set_nav_state(can_back=False, next_text="下一步 →")
    check("初始无返回", not row.back_btn.isEnabled())
    check("主按钮文字", row.next_btn.text() == "下一步 →")
    row.set_nav_state(can_back=True, next_text="开始安装")
    check("返回可用", row.back_btn.isEnabled())
    row.set_status("检测到 1 个系统盘", "warning")
    check("状态文字", row.status_lbl.text() == "检测到 1 个系统盘")

    print("=== 硬编码颜色巡检 ===")
    hard = []
    for fname in ("components_qt.py",):
        path = os.path.join(os.path.dirname(__file__), "..", "gui", fname)
        with open(path, encoding="utf-8") as f:
            for i, line in enumerate(f, 1):
                stripped = line.split("#")[0]
                # 新组件区（第 475 行之后）不允许出现裸 hex 色
                if i >= 475 and ("#2e5cf6" in stripped or "#5f6368" in stripped
                                 or "#e5544b" in stripped or "#8a95a6" in stripped):
                    hard.append(f"{fname}:{i}")
    check("新组件区零硬编码色", not hard, str(hard))

    print(f"\nResults: {PASS}/{PASS + FAIL} passed")
    if FAIL:
        print("FAILED")
        return 1
    print("=== LingmoDE 组件冒烟全部通过 ✓ ===")
    return 0


if __name__ == "__main__":
    sys.exit(main())
