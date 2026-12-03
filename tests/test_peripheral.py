#!/usr/bin/env python3
"""
tests/test_peripheral.py — 外设兼容性体检自测
=================================================================
用**合成 sysfs 树**驱动，不依赖真实硬件，保证 CI 与任何环境结果一致。

运行： python3 tests/test_peripheral.py
"""

from __future__ import annotations

import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core import peripheral, peripheral_db, wizard


def _mk_device(root, name, vid, pid, product="", manufacturer="",
               serial="", interfaces=None):
    """在合成 sysfs 里造一个设备。interfaces = [(ifname, class_hex), ...]"""
    base = os.path.join(root, name)
    os.makedirs(base, exist_ok=True)
    for fname, val in (("idVendor", vid), ("idProduct", pid),
                       ("product", product), ("manufacturer", manufacturer),
                       ("serial", serial)):
        if val:
            with open(os.path.join(base, fname), "w", encoding="utf-8") as f:
                f.write(val)
    for ifname, cls in (interfaces or []):
        ifdir = os.path.join(base, ifname)
        os.makedirs(ifdir, exist_ok=True)
        with open(os.path.join(ifdir, "bInterfaceClass"), "w", encoding="utf-8") as f:
            f.write(cls)
    return base


def _build_fake_sysfs(root):
    """构造覆盖各种情形的合成 sysfs 树（含 bus/usb/devices 子目录）。"""
    usb_root = os.path.join(root, "bus", "usb", "devices")
    os.makedirs(usb_root, exist_ok=True)
    # 1) 库中有条目 + vendor-specific 接口 → risk=ok
    _mk_device(usb_root, "1-2", "0b05", "1988", "Ryujin II 360", "ASUS",
               "SN-AAA", [("1-2:1.0", "ff")])
    # 2) HID 鼠标，未收录 → 库无 → 内核原生 → risk=low
    _mk_device(usb_root, "1-3", "046d", "c077", "USB Optical Mouse", "Logitech",
               "", [("1-3:1.0", "03")])
    # 3) vendor-specific 未收录 → risk=high
    _mk_device(usb_root, "1-4", "dead", "beef", "Mystery Hub Controller",
               "Acme", "", [("1-4:1.0", "ff"), ("1-4:1.1", "ff")])
    # 4) 混合类（CDC + vendor）未收录 → risk=medium
    _mk_device(usb_root, "1-5", "cafe", "0001", "Composite Thing", "Foo",
               "", [("1-5:1.0", "02"), ("1-5:1.1", "ff")])
    # 5) Linux gadget（1d6b）→ 必须被过滤掉
    _mk_device(usb_root, "2-1", "1d6b", "0002", "xHCI Host Controller",
               "Linux 7.0.0", "", [("2-1:1.0", "09")])
    # 6) 纯接口目录（无 idVendor）→ 必须被跳过
    ifdir = os.path.join(usb_root, "1-6:1.0")
    os.makedirs(ifdir, exist_ok=True)
    with open(os.path.join(ifdir, "bInterfaceClass"), "w", encoding="utf-8") as f:
        f.write("03")
    # 7) 通用芯片 ID，库中有条目且标记 generic_id → risk=ok 但带警告
    _mk_device(usb_root, "1-7", "1a86", "5722", "USB-Serial CH340", "QinHeng",
               "USB35INCHIPSV2", [("1-7:1.0", "ff")])


# ---------------------------------------------------------------------------
def db_lookup() -> None:
    """设备库查询与元数据。"""
    e = peripheral_db.get("1e71:170e")
    assert e is not None, "NZXT Kraken X 应在库中"
    assert "liquidctl" in e.projects, "Kraken X 应由 liquidctl 支持"
    assert e.vendor == "NZXT"

    # 大小写不敏感
    assert peripheral_db.get("1E71:170E") is e, "查库应大小写不敏感"

    # 未命中
    assert peripheral_db.get("ffff:ffff") is None, "未收录设备应返回 None"
    assert peripheral_db.get("") is None

    # broken / unsafe / generic 标记
    assert peripheral_db.get("1b1c:0c1c").broken is True, "Commander Core 应标记 broken"
    assert peripheral_db.get("0db0:ca00").unsafe is True, "MSI Coreliquid 应标记 unsafe"
    assert peripheral_db.get("1a86:5722").generic_id is True, "WCH 通用 ID 应标记 generic"

    s = peripheral_db.stats()
    assert s["total"] > 50, f"库条目过少：{s['total']}"
    assert "liquidctl" in s["projects"], "库应覆盖 liquidctl"
    print(f"[1] ✓ 设备库 {s['total']} 条，generic={s['generic_id']} "
          f"broken={s['broken']} unsafe={s['unsafe']}")


def detect_fake() -> None:
    """合成 sysfs 上的探测：过滤规则必须正确。"""
    with tempfile.TemporaryDirectory() as root:
        _build_fake_sysfs(root)
        usb_root = os.path.join(root, "bus", "usb", "devices")
        devs = peripheral.detect_usb(usb_root)
        keys = sorted(d.vid_pid for d in devs)

        assert "1d6b:0002" not in keys, "Linux gadget(1d6b) 必须被过滤"
        assert len(devs) == 5, f"应探测到 5 个设备，实际 {len(devs)}: {keys}"
        assert all(":" not in d.bus_num for d in devs), "接口目录不应被当作设备"

        # 厂商/产品/序列号读取
        d = next(x for x in devs if x.vid_pid == "0b05:1988")
        assert d.manufacturer == "ASUS", f"厂商读取失败: {d.manufacturer}"
        assert d.product == "Ryujin II 360", f"产品读取失败: {d.product}"
        assert d.serial == "SN-AAA", f"序列号读取失败: {d.serial}"
        assert d.interface_classes == [0xff], f"接口类读取失败: {d.interface_classes}"
        assert d.display_name == "ASUS Ryujin II 360"
        assert d.class_text == "厂商自定义"
        print(f"[2] ✓ sysfs 探测 {len(devs)} 个设备，gadget/接口目录过滤正确")


