#!/usr/bin/env python3
"""
core/peripheral.py — 外设兼容性体检
=================================================================

做什么
------
安装器在装系统之前扫一遍 USB 外设，对每个设备给出「Linux 下能不能用」的
结论与处置建议，避免用户装完系统才发现水冷副屏不亮、鼠标 DPI 改不了。

为什么值得做
------------
这类外设厂商往往只提供 Windows 客户端。用户的真实诉求是「告诉我怎么办」，
而不是「告诉我这个设备不支持」。所以本模块的输出必须永远是**可执行的下一步**：
装哪个包、装完跑什么命令、或者去哪儿找现成驱动。

三条设计原则
------------
1. **零依赖**：只读 /sys，不调 lsusb、不 import pyusb。
   安装介质环境常年缺包，不能因为体检功能把安装器搞挂。
2. **不误判**：VID:PID 命中 ≠ 协议相同。通用芯片 ID（Winbond/WCH/Linux gadget）
   必须标注「需进一步确认」，而不是直接说"支持"。
3. **证据可回溯**：库里没有的设备不静默跳过，而是按接口类给出风险分级，
   并说明这个判断的依据（接口类是什么、为什么据此判风险）。

风险分级
--------
    ok      —— 库中有明确的开源实现，装上即可用
    low     —— 内核原生支持（HID / 存储 / Hub / CDC），大概率无需额外处理
    medium  —— 库中未收录，且为厂商自定义接口类：很可能需要厂商客户端或逆向
    high    —— 库中未收录，且完全无厂商接口：多半是纯 Win-only 设备
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from . import peripheral_db

# USB 设备 sysfs 根目录
SYSFS_USB = "/sys/bus/usb/devices"

# USB 设备/接口类（bInterfaceClass / bDeviceClass）
CLASS_PER_INTERFACE = 0x00
CLASS_AUDIO = 0x01
CLASS_COMM = 0x02          # CDC 串口/网口
CLASS_HID = 0x03           # 键鼠、手柄 —— 内核原生驱动
CLASS_PHYSICAL = 0x05
CLASS_IMAGE = 0x06
CLASS_PRINTER = 0x07
CLASS_STORAGE = 0x08       # U 盘 / 读卡器 / SCSI BOT 显示设备
CLASS_HUB = 0x09
CLASS_CDC_DATA = 0x0a
CLASS_SMART_CARD = 0x0b
CLASS_CONTENT_SEC = 0x0d
CLASS_VIDEO = 0x0e
CLASS_BILLBOARD = 0x11
CLASS_DIAGNOSTIC = 0xdc
CLASS_WIRELESS = 0xe0
CLASS_MISC = 0xef          # 复合设备
CLASS_VENDOR_SPEC = 0xff   # 厂商自定义 —— Win-only 高发区

# 这些类内核通常已有原生驱动，不构成兼容性风险
NATIVE_CLASSES = {
    CLASS_HID, CLASS_STORAGE, CLASS_HUB, CLASS_COMM, CLASS_CDC_DATA,
    CLASS_AUDIO, CLASS_VIDEO, CLASS_PRINTER, CLASS_IMAGE,
    CLASS_SMART_CARD, CLASS_BILLBOARD, CLASS_DIAGNOSTIC, CLASS_WIRELESS,
}

CLASS_NAMES = {
    CLASS_AUDIO: "音频", CLASS_COMM: "CDC 通信", CLASS_HID: "HID 人机接口",
    CLASS_PHYSICAL: "物理接口", CLASS_IMAGE: "图像", CLASS_PRINTER: "打印机",
    CLASS_STORAGE: "存储/大容量", CLASS_HUB: "USB Hub",
    CLASS_CDC_DATA: "CDC 数据", CLASS_SMART_CARD: "智能卡",
    CLASS_CONTENT_SEC: "内容安全", CLASS_VIDEO: "视频",
    CLASS_BILLBOARD: "Billboard", CLASS_DIAGNOSTIC: "诊断设备",
    CLASS_WIRELESS: "无线", CLASS_MISC: "复合/其它", CLASS_VENDOR_SPEC: "厂商自定义",
}


@dataclass
class UsbDevice:
    """一个 USB 设备（整设备，不含接口）。"""

    vid: str
    pid: str
    manufacturer: str = ""
    product: str = ""
    serial: str = ""
    bus_num: str = ""
    device_num: str = ""
    interface_classes: list = field(default_factory=list)  # 去重后的 bInterfaceClass 列表
    # 设备属性（sysfs 采集，缺失时空串）
    usb_version: str = ""   # "USB 2.0" / "USB 3.0" / "USB 3.2 Gen1" / "USB 3.2 Gen2"
    speed_mbps: str = ""    # "480" / "5000" / "10000"
    max_power_ma: str = ""  # "500mA" / "900mA"
    driver_bound: str = ""  # 内核绑定驱动名（空 = 未绑定）
    sysfs_path: str = ""    # /sys/bus/usb/devices/1-2

    @property
    def vid_pid(self) -> str:
        """USB 厂商/产品 ID 组合串，形如 "1234:5678"。"""
        return f"{self.vid}:{self.pid}"

    @property
    def display_name(self) -> str:
        """人类可读名：优先厂商+产品，其次产品，最后 VID:PID。"""
        parts = [p for p in (self.manufacturer, self.product) if p]
        return " ".join(parts) if parts else self.vid_pid

    @property
    def class_text(self) -> str:
        """接口类摘要，如「厂商自定义」「HID 人机接口」。"""
        if not self.interface_classes:
            return "未知"
        names = []
        for c in self.interface_classes:
            n = CLASS_NAMES.get(c, f"0x{c:02x}")
            if n not in names:
                names.append(n)
        return " / ".join(names)

    @property
    def is_vendor_specific_only(self) -> bool:
        """是否所有接口都是厂商自定义类（0xff）。"""
        return bool(self.interface_classes) and all(
            c == CLASS_VENDOR_SPEC for c in self.interface_classes
        )

    @property
    def driver_status(self) -> str:
        """驱动状态摘要文案（供 GUI 展示）。"""
        if not self.driver_bound:
            return "未绑定内核驱动"
        return f"已绑定 {self.driver_bound}"

    @property
    def driver_load_hint(self) -> str:
        """驱动加载提示命令（供 GUI 复制）。"""
        if not self.driver_bound:
            return "（无内核驱动，需安装用户态工具）"
        return f"modprobe {self.driver_bound}"


@dataclass
class PeripheralAdvice:
    """一个设备的体检结论。"""

    device: UsbDevice
    entry: object = None          # peripheral_db.PeripheralEntry | None
    risk: str = "low"             # ok | low | medium | high
    title: str = ""               # 一句话结论
    actions: list = field(default_factory=list)   # 可执行的下一步
    warnings: list = field(default_factory=list)  # 限制与提醒

    @property
    def needs_action(self) -> bool:
        """是否需要用户采取行动（ok/medium/high 风险均需处理，low 无需）。"""
        return self.risk in ("ok", "medium", "high")

    @property
    def status_text(self) -> str:
        """风险等级对应的中文状态文案（供 GUI 状态条展示）。"""
        return {
            "ok": "已有开源驱动",
            "low": "内核已支持",
            "medium": "需自行处理",
            "high": "大概率 Win-only",
        }.get(self.risk, self.risk)


# ---------------------------------------------------------------------------
# 探测
# ---------------------------------------------------------------------------
def _read(path: str) -> str:
    """读一个 sysfs 小文件，失败返回空串（权限/不存在都属正常）。"""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return ""


def _parse_hex(text: str) -> str:
    """sysfs 里的 idVendor/idProduct 是 4 位小写十六进制。"""
    t = (text or "").strip().lower()
    if not t:
        return ""
    try:
        return f"{int(t, 16):04x}"
    except ValueError:
        return ""


def _usb_version_text(bcd: str) -> str:
    """bcdUSB 十六进制 → 人类可读 USB 版本。

    bcdUSB 编码：主字节=major，次字节=minor（BCD 编码）。
    0x0200 → USB 2.0，0x0300 → USB 3.0，0x0310 → USB 3.1 Gen1，
    0x0320 → USB 3.2 Gen2，0x0330 → USB 3.2 Gen2x2。
    """
    t = (bcd or "").strip().lower()
    if not t:
        return ""
    try:
        v = int(t, 16)
    except ValueError:
        return ""
    major = (v >> 8) & 0xff
    minor = v & 0xff
    if major == 2:
        return "USB 2.0"
    if major == 3:
        if minor == 0:
            return "USB 3.0"
        if minor == 10:
            return "USB 3.1 Gen1"
        if minor == 20:
            return "USB 3.2 Gen2"
        return f"USB 3.{minor // 10}"
    return f"USB {major}"


def detect_usb(sysfs_root: str = SYSFS_USB) -> list:
    """
    扫描 sysfs 列出 USB 整设备。

    只认「整设备」条目：sysfs 里 `1-2` 是设备，`1-2:1.0` 是接口。
    接口目录没有 idVendor，按文件名含 ':' 过滤即可。
    """
    devices: list = []
    try:
        entries = sorted(os.listdir(sysfs_root))
    except OSError:
        return devices

    for name in entries:
        # 跳过接口条目与 usbN 根 hub 节点
        if ":" in name or name.startswith("usb"):
            continue
        base = os.path.join(sysfs_root, name)
        vid = _parse_hex(_read(os.path.join(base, "idVendor")))
        pid = _parse_hex(_read(os.path.join(base, "idProduct")))
        if not vid or not pid:
            continue
        # 跳过 Linux Foundation gadget（1d6b）——那是本机 USB gadget，不是外设
        if vid == "1d6b":
            continue

        # 收集该设备的接口类
        classes: list = []
        try:
            for sub in sorted(os.listdir(base)):
                if ":" not in sub:
                    continue
                cls_hex = _read(os.path.join(base, sub, "bInterfaceClass"))
                if not cls_hex:
                    continue
                try:
                    c = int(cls_hex, 16)
                except ValueError:
                    continue
                if c not in classes:
                    classes.append(c)
        except OSError:
            pass

        bus, _, devnum = name.partition("-")
        # USB 版本与速度（bcdUSB → 版本文本, speed → Mbps）
        usb_ver = _read(os.path.join(base, "bcdUSB"))
        speed_raw = _read(os.path.join(base, "speed"))
        usb_version = _usb_version_text(usb_ver)
        speed_mbps = speed_raw.strip() if speed_raw.strip().isdigit() else ""
        # 最大功耗
        max_power = _read(os.path.join(base, "bMaxPower")).strip()
        # 内核驱动绑定（driver 是 symlink，读 target）
        driver_link = os.path.join(base, "driver")
        driver_name = ""
        try:
            driver_name = os.path.basename(
                os.readlink(driver_link)
            ) if os.path.islink(driver_link) else ""
        except OSError:
            pass
        devices.append(UsbDevice(
            vid=vid, pid=pid,
            manufacturer=_read(os.path.join(base, "manufacturer")),
            product=_read(os.path.join(base, "product")),
            serial=_read(os.path.join(base, "serial")),
            bus_num=bus, device_num=devnum,
            interface_classes=classes,
            usb_version=usb_version, speed_mbps=speed_mbps,
            max_power_ma=max_power, driver_bound=driver_name,
            sysfs_path=base,
        ))
    return devices


# ---------------------------------------------------------------------------
# 匹配与建议
# ---------------------------------------------------------------------------
def advise(dev: UsbDevice) -> PeripheralAdvice:
    """给单个设备生成体检结论。"""
    entry = peripheral_db.get(dev.vid_pid)

    # ---- 情况 1：库里命中 ----
    if entry is not None:
        a = PeripheralAdvice(device=dev, entry=entry, risk="ok")
        a.title = f"{dev.display_name} 已有开源实现"

        if entry.broken:
            a.risk = "medium"
            a.title = f"{dev.display_name} 上游驱动已失效（broken）"
            a.warnings.append("上游已将该匹配标记为 broken：直接使用会失败，需等上游修复或自行逆向")
        if entry.unsafe:
            a.warnings.append("需开启实验性/unsafe flag 才能启用，默认配置下不会工作")

        for proj in entry.projects:
            hint = peripheral_db.INSTALL_HINTS.get(proj, "")
            a.actions.append(f"{proj}：{hint}" if hint else proj)

        if entry.capabilities:
            a.actions.append("支持能力：" + "、".join(entry.capabilities))

        if entry.generic_id:
            a.warnings.append(
                "通用芯片 ID，同一 VID:PID 可能对应完全不同的产品；"
                "请核对序列号与硬件修订版后再套用驱动")
            if dev.serial:
                a.actions.append(f"本机序列号：{dev.serial}")
            else:
                a.warnings.append("本机未读到序列号，无法进一步区分同 ID 的不同设备")
        if entry.note:
            a.warnings.append(entry.note)
        return a

    # ---- 情况 2：库里没有 ----
    a = PeripheralAdvice(device=dev, entry=None)

    # 内核原生支持的类 → 低风险
    if dev.interface_classes and all(c in NATIVE_CLASSES for c in dev.interface_classes):
        a.risk = "low"
        a.title = f"{dev.display_name} 使用内核原生接口类，无需额外驱动"
        a.actions.append("一般无需处理；若功能异常，先确认内核模块是否加载")
        return a

    # 全是厂商自定义类 → 高风险
    if dev.is_vendor_specific_only:
        a.risk = "high"
        a.title = f"{dev.display_name} 为厂商自定义接口，Linux 无通用驱动"
        a.actions.append(f"优先查开源实现：usb-rea lookup {dev.vid_pid}")
        a.actions.append("若确无实现，可用 usb-rea 抓包逆向生成 pyusb 脚本"
                         "（见 docs/外设协议逆向指南.md）")
        a.warnings.append("依据：所有接口类的 bInterfaceClass 均为 0xff（厂商自定义），"
                          "这类设备通常只随厂商 Windows 客户端提供协议")
        return a

    # 混合类（含厂商自定义）→ 中风险
    a.risk = "medium"
    a.title = f"{dev.display_name} 含厂商自定义接口，Linux 支持情况未知"
    a.actions.append(f"先查开源实现：usb-rea lookup {dev.vid_pid}")
    a.warnings.append(f"依据：接口类为 {dev.class_text}，其中包含厂商自定义类")
    if dev.serial:
        a.actions.append(f"本机序列号：{dev.serial}（排查时一并记录）")
    return a


def scan(sysfs_root: str = SYSFS_USB) -> list:
    """扫描并体检全部 USB 外设，返回结论列表（按风险从高到低排序）。"""
    result = [advise(d) for d in detect_usb(sysfs_root)]
    order = {"high": 0, "medium": 1, "ok": 2, "low": 3}
    result.sort(key=lambda a: (order.get(a.risk, 9), a.device.vid_pid))
    return result


def summary(advices: list) -> dict:
    """汇总体检结论，供 GUI 顶部状态条与文档使用。"""
    counts = {"ok": 0, "low": 0, "medium": 0, "high": 0}
    for a in advices:
        counts[a.risk] = counts.get(a.risk, 0) + 1
    return {
        "total": len(advices),
        "counts": counts,
        "needs_action": sum(1 for a in advices if a.risk in ("high", "medium")),
        "has_driver": counts.get("ok", 0),
    }


def format_report(advices: list) -> str:
    """生成纯文本体检报告（CLI / 日志用）。"""
    if not advices:
        return "未检测到 USB 外设。"

    lines = ["=" * 62, "YuchenOS 外设兼容性体检报告", "=" * 62, ""]
    s = summary(advices)
    lines.append("检测到 %d 个 USB 设备：已有开源驱动 %d，内核已支持 %d，"
                 "需自行处理 %d" % (s["total"], s["has_driver"],
                                   s["counts"]["low"], s["needs_action"]))
    lines.append("")

    icons = {"ok": "[OK]", "low": "[--]", "medium": "[!!]", "high": "[XX]"}
    for a in advices:
        lines.append(f"{icons.get(a.risk, '[??]')} {a.device.display_name}")
        lines.append(f"      VID:PID {a.device.vid_pid}   接口类 {a.device.class_text}")
        lines.append(f"      {a.title}")
        for act in a.actions:
            lines.append(f"      → {act}")
        for w in a.warnings:
            lines.append(f"      ! {w}")
        lines.append("")
    return "\n".join(lines)
