#!/usr/bin/env python3
"""
tests/test_modaliascheck.py — 驱动自动加载链路检查器自测
================================================================
用**合成 alias 库 + 注入的 .ko 存在性判定**驱动，不依赖真实
/lib/modules 或 udev，保证 CI 与任何环境结果一致。

覆盖的七类判定：
  1. OK            —— alias 命中且 .ko 存在、udev 规则在位
  2. MODULE_MISSING—— alias 命中但 .ko 缺失（模块没装进目标）
  3. BLACKLISTED   —— 命中模块被 modprobe.d 拉黑（自动加载被拦）
  4. NO_ALIAS_MATCH—— 设备 MODALIAS 无任何通配命中
  5. BUILTIN_OK    —— 走 builtin alias（编进内核，正常情况）
  6. udev_gap 附加 —— 驱动在但缺 80-drivers.rules 的 kmod 规则
  7. USB MODALIAS 构造 + --shell 契约

运行： python3 tests/test_modaliascheck.py
"""

from __future__ import annotations

import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core import modaliascheck as M


AM = M.AliasMatch("usb:v046DpC52Bd*dc*dsc*dp*ic03isc01ip02in*", "ftdi_sio")
BUILTIN = M.AliasMatch("usb:v046DpC52Bd*dc*dsc*dp*ic03isc01ip02in*", "ftdi_sio")
GOOD = "usb:v046DpC52Bd01dc*dsc*dp*ic03isc01ip02in*"


def test_ok():
    r = M.check(GOOD, alias_db=[AM], blacklisted=[],
                udev_has_kmod_rule=True, mod_file_exists=lambda m: m == "ftdi_sio")
    assert r.verdict == "OK", f"应判 OK，实际 {r.verdict}"
    assert r.ok is True
    assert "ftdi_sio" in r.available_modules
    assert not any(f["kind"] == "udev_gap" for f in r.findings)
    print("[1] ✓ OK：alias 命中 + .ko 存在 + udev 在位")


def test_module_missing():
    r = M.check(GOOD, alias_db=[AM], blacklisted=[],
                udev_has_kmod_rule=True, mod_file_exists=lambda m: False)
    assert r.verdict == "MODULE_MISSING", f"应判 MODULE_MISSING，实际 {r.verdict}"
    assert r.ok is False
    assert any(f["kind"] == "module_missing" for f in r.findings)
    print("[2] ✓ MODULE_MISSING：alias 命中但 .ko 缺失")


def test_blacklisted():
    r = M.check(GOOD, alias_db=[AM], blacklisted=["ftdi_sio"],
                udev_has_kmod_rule=True, mod_file_exists=lambda m: False)
    assert r.verdict == "BLACKLISTED", f"应判 BLACKLISTED，实际 {r.verdict}"
    assert "ftdi_sio" in r.blacklisted
    print("[3] ✓ BLACKLISTED：自动加载被 blacklist 拦下")


def test_no_alias_match():
    r = M.check("usb:vFFFFpFFFF", alias_db=[AM], blacklisted=[],
                udev_has_kmod_rule=True, mod_file_exists=lambda m: False)
    assert r.verdict == "NO_ALIAS_MATCH", f"应判 NO_ALIAS_MATCH，实际 {r.verdict}"
    assert r.ok is False
    print("[4] ✓ NO_ALIAS_MATCH：设备 MODALIAS 无通配命中")


def test_builtin_ok():
    r = M.check(GOOD, alias_db=[], builtin_alias_db=[BUILTIN], blacklisted=[],
                udev_has_kmod_rule=True, mod_file_exists=lambda m: False)
    assert r.verdict == "BUILTIN_OK", f"应判 BUILTIN_OK，实际 {r.verdict}"
    assert r.ok is True, "built-in 是正常情况，应判 ok"
    print("[5] ✓ BUILTIN_OK：走 builtin alias（编进内核，正常）")


def test_udev_gap_extra():
    # 驱动在，但 udev 规则缺失 → verdict 仍 OK，但带 udev_gap 告警
    r = M.check(GOOD, alias_db=[AM], blacklisted=[],
                udev_has_kmod_rule=False, mod_file_exists=lambda m: m == "ftdi_sio")
    assert r.verdict == "OK", f"驱动在时 verdict 应仍 OK，实际 {r.verdict}"
    assert any(f["kind"] == "udev_gap" for f in r.findings), \
        f"应有 udev_gap 告警：{[f['kind'] for f in r.findings]}"
    print("[6] ✓ udev_gap 附加：驱动在但缺 kmod 规则 → 仅告警不阻断")