def advise_rules() -> None:
    """判级规则：库命中 / 内核原生 / 厂商自定义 / 混合类。"""
    with tempfile.TemporaryDirectory() as root:
        _build_fake_sysfs(root)
        advices = peripheral.scan(root)
        by = {a.device.vid_pid: a for a in advices}

        # 库命中 → ok
        a = by["0b05:1988"]
        assert a.risk == "ok", f"库命中应为 ok，实际 {a.risk}"
        assert any("liquidctl" in x for x in a.actions), "应给出 liquidctl 安装建议"
        assert any("apt install liquidctl" in x for x in a.actions), \
            "应给出可直接执行的安装命令"

        # HID 未收录 → low
        a = by["046d:c077"]
        assert a.risk == "low", f"HID 应判 low，实际 {a.risk}"
        assert not a.needs_action, "low 不应标记为需处理"

        # vendor-specific 未收录 → high
        a = by["dead:beef"]
        assert a.risk == "high", f"厂商自定义应判 high，实际 {a.risk}"
        assert a.needs_action
        assert any("lookup" in x for x in a.actions), "应提示查开源实现"
        assert any("逆向" in x for x in a.actions), "应提示逆向路径"
        assert a.warnings, "high 必须说明判断依据"

        # 混合类未收录 → medium
        a = by["cafe:0001"]
        assert a.risk == "medium", f"混合类应判 medium，实际 {a.risk}"

        # 通用 ID 命中库 → ok 但必须带「需确认」警告
        a = by["1a86:5722"]
        assert a.risk == "ok", f"通用 ID 命中库仍为 ok，实际 {a.risk}"
        assert any("通用芯片 ID" in w for w in a.warnings), \
            "通用 ID 必须警告需核对序列号"
        assert any("USB35INCHIPSV2" in x for x in a.actions), \
            "应回显本机序列号以便区分"

        # 排序：高风险在前
        risks = [a.risk for a in advices]
        assert risks[0] in ("high", "medium"), f"高风险应排前，实际 {risks}"
        print(f"[3] ✓ 判级规则全部正确：{[a.risk for a in advices]}")


def summary_and_report() -> None:
    """汇总与文本报告。"""
    with tempfile.TemporaryDirectory() as root:
        _build_fake_sysfs(root)
        advices = peripheral.scan(root)
        s = peripheral.summary(advices)
        assert s["total"] == 5
        assert s["counts"]["ok"] == 2, f"ok 计数错：{s}"
        assert s["counts"]["low"] == 1
        assert s["counts"]["high"] == 1
        assert s["counts"]["medium"] == 1
        assert s["needs_action"] == 2, "high+medium 才算需处理"

        rep = peripheral.format_report(advices)
        assert "外设兼容性体检报告" in rep
        assert "ASUS Ryujin II 360" in rep
        assert "apt install liquidctl" in rep
        print("[4] ✓ 汇总统计与文本报告正确")


def wizard_integration() -> None:
    """向导集成：PERIPHERAL 阶段存在，扫描结果可缓存并汇总。"""
    assert "PERIPHERAL" in wizard.STAGES, "状态机应含 PERIPHERAL 阶段"
    idx_p = wizard.STAGES.index("PERIPHERAL")
    idx_a = wizard.STAGES.index("ADVANCED")
    idx_i = wizard.STAGES.index("INSTALL")
    assert idx_a < idx_p < idx_i, "PERIPHERAL 应在 ADVANCED 与 INSTALL 之间"

    w = wizard.Wizard(target_disk="", allow_write=False)
    advices = w.scan_peripherals()
    assert isinstance(advices, list), "扫描应返回列表"
    # 二次调用应命中缓存（同一对象）
    assert w.scan_peripherals() is advices, "扫描结果应缓存"

    s = w.peripheral_summary()
    assert "total" in s and "counts" in s
    print(f"[5] ✓ 向导集成正确：PERIPHERAL 位于阶段 {idx_p}，"
          f"体检到 {s['total']} 个设备")

    # 回归：空结果（无 USB 设备的环境，如虚拟机 CI runner）也必须被缓存
    #   历史缺陷：用「列表是否为空」判断是否已扫描 → 空列表是 falsy →
    #   每次调用都重扫并返回新对象 → 缓存断言必然失败。
    #   该缺陷只在「没有 USB 设备」的机器上出现，本机有设备所以测不出来。
    orig_scan = peripheral.scan
    try:
        peripheral.scan = lambda *a, **k: []
        w2 = wizard.Wizard()
        e1 = w2.scan_peripherals()
        e2 = w2.scan_peripherals()
        assert e1 == [], f"无设备时应返回空列表，实际 {e1}"
        assert e1 is e2, "空结果也必须被缓存（不能每次重扫返回新对象）"
    finally:
        peripheral.scan = orig_scan
    print("[5a] ✓ 空结果同样被缓存（无 USB 设备环境不回归）")


if __name__ == "__main__":
    db_lookup()
    detect_fake()
    advise_rules()
    summary_and_report()
    wizard_integration()
    print("\n=== 外设体检全部自测通过 ✓ ===")
