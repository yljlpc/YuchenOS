#!/usr/bin/env python3
"""
core/peripheral_db.py — 外设协议设备库（离线内置）
=================================================================

背景
----
很多外设（水冷副屏、RGB 控制器、客制化鼠标、桌面小屏）厂商只提供
Windows 客户端，Linux 下往往没有现成驱动。这类问题的通用解法是
「抓包逆向 + 生成用户态驱动」（见 docs/外设协议逆向指南.md），
但在动手逆向之前，**先查表**能省掉大量重复劳动。

数据来源
--------
VID:PID 数据取自开源社区的已知设备表（usb-rea 的 known-devices.md，
MIT 许可），对应实现项目为：

  - liquidctl            https://github.com/liquidctl/liquidctl
  - OpenRGB              https://github.com/CalcProgrammer1/OpenRGB
  - rivalcfg             https://github.com/flozz/rivalcfg
  - turing-smart-screen-python
                          https://github.com/mathoudebine/turing-smart-screen-python
  - linux-thermalright-lcd-control
                          https://github.com/rejeb/linux-thermalright-lcd-control

重要判读原则（务必遵守，勿简化）
--------------------------------
1. **VID:PID 相同 ≠ 协议相同**。同一 ID 可能被多个品牌复用
   （典型：2433:b200 被 Asetek 690LC 的 EVGA / NZXT 多品牌共用）。
2. **通用芯片 ID 尤其危险**：Winbond/Nuvoton（0416:*）、WCH 串口桥
   （1a86:*）、Linux gadget（0525:a4a7 / 1d6b:0106 / 1d6b:0121），
   同 ID 下可能是完全无关的设备。本库对这些条目标记 `generic_id=True`，
   提示必须再核对序列号 / 硬件修订版。
3. 部分条目在上游被标记为 **broken**（协议已变更，驱动会失败）。
4. 部分条目需要 **unsafe / 实验性 flag** 才能启用。
5. 匹配结果只是**线索**，最终以实际协议握手结果为准。

本库为**精选高频条目**，非全量。完整表见 usb-rea known-devices.md。
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class PeripheralEntry:
    """一条设备库记录。"""

    vid_pid: str                # 小写 "vvvv:pppp"
    vendor: str                 # 厂商
    product: str                # 产品/型号
    projects: tuple = ()        # 已有开源实现项目名
    packages: tuple = ()        # 可直接安装的包（Debian/Ubuntu 或 pip）
    capabilities: tuple = ()    # 支持的能力：fan / rgb / lcd / dpi / polling / psu ...
    note: str = ""              # 限制与注意事项
    generic_id: bool = False    # True = 通用芯片 ID，需进一步确认设备身份
    broken: bool = False        # True = 上游标记为 broken，驱动会失败
    unsafe: bool = False        # True = 需要实验性/unsafe flag 才能启用


# ---------------------------------------------------------------------------
# 安装方式说明（GUI 展示用）
# ---------------------------------------------------------------------------
INSTALL_HINTS = {
    "liquidctl": "apt install liquidctl",
    "rivalcfg": "pip install rivalcfg",
    "turing-smart-screen-python": "pip install turing-smart-screen-python",
    "linux-thermalright-lcd-control": "见 GitHub 仓库（pip install thermalright-lcd-control）",
    "OpenRGB": "OpenRGB 无 Debian 官方包，需 AppImage 或自行编译",
    "usb-rea": "pip install usb-rea（逆向工具链，非驱动）",
}


def _e(vid_pid: str, vendor: str, product: str, projects: tuple, packages: tuple,
       capabilities: tuple,
       note: str = "", generic_id: bool = False, broken: bool = False,
       unsafe: bool = False) -> PeripheralEntry:
    """构造一条记录（下划线式参数，保持表格可读）。"""
    return PeripheralEntry(
        vid_pid=vid_pid.lower(),
        vendor=vendor,
        product=product,
        projects=tuple(projects),
        packages=tuple(packages),
        capabilities=tuple(capabilities),
        note=note,
        generic_id=generic_id,
        broken=broken,
        unsafe=unsafe,
    )


# ---------------------------------------------------------------------------
# 设备库主体
# ---------------------------------------------------------------------------
_ENTRIES: list = [
    # ===== Corsair 水冷 / 控制器 / 电源（Win-only 最典型的一类）=====
    _e("1b1c:0c12", "Corsair", "Hydro H150i Pro", ("liquidctl",),
       ("liquidctl",), ("fan", "rgb"), "水泵/风扇转速与灯光"),
    _e("1b1c:0c13", "Corsair", "Hydro H115i Pro", ("liquidctl",),
       ("liquidctl",), ("fan", "rgb"), ""),
    _e("1b1c:0c17", "Corsair", "Hydro H115i Platinum", ("liquidctl", "OpenRGB"),
       ("liquidctl",), ("fan", "rgb"), ""),
    _e("1b1c:0c18", "Corsair", "Hydro H100i Platinum", ("liquidctl", "OpenRGB"),
       ("liquidctl",), ("fan", "rgb"), "已由 usb-rea 案例恢复 CRC8 与序列计数器"),
    _e("1b1c:0c19", "Corsair", "Hydro H100i Platinum SE", ("liquidctl", "OpenRGB"),
       ("liquidctl",), ("fan", "rgb"), ""),
    _e("1b1c:0c1a", "Corsair", "Lighting Node Core", ("liquidctl", "OpenRGB"),
       ("liquidctl",), ("rgb",), ""),
    _e("1b1c:0c20", "Corsair", "Hydro H100i Pro XT", ("liquidctl", "OpenRGB"),
       ("liquidctl",), ("fan", "rgb"), ""),
    _e("1b1c:0c21", "Corsair", "Hydro H115i Pro XT", ("liquidctl", "OpenRGB"),
       ("liquidctl",), ("fan", "rgb"), ""),
    _e("1b1c:0c22", "Corsair", "Hydro H150i Pro XT", ("liquidctl", "OpenRGB"),
       ("liquidctl",), ("fan", "rgb"), ""),
    _e("1b1c:0c2d", "Corsair", "Hydro H100i Pro XT V2", ("liquidctl", "OpenRGB"),
       ("liquidctl",), ("fan", "rgb"), ""),
    _e("1b1c:0c35", "Corsair", "iCUE H100i Elite RGB", ("liquidctl",),
       ("liquidctl",), ("fan", "rgb"), ""),
    _e("1b1c:0c36", "Corsair", "iCUE H115i Elite RGB", ("liquidctl",),
       ("liquidctl",), ("fan", "rgb"), ""),
    _e("1b1c:0c37", "Corsair", "iCUE H150i Elite RGB", ("liquidctl",),
       ("liquidctl",), ("fan", "rgb"), ""),
    _e("1b1c:0c40", "Corsair", "iCUE H100i Elite RGB (White)", ("liquidctl",),
       ("liquidctl",), ("fan", "rgb"), ""),
    _e("1b1c:0c41", "Corsair", "iCUE H150i Elite RGB (White)", ("liquidctl",),
       ("liquidctl",), ("fan", "rgb"), ""),
    _e("1b1c:0c0b", "Corsair", "Lighting Node Pro", ("liquidctl", "OpenRGB"),
       ("liquidctl",), ("rgb",), ""),
    _e("1b1c:0c10", "Corsair", "Commander Pro", ("liquidctl", "OpenRGB"),
       ("liquidctl",), ("rgb", "fan"), ""),
    _e("1b1c:0c1c", "Corsair", "Commander Core", ("liquidctl",),
       ("liquidctl",), ("rgb",), "上游标记 broken：驱动会失败", broken=True),
    _e("1b1c:0c2a", "Corsair", "Commander Core XT", ("liquidctl",),
       ("liquidctl",), ("rgb",), "上游标记 broken：驱动会失败", broken=True),
    _e("1b1c:0c32", "Corsair", "Commander ST", ("liquidctl",),
       ("liquidctl",), ("rgb",), "上游标记 broken：驱动会失败", broken=True),
    _e("1b1c:1c05", "Corsair", "HX750i", ("liquidctl",), ("liquidctl",), ("psu",), ""),
    _e("1b1c:1c07", "Corsair", "HX1000i", ("liquidctl",), ("liquidctl",), ("psu",), ""),
    _e("1b1c:1c1f", "Corsair", "HX1500i", ("liquidctl",), ("liquidctl",), ("psu",), ""),
    _e("1b1c:1d00", "Corsair", "Obsidian 1000D", ("liquidctl", "OpenRGB"),
       ("liquidctl",), ("psu", "rgb"), ""),
    _e("1b1c:1d04", "Corsair", "SPEC OMEGA RGB", ("liquidctl", "OpenRGB"),
       ("liquidctl",), ("rgb",), ""),
    _e("1b1c:0c1e", "Corsair", "LS100", ("OpenRGB",), (), ("rgb",),
       "仅 RGB 灯光，无 Debian 包"),
    _e("1b1c:0c23", "Corsair", "LT100", ("OpenRGB",), (), ("rgb",),
       "仅 RGB 灯光，无 Debian 包"),

    # ===== NZXT 水冷 / RGB 控制器 =====
    _e("1e71:170e", "NZXT", "Kraken X (X42/X52/X62/X72)", ("liquidctl", "OpenRGB"),
       ("liquidctl",), ("fan", "rgb"), "usb-rea 已逐字节还原风扇占空比指令"),
    _e("1e71:2007", "NZXT", "Kraken X (X53/X63/X73)", ("liquidctl",),
       ("liquidctl",), ("fan", "rgb"), ""),
    _e("1e71:3008", "NZXT", "Kraken Z (Z53/Z63/Z73)", ("liquidctl",),
       ("liquidctl",), ("fan", "rgb", "lcd"), "含 320×320 LCD"),
    _e("1e71:300e", "NZXT", "Kraken 2023", ("liquidctl",),
       ("liquidctl",), ("fan", "rgb"), ""),
    _e("1e71:3012", "NZXT", "Kraken 2024 Elite RGB", ("liquidctl", "OpenRGB"),
       ("liquidctl",), ("fan", "rgb"), ""),
    _e("1e71:3014", "NZXT", "Kraken 2024 Plus", ("liquidctl",),
       ("liquidctl",), ("fan", "rgb"), ""),
    _e("1e71:300c", "NZXT", "Kraken 2023 Elite", ("liquidctl",),
       ("liquidctl",), ("fan", "rgb"), "上游标记 broken：驱动会失败", broken=True),
    _e("1e71:1711", "NZXT", "Grid+ V3", ("liquidctl",), ("liquidctl",), ("rgb",), ""),
    _e("1e71:1714", "NZXT", "Smart Device (V1)", ("liquidctl",),
       ("liquidctl",), ("rgb",), ""),
    _e("1e71:1715", "NZXT", "Kraken M22", ("liquidctl", "OpenRGB"),
       ("liquidctl",), ("fan", "rgb"), ""),
    _e("1e71:2005", "NZXT", "主板 RGB 设备", ("OpenRGB",), (), ("rgb",), ""),
    _e("1e71:2009", "NZXT", "RGB & Fan Controller", ("liquidctl", "OpenRGB"),
       ("liquidctl",), ("rgb", "fan"), ""),
    _e("1e71:2012", "NZXT", "2023 RGB Controller", ("liquidctl", "OpenRGB"),
       ("liquidctl",), ("rgb",), ""),
    _e("1e71:2022", "NZXT", "Control Hub", ("liquidctl", "OpenRGB"),
       ("liquidctl",), ("rgb",), ""),
    _e("2433:b200", "Asetek", "Asetek 690LC (EVGA/NZXT 等多品牌复用)",
       ("liquidctl",), ("liquidctl",), ("fan", "rgb"),
       "同一 ID 被多个品牌复用，需按实际水冷品牌选驱动", generic_id=True),

    # ===== ASUS 冷头 / 屏 =====
    _e("0b05:1988", "ASUS", "Ryujin II 360", ("liquidctl",),
       ("liquidctl",), ("fan", "rgb"), ""),
    _e("0b05:1aa2", "ASUS", "Ryujin III 360", ("liquidctl",),
       ("liquidctl",), ("fan", "rgb"), ""),
    _e("0b05:1bcb", "ASUS", "Ryujin III Extreme", ("liquidctl",),
       ("liquidctl",), ("fan", "rgb"), ""),
    _e("0b05:1c7b", "ASUS", "TUF Gaming LC III LCD", ("usb-rea",),
       (), ("lcd",),
       "仅有 usb-rea 案例研究（亮度指令 + JPEG 流），非完整驱动"),

    # ===== Aquacomputer / MSI / Gigabyte / Lian Li =====
    _e("0c70:f00e", "Aquacomputer", "D5 Next", ("liquidctl",),
       ("liquidctl",), ("fan", "rgb"), ""),
    _e("0c70:f011", "Aquacomputer", "Octo", ("liquidctl",),
       ("liquidctl",), ("fan", "rgb"), ""),
    _e("0c70:f00a", "Aquacomputer", "Farbwerk", ("liquidctl",),
       ("liquidctl",), ("rgb",), ""),
    _e("0db0:b130", "MSI", "MPG Coreliquid K360", ("liquidctl",),
       ("liquidctl",), ("fan", "rgb"), ""),
    _e("0db0:ca00", "MSI", "MPG Coreliquid", ("liquidctl",),
       ("liquidctl",), ("fan", "rgb"),
       "需 experimental_coreliquid_cooler unsafe flag", unsafe=True),
    _e("0db0:ca02", "MSI", "MPG Coreliquid", ("liquidctl",),
       ("liquidctl",), ("fan", "rgb"),
       "需 experimental_coreliquid_cooler unsafe flag", unsafe=True),
    _e("048d:5702", "Gigabyte", "RGB Fusion 2.0 5702", ("liquidctl", "OpenRGB"),
       ("liquidctl",), ("rgb",), ""),
    _e("048d:8297", "Gigabyte", "RGB Fusion 2.0 8297", ("liquidctl", "OpenRGB"),
       ("liquidctl",), ("rgb",), ""),
    _e("048d:5711", "Gigabyte", "RGB Fusion 2 USB", ("OpenRGB",), (), ("rgb",), ""),
    _e("048d:8950", "Gigabyte", "RGB Fusion 2 USB", ("OpenRGB",), (), ("rgb",), ""),
    _e("0414:a100", "Gigabyte", "RGB Fusion 2 USB", ("OpenRGB",), (), ("rgb",), ""),
    _e("0cf2:a101", "Lian Li", "Uni AL", ("liquidctl",),
       ("liquidctl",), ("rgb",), ""),
    _e("0cf2:a103", "Lian Li", "Uni SL V2", ("liquidctl",),
       ("liquidctl",), ("rgb",), ""),
    _e("0416:7395", "Lian Li", "GA II LCD", ("liquidctl",),
       ("liquidctl",), ("lcd", "rgb"), ""),

    # ===== SteelSeries 鼠标（客制化键盘/鼠标高频）=====
    _e("1038:1702", "SteelSeries", "Rival 100", ("rivalcfg",),
       ("rivalcfg",), ("dpi", "polling", "rgb"),
       "usb-rea 已恢复 DPI/polling 查表"),
    _e("1038:170e", "SteelSeries", "Rival 500", ("rivalcfg",),
       ("rivalcfg",), ("dpi", "polling", "rgb"), ""),
    _e("1038:1384", "SteelSeries", "Rival", ("rivalcfg",),
       ("rivalcfg",), ("dpi", "polling", "rgb"), ""),
    _e("1038:1726", "SteelSeries", "Rival 650 无线", ("rivalcfg",),
       ("rivalcfg",), ("dpi", "polling", "rgb"), "仅 2.4G 模式支持，无线接收器另计"),
    _e("1038:1816", "SteelSeries", "Rival 106", ("rivalcfg",),
       ("rivalcfg",), ("dpi", "polling", "rgb"), ""),
    _e("1038:1862", "SteelSeries", "Aerox 3 无线", ("rivalcfg",),
       ("rivalcfg",), ("dpi", "polling", "rgb"), ""),
    _e("1038:1850", "SteelSeries", "Aerox 5", ("rivalcfg",),
       ("rivalcfg",), ("dpi", "polling", "rgb"), ""),
    _e("1038:1700", "SteelSeries", "Rival 700", ("rivalcfg",),
       ("rivalcfg",), ("dpi", "polling", "rgb"), ""),
    _e("1038:1730", "SteelSeries", "Rival 710", ("rivalcfg",),
       ("rivalcfg",), ("dpi", "polling", "rgb"), ""),

    # ===== Turing / WeAct 桌面小屏 =====
    _e("1a86:5722", "WCH 通用", "Turing Smart Screen 3.5\"", ("turing-smart-screen-python",),
       ("turing-smart-screen-python",), ("lcd",),
       "通用 WCH 串口桥 ID，须用序列号区分 rev A/B（USB35INCHIPSV2 / 2017-2-25）",
       generic_id=True),
    _e("1a86:ca21", "WCH 通用", "Turing 7\" 屏 (rev C)", ("turing-smart-screen-python",),
       ("turing-smart-screen-python",), ("lcd",),
       "通用 ID，需核对序列号 USB7INCH / CT21INCH / CT88INCH", generic_id=True),
    _e("1a86:fe0c", "WeAct Studio", "USB display", ("turing-smart-screen-python",),
       ("turing-smart-screen-python",), ("lcd",),
       "按序列号区分 WeAct A/B（AB... / AD...）", generic_id=True),
    _e("1cbe:0028", "Turing", "2.8\" 圆屏", ("turing-smart-screen-python",),
       ("turing-smart-screen-python",), ("lcd",), "原生 USB 协议"),
    _e("1cbe:0046", "Turing", "4.6\" 屏", ("turing-smart-screen-python",),
       ("turing-smart-screen-python",), ("lcd",), "原生 USB 协议"),
    _e("1cbe:0080", "Turing", "8.0\" 屏", ("turing-smart-screen-python",),
       ("turing-smart-screen-python",), ("lcd",), "原生 USB 协议"),
    _e("1cbe:0092", "Turing", "9.2\" 屏", ("turing-smart-screen-python",),
       ("turing-smart-screen-python",), ("lcd",), "原生 USB 协议"),
    _e("1cbe:0123", "Turing", "12.3\" 屏", ("turing-smart-screen-python",),
       ("turing-smart-screen-python",), ("lcd",), "原生 USB 协议"),
    _e("454d:4e41", "Turing 兼容", "LCD (rev D)", ("turing-smart-screen-python",),
       ("turing-smart-screen-python",), ("lcd",), ""),

    # ===== Thermalright LCD =====
    _e("0402:3922", "Thermalright", "Frozen Warframe LCD 320×320",
       ("linux-thermalright-lcd-control",),
       ("linux-thermalright-lcd-control",), ("lcd",), ""),
    _e("0416:5408", "Thermalright", "LCD (LY)", ("linux-thermalright-lcd-control",),
       ("linux-thermalright-lcd-control",), ("lcd",), ""),
    _e("0416:5409", "Thermalright", "LCD (LY)", ("linux-thermalright-lcd-control",),
       ("linux-thermalright-lcd-control",), ("lcd",), ""),
    _e("87ad:70db", "Thermalright", "ChiZhu LCD 320/480/640",
       ("linux-thermalright-lcd-control",),
       ("linux-thermalright-lcd-control",), ("lcd",), ""),
    _e("0416:5302", "Winbond/Nuvoton 通用", "ChiZhu LCD 320×240 (HID)",
       ("linux-thermalright-lcd-control",),
       ("linux-thermalright-lcd-control",), ("lcd",),
       "通用芯片 ID，其他产品也使用", generic_id=True),
    _e("0416:5406", "Winbond/Nuvoton 通用", "Winbond LCD (SCSI)",
       ("linux-thermalright-lcd-control",),
       ("linux-thermalright-lcd-control",), ("lcd",),
       "通用芯片 ID，其他产品也使用", generic_id=True),
    _e("0416:8001", "Winbond/Nuvoton 通用", "LED Controller",
       ("linux-thermalright-lcd-control",),
       ("linux-thermalright-lcd-control",), ("rgb", "lcd"),
       "通用芯片 ID，需 HID handshake 确认样式", generic_id=True),
    _e("0418:5304", "Thermalright/ALi", "LCD 480×480 (HID type 3)",
       ("linux-thermalright-lcd-control",),
       ("linux-thermalright-lcd-control",), ("lcd",),
       "通用 ALi ID，靠 F5 前缀 handshake 识别", generic_id=True),
    _e("87cd:70db", "Thermalright", "LCD (SCSI)", ("linux-thermalright-lcd-control",),
       ("linux-thermalright-lcd-control",), ("lcd",), ""),

    # ===== Cooler Master / Thermaltake RGB 集线器 =====
    _e("2516:0173", "Cooler Master", "ARGB Gen 2 A1", ("OpenRGB",),
       (), ("rgb",), "OpenRGB 无 Debian 官方包"),
    _e("2516:01c9", "Cooler Master", "ARGB Gen 2 A1 V2", ("OpenRGB",),
       (), ("rgb",), "OpenRGB 无 Debian 官方包"),
    _e("2516:01cb", "Cooler Master", "ARGB Gen 2 A1 Mini", ("OpenRGB",),
       (), ("rgb",), "OpenRGB 无 Debian 官方包"),
    _e("264a:1fa5", "Thermaltake", "Riing", ("OpenRGB",), (), ("rgb",),
       "OpenRGB 无 Debian 官方包"),
    _e("264a:2135", "Thermaltake", "Riing Trio", ("OpenRGB",), (), ("rgb",),
       "OpenRGB 无 Debian 官方包"),
    _e("264a:2260", "Thermaltake", "Riing Quad", ("OpenRGB",), (), ("rgb",),
       "OpenRGB 无 Debian 官方包"),
]


# vid_pid -> PeripheralEntry
DATABASE: dict = {e.vid_pid: e for e in _ENTRIES}


def get(vid_pid: str) -> PeripheralEntry | None:
    """按 "vvvv:pppp" 查库。大小写不敏感，未命中返回 None。"""
    if not vid_pid:
        return None
    return DATABASE.get(vid_pid.strip().lower())


def stats() -> dict:
    """库统计，用于自检与展示。"""
    total = len(DATABASE)
    generic = sum(1 for e in _ENTRIES if e.generic_id)
    broken = sum(1 for e in _ENTRIES if e.broken)
    unsafe = sum(1 for e in _ENTRIES if e.unsafe)
    projects = sorted({p for e in _ENTRIES for p in e.projects})
    return {
        "total": total,
        "generic_id": generic,
        "broken": broken,
        "unsafe": unsafe,
        "projects": projects,
    }
