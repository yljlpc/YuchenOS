#!/usr/bin/env python3
"""
gui/main.py — YuchenOS 图形安装向导（tkinter，参照 openKylin 安装器布局）
===========================================================================
薄视图层：所有业务逻辑在 core.wizard / core.partitioning / core.install。
界面为 8 阶段向导：欢迎→语言→键盘→磁盘→镜像→用户→安装→完成。

运行（本机有 DISPLAY 时）：
  python3 gui/main.py            # 弹窗（默认 dry-run）
  python3 gui/main.py --allow-write   # 真机写盘（危险，需目标机）
"""

from __future__ import annotations

import sys
import tkinter as tk
from tkinter import ttk, messagebox

sys.path.insert(0, ".")
from core import hardware, wizard, peripheral  # noqa: E402
from gui.theme import get_theme, setup_root  # noqa: E402
from gui.dnd import DNDIndicator, add_dnd_toolbar  # noqa: E402
from gui.panel import ControlPanel, create_panel_button  # noqa: E402
from gui.dock import Dock, create_dock_toolbar  # noqa: E402


class YuchenInstaller:
    STAGE_TITLES = {
        "WELCOME": "欢迎", "LANGUAGE": "语言", "KEYMAP": "键盘布局",
        "DISK": "磁盘分区", "MIRROR": "软件源", "USER": "创建用户",
        "ADVANCED": "高级选项", "PERIPHERAL": "设备体检",
        "INSTALL": "确认并安装", "DONE": "安装完成",
    }

    # 体检状态 → 显示色与标签
    RISK_STYLE = {
        "ok": ("#0a7d33", "已有开源驱动"),
        "low": ("#555", "内核已支持"),
        "medium": ("#b35c00", "需自行处理"),
        "high": ("#c62828", "大概率 Win-only"),
    }

    def __init__(self, root: tk.Tk, allow_write: bool = False):
        self.w = wizard.Wizard(allow_write=allow_write)
        self.allow_write = allow_write
        self.root = root
        
        # Aura DE 融合主题（默认 aurora 布局 + blue 强调色）
        self._theme = get_theme(mode="light", accent="blue")
        self._style = ttk.Style()
        self._theme.apply_to_style(self._style)
        
        self.root.title("YuchenOS 安装向导 — Aurora 融合主题")
        self.root.geometry("780x620")  # 增加高度以容纳 Dock
        setup_root(root, self._theme)

        self._build_shell()
        self._refresh()
        self._render()

    # ------------------------------------------------------------------
    def _build_shell(self):
        v = self._theme.values
        top = tk.Frame(self.root, padx=16, pady=12)
        top.pack(fill="x")
        
        # 顶栏背景（模拟 Aurora 毛玻璃顶栏）
        top.configure(bg=v["topbar_bg"])
        top_frame = tk.Frame(top, bg=v["topbar_bg"])
        top_frame.pack(fill="x")
        
        # 右上角：控制中心按钮
        self.panel_btn = create_panel_button(top_frame, self._open_panel)
        self.panel_btn.pack(side="right", padx=(8, 0))
        
        self.progress = ttk.Progressbar(top_frame, orient="horizontal", mode="determinate")
        self.progress["maximum"] = len(wizard.STAGES) - 1
        self.progress.pack(fill="x", pady=(0, 8))
        
        self.title_lbl = tk.Label(
            top_frame, 
            text="", 
            font=("Microsoft YaHei", 18, "bold"),
            bg=v["topbar_bg"],
            fg=v["fg"]
        )
        self.title_lbl.pack(anchor="w")

        self.body = tk.Frame(self.root, bg=v["surface_2"])
        self.body.pack(fill="both", expand=True, padx=16, pady=8)

        bot = tk.Frame(self.root, padx=16, pady=12, bg=v["bg"])
        bot.pack(fill="x")
        self.back_btn = ttk.Button(bot, text="← 上一步", command=self._back)
        self.back_btn.pack(side="left")
        self.next_btn = ttk.Button(
            bot, 
            text="下一步 →", 
            command=self._next,
            style="Accent.TButton"
        )
        self.next_btn.pack(side="right")
        self.status_lbl = tk.Label(bot, text="", fg=v["fg_2"])
        self.status_lbl.pack(side="right", padx=12)
        
        # 底部工具栏：DND 指示器 + Dock
        self.toolbar = tk.Frame(bot, bg=v["bg"], height=50)
        self.toolbar.pack(fill="x", side="bottom")
        self.toolbar.pack_propagate(False)
        
        # DND 指示器（左下角）
        self.dnd = add_dnd_toolbar(self.toolbar)
        self.dnd.pack(side="left")
        
        # Dock（底部中央悬浮）
        self.dock = Dock(bot)
        self.dock.add_icon("📁", tooltip="文件管理器")
        self.dock.add_icon("⌨", tooltip="终端", command=self._open_terminal)
        self.dock.add_icon("⚙", tooltip="设置", command=self._open_settings)
        self.dock.add_icon("💻", tooltip="YuchenOS", command=None)
        self.dock.pack()
        
        # 创建控制面板（初始隐藏）
        self.control_panel = ControlPanel(
            self.root,
            close_callback=self._close_panel
        )

    # ------------------------------------------------------------------
    def _refresh(self):
        self.w._refresh()

    # ------------------------------------------------------------------
    def _render(self):
        for ch in self.body.winfo_children():
            ch.destroy()
        st = self.w.stage
        idx = self.w.stage_index()
        self.progress["value"] = idx
        self.title_lbl.config(text=self.STAGE_TITLES[st])
        self.status_lbl.config(text="")
        getattr(self, f"_page_{st.lower()}")()
        self.back_btn.config(state="normal" if idx > 0 else "disabled")
        self.next_btn.config(
            text="开始安装" if st == "INSTALL" else ("完成" if st == "DONE" else "下一步 →")
        )
        # 刷新组件配色
        v = self._theme.values
        self.body.configure(bg=v["surface_2"])

    # ---- 各页 ----
    def _page_welcome(self):
        v = self._theme.values
        tk.Label(
            self.body, 
            justify="left", 
            wraplength=560,
            font=("Microsoft YaHei", 13),
            bg=v["surface_2"],
            fg=v["fg"]
        ,
                 text=("YuchenOS 图形安装器\n\n"
                        "参照 openKylin / Debian 安装流程研发。\n"
                        "本向导将：探测硬件 → 分区 → 复制系统 → 装引导器 → 完成。\n\n"
                        "默认 DRY-RUN（只生成命令预览，不写盘）。")).pack(anchor="w")
        self._disk_summary()

    def _page_language(self):
        v = self._theme.values
        fr = tk.LabelFrame(self.body, text="系统语言", padx=12, pady=12)
        fr.pack(anchor="w")
        self.lang_v = tk.StringVar(value=self.w.lang)
        for i, l in enumerate(["zh_CN.UTF-8", "en_US.UTF-8", "ja_JP.UTF-8"]):
            tk.Radiobutton(fr, text=l, value=l, variable=self.lang_v,
                          bg=v["surface_2"], fg=v["fg"]).grid(row=i, column=0, sticky="w")

    def _page_keymap(self):
        v = self._theme.values
        fr = tk.LabelFrame(self.body, text="键盘布局", padx=12, pady=12)
        fr.pack(anchor="w")
        self.km_v = tk.StringVar(value=self.w.keymap)
        for i, k in enumerate(["us", "cn", "jp", "colemk"]):
            tk.Radiobutton(fr, text=k, value=k, variable=self.km_v,
                          bg=v["surface_2"], fg=v["fg"]).grid(row=i, column=0, sticky="w")

    def _page_disk(self):
        v = self._theme.values
        self._disk_summary()
        self._build_part_table()
        self.layout_v = tk.StringVar(value=self.w.disk_layout)
        lf = tk.LabelFrame(self.body, text="布局", padx=12, pady=8)
        lf.pack(anchor="w", pady=8)
        tk.Radiobutton(lf, text="全盘安装（清空整盘，需二次确认）", variable=self.layout_v,
                       value="wipe", bg=v["surface_2"], fg=v["fg"]).pack(anchor="w")
        tk.Radiobutton(lf, text="自定义（保留现有分区）", variable=self.layout_v,
                       value="custom", bg=v["surface_2"], fg=v["fg"]).pack(anchor="w")

    def _page_mirror(self):
        v = self._theme.values
        tk.Label(self.body, text="软件源 / 安装介质（rootfs 来源）",
                 font=("Microsoft YaHei", 13),
                 bg=v["surface_2"], fg=v["fg"]).pack(anchor="w")
        self.mir_v = tk.StringVar(value=self.w.source_rootfs)
        ttk.Entry(self.body, textvariable=self.mir_v).pack(anchor="w", fill="x", pady=(6, 0))
        tk.Label(self.body, text="示例：/yuchen/rootfs.img（live 环境挂载点）",
                 fg=v["fg_3"]).pack(anchor="w")

    def _page_user(self):
        v = self._theme.values
        tk.Label(self.body, text="首个用户名",
                 font=("Microsoft YaHei", 13),
                 bg=v["surface_2"], fg=v["fg"]).pack(anchor="w")
        self.user_v = tk.StringVar(value=self.w.first_user)
        ttk.Entry(self.body, textvariable=self.user_v, width=28).pack(anchor="w", pady=6)
        self.efi_v = tk.BooleanVar(value=self.w.use_efi)
        tk.Checkbutton(self.body, text="启用 UEFI 引导（存在 EFI 分区时）",
                       variable=self.efi_v,
                       bg=v["surface_2"], fg=v["fg"]).pack(anchor="w")

    def _page_advanced(self):
        v = self._theme.values
        # 根文件系统选择
        fs_fr = tk.LabelFrame(self.body, text="根文件系统", padx=12, pady=8)
        fs_fr.pack(anchor="w", fill="x")
        self.fs_v = tk.StringVar(value=self.w.root_fs)
        tk.Radiobutton(fs_fr, text="ext4（稳定，兼容性好）", value="ext4",
                       variable=self.fs_v, bg=v["surface_2"], fg=v["fg"]).pack(anchor="w")
        tk.Radiobutton(fs_fr, text="btrfs（支持快照与压缩）", value="btrfs",
                       variable=self.fs_v, bg=v["surface_2"], fg=v["fg"]).pack(anchor="w")

        # Swap 设置
        sw_fr = tk.LabelFrame(self.body, text="交换空间（Swap）", padx=12, pady=8)
        sw_fr.pack(anchor="w", fill="x", pady=(8, 0))
        self.swap_v = tk.StringVar(value=self.w.swap_size)
        tk.Radiobutton(sw_fr, text="自动（按内存大小智能选择）", value="auto",
                       variable=self.swap_v, bg=v["surface_2"], fg=v["fg"]).pack(anchor="w")
        tk.Radiobutton(sw_fr, text="无（不使用 Swap）", value="0",
                       variable=self.swap_v, bg=v["surface_2"], fg=v["fg"]).pack(anchor="w")
        ttk.Combobox(sw_fr, textvariable=self.swap_v,
                     values=["2G", "4G", "8G", "16G"],
                     state="readonly", width=8).pack(side="right", pady=4)
        tk.Label(sw_fr, text="或手动输入大小", fg=v["fg_3"]).pack(side="right", padx=(0, 8))

        # Home 分区比例（仅 hbsplit 模式生效）
        hm_fr = tk.LabelFrame(self.body, text="Home 分区比例（仅 hbsplit 模式）",
                              padx=12, pady=8)
        hm_fr.pack(anchor="w", fill="x", pady=(8, 0))
        self.home_v = tk.IntVar(value=self.w.home_pct)
        tk.Scale(hm_fr, from_=10, to=90, orient="horizontal",
                 variable=self.home_v, label="% 分配给 /home",
                 length=400,
                 troughcolor=v["surface_3"],
                 highlightthickness=0).pack(fill="x")

    def _page_peripheral(self):
        """设备体检页：扫描 USB 外设，告知 Linux 下的可用性与处置方式。"""
        advices = self.w.scan_peripherals()
        s = peripheral.summary(advices)
        v = self._theme.values

        if not advices:
            tk.Label(self.body, text="未检测到 USB 外设。",
                     justify="left", fg=v["fg_2"], bg=v["surface_2"]).pack(anchor="w")
            tk.Label(self.body, text="若你使用的是非 USB 外设（PCIe / 板载），"
                                     "本项检查不适用，可直接下一步。",
                     justify="left", fg=v["fg_3"], bg=v["surface_2"]).pack(anchor="w", pady=(8, 0))
            return

        head = (f"检测到 {s['total']} 个 USB 设备：已有开源驱动 {s['has_driver']} 个，"
                f"内核原生支持 {s['counts']['low']} 个，"
                f"需要额外处理 {s['needs_action']} 个")
        tk.Label(self.body, text=head, justify="left",
                 bg=v["surface_2"], fg=v["fg"]).pack(anchor="w")

        cols = ("name", "status", "vidpid", "cls")
        tree = ttk.Treeview(self.body, columns=cols, show="headings", height=8)
        for cid, title, width in (("name", "设备", 220),
                                  ("status", "状态", 110),
                                  ("vidpid", "VID:PID", 95),
                                  ("cls", "接口类", 130)):
            tree.heading(cid, text=title)
            tree.column(cid, width=width, anchor="w")
        tree.pack(fill="both", expand=True, pady=(8, 4))
        for risk, color in (("ok", v["success"]), ("medium", v["warning"]),
                            ("high", v["danger"])):
            tree.tag_configure(risk, foreground=color)

        amap = {}
        for i, a in enumerate(advices):
            iid = f"p{i}"
            amap[iid] = a
            tree.insert("", "end", iid=iid, values=(
                a.device.display_name,
                a.status_text,
                a.device.vid_pid,
                a.device.class_text,
            ), tags=(a.risk,))

        detail = tk.Text(self.body, height=8, width=70, bg=v["surface_1"],
                         wrap="word", relief="flat", fg=v["fg"])
        detail.pack(fill="both", expand=True, pady=(4, 0))
        detail.insert("1.0", "选中上表中的设备查看详情与处置建议。")
        detail.config(state="disabled")

        def on_select(_evt, t=tree, m=amap, d=detail):
            sel = t.selection()
            if not sel:
                return
            a = m[sel[0]]
            lines = [f"{a.device.display_name}  ({a.device.vid_pid})", a.title, ""]
            if a.actions:
                lines.append("建议：")
                lines += [f"  → {x}" for x in a.actions]
            if a.warnings:
                lines.append("")
                lines.append("注意：")
                lines += [f"  ! {x}" for x in a.warnings]
            d.config(state="normal")
            d.delete("1.0", "end")
            d.insert("1.0", "\n".join(lines))
            d.config(state="disabled")

        tree.bind("<<TreeviewSelect>>", on_select)
        if amap:
            first = next(iter(amap))
            tree.selection_set(first)
            on_select(None)

        tk.Label(self.body,
                 text="说明：以上结论在系统安装完成后生效。"
                      "VID:PID 相同不代表协议相同——通用芯片 ID 的设备需再核对序列号。",
                 justify="left", fg=v["fg_3"], wraplength=560,
                 bg=v["surface_2"]).pack(anchor="w", pady=(6, 0))

    def _page_install(self):
        v = self._theme.values
        self._collect_form()
        # 在预览顶部显示分区摘要
        if getattr(self.w, 'plan', None) and self.w.plan.mount_table:
            lines = ["分区方案："]
            for part, mp in sorted(self.w.plan.mount_table.items()):
                if mp == "[SWAP]":
                    lines.append(f"  {part}  →  [SWAP]")
                elif mp:
                    lines.append(f"  {part}  →  {mp}")
            tk.Label(self.body, text="\n".join(lines), justify="left",
                     bg=v["surface_2"], fg=v["fg"]).pack(anchor="w", fill="x")
            tk.Frame(self.body, height=8).pack(fill="x")
        tk.Label(self.body, text="将执行的分区命令（DRY-RUN 预览）",
                 font=("Microsoft YaHei", 11, "bold"),
                 bg=v["surface_2"], fg=v["fg"]).pack(anchor="w")
        self.cmd_box = tk.Text(self.body, height=10, width=70, bg=v["surface_1"],
                               fg=v["fg"], font=("Cascadia Code", 12))
        self.cmd_box.pack(fill="both", expand=True, pady=8)
        self.cmd_box.insert("1.0", "（点击“开始安装”后生成；默认 dry-run 不落盘）\n")

    def _page_done(self):
        v = self._theme.values
        rep = self.w.summary()
        lines = [
            "目标盘：", rep.get("target_disk", ""),
            "布局：", rep.get("layout", ""),
            "引导：", rep.get("boot_mode", ""),
            "首个用户：", rep.get("first_user", ""),
            "根文件系统：", rep.get("root_fs", ""),
            "Swap：", rep.get("swap_size", "auto"),
            "写盘：", "是" if self.allow_write else "否（dry-run 预览）",
        ]
        s = "　".join(x for x in lines if x)
        tk.Label(self.body, text=s, justify="left",
                 bg=v["surface_2"], fg=v["fg"]).pack(anchor="w")
        ir = rep.get("install_report", {})
        if ir:
            tk.Label(self.body, text=f"下一步：{ir.get('next','')}",
                     bg=v["surface_2"], fg=v["fg"]).pack(anchor="w", pady=(8, 0))
        for e in rep.get("errors", []):
            tk.Label(self.body, text=f"✗ {e}", fg=v["danger"],
                     bg=v["surface_2"]).pack(anchor="w")

        # 外设体检结论：装完之后用户真正要照着做的清单
        needs = [a for a in self.w.peripherals if a.needs_action]
        if needs:
            tk.Label(self.body, text="设备体检结论（装完后需处理）",
                     font=("Microsoft YaHei", 11, "bold"),
                     bg=v["surface_2"], fg=v["fg"]).pack(anchor="w", pady=(10, 2))
            for a in needs:
                color = self.RISK_STYLE.get(a.risk, (v["fg_2"], ""))[0]
                tk.Label(self.body,
                         text=f"● {a.device.display_name} — {a.status_text}",
                         fg=color, justify="left",
                         bg=v["surface_2"]).pack(anchor="w")
                for act in a.actions:
                    tk.Label(self.body, text=f"    → {act}", fg=v["fg_2"],
                             justify="left", wraplength=520,
                             bg=v["surface_2"]).pack(anchor="w")
                for w in a.warnings:
                    tk.Label(self.body, text=f"    ! {w}", fg="#8a6d00",
                             justify="left", wraplength=520,
                             bg=v["surface_2"]).pack(anchor="w")

    # ---- 磁盘摘要 / 分区表 ----
    def _disk_summary(self):
        v = self._theme.values
        fr = tk.LabelFrame(self.body, text="可用磁盘", padx=10, pady=8)
        fr.pack(anchor="w", fill="x", pady=(0, 6))
        usable = self.w.usable_disks()
        for d in usable:
            row = tk.Frame(fr, bg=v["surface_2"]); row.pack(fill="x")
            ttk.Checkbutton(row, text=f"{d.name} ({hardware.format_size(d.size_bytes)})",
                            variable=self._disk_var(d.name), state="normal",
                            background=v["surface_2"], foreground=v["fg"]).pack(side="left")
        blocked = [d for d in self.w.disks if not d.usable()]
        for d in blocked:
            tk.Label(fr, text=f"  ✗ {d.name} — {d.guardrail}",
                     fg=v["danger"], bg=v["surface_2"]).pack(anchor="w")

    def _disk_var(self, name):
        vname = f"dv_{name}"
        if not hasattr(self, vname):
            cur = self.w.target_disk
            setattr(self, vname, tk.StringVar(value=(cur == name)))
        return getattr(self, vname)

    def _build_part_table(self):
        fr = tk.LabelFrame(self.body, text="目标盘分区（选中磁盘后显示）", padx=8, pady=8)
        fr.pack(anchor="w", fill="x")
        self._part_fr = fr
        # 动态内容：随选择更新（self 是安装器对象，非 Tk，须走 self.root.after）
        self.root.after(0, self._fill_parts)

    def _fill_parts(self):
        fr = self._part_fr
        # 延迟回调可能在磁盘页已被切换/销毁后才触发 → 需先判活
        try:
            if not fr.winfo_exists():
                return
        except tk.TclError:
            return
        for c in fr.winfo_children():
            c.destroy()
        name = self._selected_disk()
        if not name:
            tk.Label(fr, text="（尚未选择目标磁盘）").pack(anchor="w"); return
        d = next((x for x in self.w.disks if x.name == name), None)
        if d is None:
            tk.Label(fr, text=f"{name} 不存在").pack(anchor="w"); return
        for p in d.partitions:
            tk.Label(fr, text=f"  {p.name:<14} {hardware.format_size(p.size_bytes):>8}  "
                              f"{p.fs_type or '未格式化':<8} {p.mountpoint or ''}",
                     bg="#fafafa").pack(anchor="w", fill="x")

    def _selected_disk(self) -> str:
        for d in self.w.disks:
            if self._disk_var(d.name).get():
                return d.name
        return ""

    # ---- 表单回收 ----
    def _collect_form(self):
        # 回收各页表单变量 → wizard 状态
        for attr in ("lang_v", "km_v", "mir_v", "user_v"):
            v = getattr(self, attr, None)
            if v is None:
                continue
            val = v.get()
            if attr == "lang_v":
                self.w.lang = val
            elif attr == "km_v":
                self.w.keymap = val
            elif attr == "mir_v":
                self.w.source_rootfs = val
            elif attr == "user_v":
                self.w.first_user = val
        if hasattr(self, "layout_v"):
            self.w.disk_layout = self.layout_v.get()
        if hasattr(self, "efi_v"):
            self.w.use_efi = self.efi_v.get()
        if hasattr(self, "fs_v"):
            self.w.root_fs = self.fs_v.get()
        if hasattr(self, "swap_v"):
            self.w.swap_size = self.swap_v.get()
        if hasattr(self, "home_v"):
            self.w.home_pct = self.home_v.get()
        self.w.target_disk = self._selected_disk()

    # ---- 导航 ----
    def _next(self):
        self._collect_form()
        if self.w.stage == "INSTALL":
            self._start_install()
            return
        if self.w.validate():
            self.w.next()
            self._render()
        else:
            self.status_lbl.config(text="；".join(self.w.errors), fg="#c0392b")

    def _back(self):
        self._collect_form()
        self.w.back()
        self._render()

    def _start_install(self):
        self._collect_form()
        if not self.w.target_disk:
            messagebox.showwarning("提示", "请先在磁盘页选择目标盘")
            return
        if self.allow_write:
            msg = ("将以【真实写盘】模式执行！\n目标盘 "
                   f"{self.w.target_disk} 上的数据将被清除。\n确认继续？")
            if not messagebox.askyesno("高危操作", msg, icon="warning"):
                return
        ok = self.w.install()
        self._render()
        # 把命令预览贴回安装页：仅当 cmd_box 仍存活（尚未被 _render 销毁）
        box = getattr(self, "cmd_box", None)
        if box is not None:
            try:
                alive = box.winfo_exists()
            except tk.TclError:
                alive = False
            if alive and self.w.plan:
                box.delete("1.0", "end")
                box.insert("1.0", "\n".join(self.w.plan.log))
        if not ok:
            self.status_lbl.config(text="；".join(self.w.errors) or "安装失败", fg="#c0392b")
        
        # 安装完成后重置 DND（如果开启过）
        if hasattr(self, 'dnd'):
            self.dnd.reset()

    # ------------------------------------------------------------------
    # LingmoDE 风格功能方法
    # ------------------------------------------------------------------
    
    def _open_panel(self) -> None:
        """打开控制中心抽屉。"""
        self.control_panel.show()
    
    def _close_panel(self) -> None:
        """关闭控制面板。"""
        self.control_panel.hide()
    
    def _open_terminal(self) -> None:
        """打开终端应用（占位，实际可集成 gnome-terminal/konsole）。"""
        messagebox.showinfo("提示", "终端应用暂未实现\n（LingmoDE 融合层预留接口）")
    
    def _open_settings(self) -> None:
        """打开设置界面（占位）。"""
        messagebox.showinfo("提示", "设置应用暂未实现\n（LingmoDE 融合层预留接口）")


def main():
    allow_write = "--allow-write" in sys.argv
    root = tk.Tk()
    YuchenInstaller(root, allow_write=allow_write)
    root.mainloop()


if __name__ == "__main__":
    main()
