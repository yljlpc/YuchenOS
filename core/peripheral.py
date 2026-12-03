#!/usr/bin/env python3
"""
core/peripheral.py — 外设兼容性体检
=================================================================

做什么
------
安装器在装系统之前扫一遍外设（USB + PCI + 输入 + 块设备 + 网卡），
对每个设备给出「Linux 下能不能用」的结论与处置建议，
避免用户装完系统才发现水冷副屏不亮、鼠标 DPI 改不了。

为什么值得做
------------
这类外设厂商往往只提供 Windows 客户端。用户的真实诉求是「告诉我怎么办」，
而不是「告诉我这个设备不支持」。所以本模块的输出必须永远是**可执行的下一步**：
装哪个包、装完跑什么命令、或者去哪儿找现成驱动。

三条设计原则
------------
1. **零依赖**：只读 /sys，不调 lsusb/lspci、不 import pyusb。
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

覆盖总线
--------
    USB  — /sys/bus/usb/devices（键鼠/水冷/读卡器/打印机）
    PCI  — /sys/bus/pci/devices（显卡/网卡/声卡/蓝牙）
    INPUT— /sys/class/input（键盘/鼠标/手柄/触摸屏）
    BLOCK— /sys/block（U盘/SD卡/移动硬盘）
    NET  — /sys/class/net（有线/无线网卡）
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


# ---------------------------------------------------------------------------
# PCI 设备（显卡/网卡/声卡/蓝牙）
# ---------------------------------------------------------------------------
@dataclass
class PciDevice:
    """一个 PCI 设备（显卡/网卡/声卡/蓝牙控制器）。"""

    vendor: str = ""       # vendor_name（sysfs 采集）
    device: str = ""       # device_name
    vendor_id: str = ""    # 十六进制 vendor ID
    device_id: str = ""    # 十六进制 device ID
    class_code: str = ""   # 十六进制 class code（如 030000 = VGA）
    driver: str = ""       # 内核绑定驱动名
    sysfs_path: str = ""

    @property
    def display_name(self) -> str:
        parts = [p for p in (self.vendor, self.device) if p]
        return " ".join(parts) if parts else f"{self.vendor_id}:{self.device_id}"

    @property
    def class_text(self) -> str:
        """PCI class code → 人类可读。"""
        return _pci_class_text(self.class_code)

    @property
    def driver_status(self) -> str:
        if self.driver:
            return f"已绑定 {self.driver}"
        return "未绑定内核驱动"


# ---------------------------------------------------------------------------
# 输入设备（键盘/鼠标/手柄/触摸屏）
# ---------------------------------------------------------------------------
@dataclass
class InputDevice:
    """一个输入设备（键盘/鼠标/手柄/触摸屏）。"""

    name: str = ""
    phys: str = ""        # 物理位置（如 usb-0000:00:14.0-1/input0）
    bustype: str = ""     # bustype（如 0003 = USB HID, 0019 = BUS_HOST）
    vendor: str = ""
    product: str = ""
    driver: str = ""
    sysfs_path: str = ""

    @property
    def display_name(self) -> str:
        return self.name or f"{self.vendor}:{self.product}"

    @property
    def class_text(self) -> str:
        bt = self.bustype or ""
        names = {"0003": "USB HID", "0019": "总线主机", "0018": "ISA",
                 "000c": "USB", "0011": "PS/2"}
        return names.get(bt, bt or "未知")

    @property
    def driver_status(self) -> str:
        if self.driver:
            return f"已绑定 {self.driver}"
        return "未绑定内核驱动"


# ---------------------------------------------------------------------------
# 块设备（U盘/SD卡/移动硬盘）
# ---------------------------------------------------------------------------
@dataclass
class BlockDevice:
    """一个块设备（U盘/SD卡/移动硬盘）。"""

    name: str = ""         # sdb / nvme0n1
    size_bytes: int = 0
    model: str = ""
    driver: str = ""
    sysfs_path: str = ""

    @property
    def display_name(self) -> str:
        return f"{self.model or self.name} ({self.name})"

    @property
    def class_text(self) -> str:
        return "块设备"

    @property
    def size_human(self) -> str:
        if self.size_bytes <= 0:
            return "?"
        gb = self.size_bytes / (1024 ** 3)
        if gb >= 1:
            return f"{gb:.1f} GB"
        mb = self.size_bytes / (1024 ** 2)
        return f"{mb:.0f} MB"

    @property
    def driver_status(self) -> str:
        if self.driver:
            return f"已绑定 {self.driver}"
        return "未绑定内核驱动"


# ---------------------------------------------------------------------------
# 网络接口（有线/无线网卡）
# ---------------------------------------------------------------------------
@dataclass
class NetDevice:
    """一个网络接口（有线/无线）。"""

    name: str = ""         # eth0 / wlan0
    type: str = ""         # "ether" / "wireless"
    driver: str = ""
    speed: str = ""        # Mbps
    address: str = ""      # MAC
    sysfs_path: str = ""

    @property
    def display_name(self) -> str:
        return self.name

    @property
    def class_text(self) -> str:
        return "无线" if self.type == "wireless" else "以太网"

    @property
    def driver_status(self) -> str:
        if self.driver:
            return f"已绑定 {self.driver}"
        return "未绑定内核驱动"


# ---------------------------------------------------------------------------
# 体检结论（通用，支持所有设备类型）
# ---------------------------------------------------------------------------
@dataclass
class PeripheralAdvice:
    """一个设备的体检结论。"""

    device: object                       # UsbDevice | PciDevice | InputDevice | BlockDevice | NetDevice
    device_type: str = "usb"             # usb | pci | input | block | net
    entry: object = None                 # peripheral_db.PeripheralEntry | None
    risk: str = "low"                    # ok | low | medium | high
    title: str = ""                      # 一句话结论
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

    @property
    def type_label(self) -> str:
        """设备类型中文标签。"""
        return {
            "usb": "USB", "pci": "PCI", "input": "输入",
            "block": "块设备", "net": "网卡",
        }.get(self.device_type, self.device_type)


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


# PCI class code → 人类可读（取高 16 位即 base class）
_PCI_CLASS_NAMES = {
    "010000": "SCSI 存储控制器",
    "010100": "SCSI 目标控制器",
    "010200": "SCSI 中间层控制器",
    "018000": "ATA 控制器",
    "018001": "SATA 控制器",
    "018002": "SATA  AHCI 控制器",
    "0180f0": "串行总线控制器",
    "020000": "以太网控制器",
    "028000": "网络控制器",
    "028001": "InfiniBand 控制器",
    "028200": "主机帧缓冲区",
    "028300": "网络虚拟化",
    "030000": "VGA 兼容控制器",
    "030001": "XGA 兼容控制器",
    "030002": "3D 控制器",
    "038000": "显示控制器（非 VGA）",
    "040000": "视频控制器",
    "040100": "视频解码器",
    "040300": "视频采集器",
    "048000": "图像处理控制器",
    "050000": "PCI 桥",
    "060000": "主机桥",
    "060100": "ISA 桥",
    "060200": "EISA 桥",
    "060400": "PCI-to-PCI 桥",
    "060401": "PCI-to-PCI 桥（Subtractive）",
    "060800": "PCI-to-ISA 桥",
    "068000": "其他桥",
    "078000": "通信控制器",
    "078001": "串行控制器",
    "078002": "并行控制器",
    "078003": "多端口串行控制器",
    "078004": "调制解调器控制器",
    "078005": "GPIB 控制器",
    "078006": "智能多端口串行控制器",
    "078007": "通用 PCI 通信控制器",
    "078008": "调制解调器控制器（软调制解调器）",
    "078009": "红外控制器",
    "07800a": "SD 主机控制器",
    "07800b": "MSP 控制器",
    "07800c": "非易失性内存控制器",
    "07800d": "非易失性内存 Express 控制器",
    "07800e": "非易失性内存 Express 交换",
    "07800f": "非易失性内存 Express 转换器",
    "088000": "音频设备",
    "088001": "音频处理控制器",
    "088002": "音频混合器",
    "088003": "音频功能控制器",
    "088004": "音频控制器",
    "098000": "处理加速器",
    "0a0000": "数据采集与信号处理控制器",
    "0b0000": "加密控制器",
    "0b0010": "加密控制器（密码学）",
    "0b0020": "加密控制器（网络）",
    "0c0000": "未分类设备",
    "0c8000": "智能卡读卡器控制器",
    "0d0000": "集成的电路卡",
    "0d0100": "集成的电路卡（专用）",
    "0d0200": "集成的电路卡（通用）",
    "0e0000": "芯片组设备",
    "0f0000": "未指定设备",
    "100000": "未指定设备（旧式）",
    "118000": "即插即用声卡",
    "120000": "SD 主机控制器",
    "130000": "非易失性内存 Express 控制器",
    "140000": "非易失性内存 Express 交换",
    "150000": "非易失性内存 Express 转换器",
    "160000": "非易失性内存 Express 控制器（旧式）",
    "168000": "非易失性内存 Express 交换（旧式）",
    "170000": "非易失性内存 Express 转换器（旧式）",
    "180000": "未指定设备（旧式）",
    "188000": "未指定设备（旧式）",
    "190000": "未指定设备（旧式）",
    "198000": "未指定设备（旧式）",
    "1a0000": "未指定设备（旧式）",
    "1a8000": "未指定设备（旧式）",
    "1b0000": "未指定设备（旧式）",
    "1b8000": "未指定设备（旧式）",
    "1c0000": "未指定设备（旧式）",
    "1c8000": "未指定设备（旧式）",
    "1d0000": "未指定设备（旧式）",
    "1d8000": "未指定设备（旧式）",
    "1e0000": "未指定设备（旧式）",
    "1e8000": "未指定设备（旧式）",
    "1f0000": "未指定设备（旧式）",
    "1f8000": "未指定设备（旧式）",
    "200000": "未指定设备（旧式）",
    "208000": "未指定设备（旧式）",
    "210000": "未指定设备（旧式）",
    "218000": "未指定设备（旧式）",
    "220000": "未指定设备（旧式）",
    "228000": "未指定设备（旧式）",
    "230000": "未指定设备（旧式）",
    "238000": "未指定设备（旧式）",
    "240000": "未指定设备（旧式）",
    "248000": "未指定设备（旧式）",
    "250000": "未指定设备（旧式）",
    "258000": "未指定设备（旧式）",
    "260000": "未指定设备（旧式）",
    "268000": "未指定设备（旧式）",
    "270000": "未指定设备（旧式）",
    "278000": "未指定设备（旧式）",
    "280000": "未指定设备（旧式）",
    "288000": "未指定设备（旧式）",
    "290000": "未指定设备（旧式）",
    "298000": "未指定设备（旧式）",
    "2a0000": "未指定设备（旧式）",
    "2a8000": "未指定设备（旧式）",
    "2b0000": "未指定设备（旧式）",
    "2b8000": "未指定设备（旧式）",
    "2c0000": "未指定设备（旧式）",
    "2c8000": "未指定设备（旧式）",
    "2d0000": "未指定设备（旧式）",
    "2d8000": "未指定设备（旧式）",
    "2e0000": "未指定设备（旧式）",
    "2e8000": "未指定设备（旧式）",
    "2f0000": "未指定设备（旧式）",
    "2f8000": "未指定设备（旧式）",
    "300000": "未指定设备（旧式）",
    "308000": "未指定设备（旧式）",
    "310000": "未指定设备（旧式）",
    "318000": "未指定设备（旧式）",
    "320000": "未指定设备（旧式）",
    "328000": "未指定设备（旧式）",
    "330000": "未指定设备（旧式）",
    "338000": "未指定设备（旧式）",
    "340000": "未指定设备（旧式）",
    "348000": "未指定设备（旧式）",
    "350000": "未指定设备（旧式）",
    "358000": "未指定设备（旧式）",
    "360000": "未指定设备（旧式）",
    "368000": "未指定设备（旧式）",
    "370000": "未指定设备（旧式）",
    "378000": "未指定设备（旧式）",
    "380000": "未指定设备（旧式）",
    "388000": "未指定设备（旧式）",
    "390000": "未指定设备（旧式）",
    "398000": "未指定设备（旧式）",
    "3a0000": "未指定设备（旧式）",
    "3a8000": "未指定设备（旧式）",
    "3b0000": "未指定设备（旧式）",
    "3b8000": "未指定设备（旧式）",
    "3c0000": "未指定设备（旧式）",
    "3c8000": "未指定设备（旧式）",
    "3d0000": "未指定设备（旧式）",
    "3d8000": "未指定设备（旧式）",
    "3e0000": "未指定设备（旧式）",
    "3e8000": "未指定设备（旧式）",
    "3f0000": "未指定设备（旧式）",
    "3f8000": "未指定设备（旧式）",
}


def _pci_class_text(class_code: str) -> str:
    """PCI class code 十六进制 → 人类可读。"""
    cc = (class_code or "").strip().lower()
    if not cc:
        return "未知"
    # 取高 16 位匹配
    base = cc[:6]
    return _PCI_CLASS_NAMES.get(base, f"PCI {cc}")


def detect_pci(sysfs_root: str = "/sys/bus/pci/devices") -> list:
    """扫描 PCI 设备（显卡/网卡/声卡/蓝牙控制器）。

    跳过主机桥（class 0x060000）和根复合体——它们是主板芯片组，不是外设。
    """
    devices: list = []
    try:
        entries = sorted(os.listdir(sysfs_root))
    except OSError:
        return devices

    for name in entries:
        base = os.path.join(sysfs_root, name)
        vendor_id = _read(os.path.join(base, "vendor"))
        device_id = _read(os.path.join(base, "device"))
        class_code = _read(os.path.join(base, "class"))
        if not vendor_id or not device_id or not class_code:
            continue
        # 跳过主机桥
        if class_code.strip().lower().startswith("0600"):
            continue
        # 驱动绑定
        driver = ""
        driver_link = os.path.join(base, "driver")
        try:
            driver = os.path.basename(os.readlink(driver_link)) \
                if os.path.islink(driver_link) else ""
        except OSError:
            pass
        devices.append(PciDevice(
            vendor=_read(os.path.join(base, "vendor_name")),
            device=_read(os.path.join(base, "device_name")),
            vendor_id=vendor_id.strip().lower(),
            device_id=device_id.strip().lower(),
            class_code=class_code.strip().lower(),
            driver=driver,
            sysfs_path=base,
        ))
    return devices


def detect_input(sysfs_root: str = "/sys/class/input") -> list:
    """扫描输入设备（键盘/鼠标/手柄/触摸屏）。"""
    devices: list = []
    try:
        entries = sorted(os.listdir(sysfs_root))
    except OSError:
        return devices

    for name in entries:
        if not name.startswith("input"):
            continue
        base = os.path.join(sysfs_root, name)
        dev_name = _read(os.path.join(base, "name"))
        phys = _read(os.path.join(base, "phys"))
        bustype = _read(os.path.join(base, "id", "bustype"))
        vendor = _read(os.path.join(base, "id", "vendor"))
        product = _read(os.path.join(base, "id", "product"))
        # 驱动绑定
        driver = ""
        driver_link = os.path.join(base, "driver")
        try:
            driver = os.path.basename(os.readlink(driver_link)) \
                if os.path.islink(driver_link) else ""
        except OSError:
            pass
        # 跳过虚拟设备（vmmouse, vmmouse 等）
        if "vmmouse" in dev_name.lower() or "vmware" in dev_name.lower():
            continue
        devices.append(InputDevice(
            name=dev_name, phys=phys,
            bustype=bustype.strip().lower(),
            vendor=vendor.strip().lower(),
            product=product.strip().lower(),
            driver=driver,
            sysfs_path=base,
        ))
    return devices


def detect_block(sysfs_root: str = "/sys/block") -> list:
    """扫描块设备（U盘/SD卡/移动硬盘）。

    跳过 loop*（回环设备）和 ram*（内存盘）和 dm-*（device-mapper）。
    """
    devices: list = []
    try:
        entries = sorted(os.listdir(sysfs_root))
    except OSError:
        return devices

    for name in entries:
        if name.startswith(("loop", "ram", "dm-")):
            continue
        base = os.path.join(sysfs_root, name)
        size_str = _read(os.path.join(base, "size"))
        model = _read(os.path.join(base, "device", "model")) \
            or _read(os.path.join(base, "device", "rev"))
        # 驱动绑定
        driver = ""
        driver_link = os.path.join(base, "driver")
        try:
            driver = os.path.basename(os.readlink(driver_link)) \
                if os.path.islink(driver_link) else ""
        except OSError:
            pass
        size_bytes = 0
        try:
            size_bytes = int(size_str) * 512 if size_str else 0
        except ValueError:
            pass
        devices.append(BlockDevice(
            name=name, size_bytes=size_bytes,
            model=model, driver=driver,
            sysfs_path=base,
        ))
    return devices


def detect_net(sysfs_root: str = "/sys/class/net") -> list:
    """扫描网络接口（有线/无线网卡）。

    跳过 lo（回环）和虚拟接口（veth*, docker*, br-*, virbr*）。
    """
    devices: list = []
    try:
        entries = sorted(os.listdir(sysfs_root))
    except OSError:
        return devices

    for name in entries:
        if name == "lo" or name.startswith(("veth", "docker", "br-", "virbr")):
            continue
        base = os.path.join(sysfs_root, name)
        wireless_file = os.path.join(base, "wireless")
        is_wireless = os.path.isdir(wireless_file)
        speed = _read(os.path.join(base, "speed"))
        address = _read(os.path.join(base, "address"))
        # 驱动绑定
        driver = ""
        driver_link = os.path.join(base, "device", "driver")
        try:
            driver = os.path.basename(os.readlink(driver_link)) \
                if os.path.islink(driver_link) else ""
        except OSError:
            pass
        devices.append(NetDevice(
            name=name,
            type="wireless" if is_wireless else "ether",
            driver=driver,
            speed=speed.strip(),
            address=address.strip(),
            sysfs_path=base,
        ))
    return devices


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
def advise(dev: object, device_type: str = "usb") -> PeripheralAdvice:
    """给单个设备生成体检结论（支持 USB/PCI/输入/块设备/网卡）。"""
    # USB 设备走库匹配
    if device_type == "usb" and isinstance(dev, UsbDevice):
        entry = peripheral_db.get(dev.vid_pid)
    else:
        entry = None

    a = PeripheralAdvice(device=dev, device_type=device_type, entry=entry)

    if device_type == "usb":
        # USB 设备：走原有逻辑
        if entry is not None:
            a.risk = "ok"
            a.title = f"{dev.display_name} 已有开源实现"
            if entry.broken:
                a.risk = "medium"
                a.title = f"{dev.display_name} 上游驱动已失效（broken）"
                a.warnings.append("上游已将该匹配标记为 broken：直接使用会失败")
            if entry.unsafe:
                a.warnings.append("需开启实验性/unsafe flag 才能启用")
            for proj in entry.projects:
                hint = peripheral_db.INSTALL_HINTS.get(proj, "")
                a.actions.append(f"{proj}：{hint}" if hint else proj)
            if entry.capabilities:
                a.actions.append("支持能力：" + "、".join(entry.capabilities))
            if entry.generic_id:
                a.warnings.append("通用芯片 ID，需核对序列号确认设备身份")
                if dev.serial:
                    a.actions.append(f"本机序列号：{dev.serial}")
            if entry.note:
                a.warnings.append(entry.note)
            return a

        # 库里没有
        if dev.interface_classes and all(c in NATIVE_CLASSES for c in dev.interface_classes):
            a.risk = "low"
            a.title = f"{dev.display_name} 使用内核原生接口类，无需额外驱动"
            a.actions.append("一般无需处理；若功能异常，先确认内核模块是否加载")
            return a
        if dev.is_vendor_specific_only:
            a.risk = "high"
            a.title = f"{dev.display_name} 为厂商自定义接口，Linux 无通用驱动"
            a.actions.append(f"优先查开源实现：usb-rea lookup {dev.vid_pid}")
            a.actions.append("逆向路径：usb-rea analyze <二进制> 解析厂商协议")
            a.warnings.append("依据：所有接口类的 bInterfaceClass 均为 0xff")
            return a
        a.risk = "medium"
        a.title = f"{dev.display_name} 含厂商自定义接口，Linux 支持情况未知"
        a.actions.append(f"先查开源实现：usb-rea lookup {dev.vid_pid}")
        a.warnings.append(f"依据：接口类为 {dev.class_text}")
        return a

    # ---- 非 USB 设备：按驱动状态判定 ----
    if device_type == "pci":
        if dev.driver:
            a.risk = "low"
            a.title = f"{dev.display_name} 内核驱动已加载（{dev.driver}）"
            a.actions.append("一般无需处理；功能异常时检查驱动参数")
        else:
            a.risk = "medium"
            a.title = f"{dev.display_name} 未绑定内核驱动"
            a.actions.append(f"lspci -nn -s {dev.sysfs_path.split('/')[-1]} 查看设备 ID")
            a.actions.append("modprobe 对应驱动或安装厂商闭源驱动")
            a.warnings.append(f"PCI class: {dev.class_text}")
        return a

    if device_type == "input":
        if dev.driver:
            a.risk = "low"
            a.title = f"{dev.display_name} 内核驱动已加载（{dev.driver}）"
        else:
            a.risk = "medium"
            a.title = f"{dev.display_name} 未绑定内核驱动"
            a.actions.append("检查 evdev / uinput 模块是否加载")
        return a

    if device_type == "block":
        a.risk = "low"
        a.title = f"{dev.display_name} 块设备已识别（{dev.size_human}）"
        if dev.driver:
            a.title += f"，驱动 {dev.driver}"
        return a

    if device_type == "net":
        if dev.driver:
            a.risk = "low"
            a.title = f"{dev.display_name}（{dev.class_text}）驱动已加载（{dev.driver}）"
            if dev.speed:
                a.title += f"，{dev.speed} Mbps"
        else:
            a.risk = "medium"
            a.title = f"{dev.display_name}（{dev.class_text}）未绑定内核驱动"
            a.actions.append("检查固件包是否安装（linux-firmware）")
        return a

    # 未知类型
    a.risk = "low"
    a.title = f"{dev.display_name} 已识别"
    return a


def scan(sysfs_root: str = "/sys") -> list:
    """扫描并体检全部外设（USB + PCI + 输入 + 块设备 + 网卡）。

    sysfs_root: sysfs 根目录，默认 /sys。测试时传合成根目录。
    返回结论列表（按风险从高到低排序）。
    """
    result = []
    # USB
    for d in detect_usb(f"{sysfs_root}/bus/usb/devices"):
        result.append(advise(d, "usb"))
    # PCI
    for d in detect_pci(f"{sysfs_root}/bus/pci/devices"):
        result.append(advise(d, "pci"))
    # 输入设备
    for d in detect_input(f"{sysfs_root}/class/input"):
        result.append(advise(d, "input"))
    # 块设备
    for d in detect_block(f"{sysfs_root}/block"):
        result.append(advise(d, "block"))
    # 网卡
    for d in detect_net(f"{sysfs_root}/class/net"):
        result.append(advise(d, "net"))
    order = {"high": 0, "medium": 1, "ok": 2, "low": 3}
    result.sort(key=lambda a: (order.get(a.risk, 9), a.device_type, a.status_text))
    return result


def summary(advices: list) -> dict:
    """汇总体检结论，供 GUI 顶部状态条与文档使用。"""
    counts = {"ok": 0, "low": 0, "medium": 0, "high": 0}
    type_counts = {"usb": 0, "pci": 0, "input": 0, "block": 0, "net": 0}
    for a in advices:
        counts[a.risk] = counts.get(a.risk, 0) + 1
        type_counts[a.device_type] = type_counts.get(a.device_type, 0) + 1
    return {
        "total": len(advices),
        "counts": counts,
        "needs_action": sum(1 for a in advices if a.risk in ("high", "medium")),
        "has_driver": counts.get("ok", 0),
        "type_counts": type_counts,
    }


def format_report(advices: list) -> str:
    """生成纯文本体检报告（CLI / 日志用）。"""
    if not advices:
        return "未检测到外设。"

    lines = ["=" * 62, "YuchenOS 外设兼容性体检报告", "=" * 62, ""]
    s = summary(advices)
    lines.append(f"检测到 {s['total']} 个设备："
                 f"USB {s['type_counts'].get('usb', 0)}，"
                 f"PCI {s['type_counts'].get('pci', 0)}，"
                 f"输入 {s['type_counts'].get('input', 0)}，"
                 f"块设备 {s['type_counts'].get('block', 0)}，"
                 f"网卡 {s['type_counts'].get('net', 0)}")
    lines.append(f"已有开源驱动 {s['has_driver']}，内核已支持 {s['counts']['low']}，"
                 f"需自行处理 {s['needs_action']}")
    lines.append("")

    icons = {"ok": "[OK]", "low": "[--]", "medium": "[!!]", "high": "[XX]"}
    type_icons = {"usb": "USB", "pci": "PCI", "input": "IN ", "block": "BLK", "net": "NET"}
    for a in advices:
        icon = icons.get(a.risk, "[??]")
        ticon = type_icons.get(a.device_type, "?? ")
        lines.append(f"{icon} [{ticon}] {a.device.display_name}")
        if a.device_type == "usb":
            lines.append(f"      VID:PID {a.device.vid_pid}   接口类 {a.device.class_text}")
        elif a.device_type == "pci":
            lines.append(f"      {a.device.class_text}   驱动: {a.device.driver or '无'}")
        elif a.device_type == "input":
            lines.append(f"      {a.device.class_text}   驱动: {a.device.driver or '无'}")
        elif a.device_type == "block":
            lines.append(f"      {a.device.size_human}   驱动: {a.device.driver or '无'}")
        elif a.device_type == "net":
            lines.append(f"      {a.device.class_text}   驱动: {a.device.driver or '无'}")
        lines.append(f"      {a.title}")
        for act in a.actions:
            lines.append(f"      → {act}")
        for w in a.warnings:
            lines.append(f"      ! {w}")
        lines.append("")
    return "\n".join(lines)