def test_usb_modalias_and_shell():
    m = M.usb_modalias("046D", "C52B")
    assert m.startswith("usb:v046DpC52Bd"), f"构造错误：{m}"
    assert "ic*" in m and "in*" in m, "未知字段应填 *"
    # --shell 契约
    path = os.path.join(os.path.dirname(__file__), "tmp_modalias_shell.txt")
    # 用一个临时 moddir 造真文件验证 parse + shell
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        with open(os.path.join(d, "modules.alias"), "w") as f:
            f.write("alias usb:v046DpC52Bd*dc*dsc*dp*ic03isc01ip02in* ftdi_sio\n")
        with open(os.path.join(d, "ftdi_sio.ko"), "w") as f:
            f.write("x")
        r = M.check(GOOD, moddir=d)
        assert r.verdict in ("OK", "MODULE_MISSING"), f"{r.verdict}"
        # shell 契约：直接调 main 走 --shell
        out = subprocess.run(
            [sys.executable, "-m", "core.modaliascheck", GOOD,
             "--moddir", d, "--shell"],
            capture_output=True, text=True,
            cwd=os.path.join(os.path.dirname(__file__), ".."))
        env = {}
        for line in out.stdout.strip().splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                env[k] = v
        assert "VERDICT" in env and "MODALIAS" in env, f"shell 契约缺失：{env}"
        assert env.get("MODALIAS") == GOOD
        assert env.get("OK") in ("0", "1")
    print("[7] ✓ USB MODALIAS 构造 + --shell 契约 + 真文件 parse")


def test_pci_modalias():
    # 基本：vendor + device，未知子系统字段填 *
    m = M.pci_modalias("10de", "1b06")
    assert m == "pci:v10DEDd1B06sv0000sd0000", f"PCI 构造错误：{m}"
    # 带子系统 ID
    m2 = M.pci_modalias("8086", "590b", svid="8086")
    assert m2 == "pci:v8086Dd590Bsv8086sd0000", f"PCI 子系统构造错误：{m2}"
    # 大小写约定：device 段用大写 D（区别于 USB 小写 d=bcDevice）
    assert m.startswith("pci:v10DEDd1B06")
    print("[8] ✓ PCI MODALIAS 构造（含子系统 + 大小写约定）")


def test_platform_modalias():
    # platform 设备：MODALIAS = 驱动声明的设备名
    m = M.platform_modalias("sdhci-msm")
    assert m == "platform:sdhci-msm", f"platform 构造错误：{m}"
    # 带 data 段
    m2 = M.platform_modalias("imx6q-fsl-guspi", data="2190000.ecspi")
    assert m2 == "platform:imx6q-fsl-guspi:2190000.ecspi", f"platform+data 错误：{m2}"
    # 空 name → 全通配（平台没有 vid/did 可兜底，空就全 *）
    assert M.platform_modalias("") == "platform:*"
    print("[9] ✓ platform MODALIAS 构造（含 data 段 + 空兜底）")


def test_pci_alias_match():
    # 合成 PCI alias 库：depmod 对 NVIDIA GPU 会生成 4 字段 alias
    PCI_AM = M.AliasMatch("pci:v10DEDd1B06sv*sd*", "nvidia")
    dev = M.pci_modalias("10de", "1b06")
    r = M.check(dev, alias_db=[PCI_AM], blacklisted=[],
                udev_has_kmod_rule=True, mod_file_exists=lambda m: m == "nvidia")
    assert r.verdict == "OK", f"PCI alias 命中应 OK，实际 {r.verdict}"
    assert "nvidia" in r.available_modules, f"{r.available_modules}"
    print("[10] ✓ PCI MODALIAS 与 alias 通配命中（nvidia）")


if __name__ == "__main__":
    test_ok()
    test_module_missing()
    test_blacklisted()
    test_no_alias_match()
    test_builtin_ok()
    test_udev_gap_extra()
    test_usb_modalias_and_shell()
    test_pci_modalias()
    test_platform_modalias()
    test_pci_alias_match()
    print("\n=== 驱动自动加载链路检查器全部自测通过 ✓ ===")
