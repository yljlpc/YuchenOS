#!/usr/bin/env python3
"""
tests/test_wayland.py — Wayland 就绪度探测自测
===============================================

用**合成 rootfs 树**驱动，不依赖真实桌面环境，保证任何环境（含无头 CI）结果一致。

覆盖的判定：
  1. 组件齐备度（关键 / 可选 分类）
  2. glibc 环境 → 无 musl 阻塞点
  3. musl 环境 → 检出 C11 atomics 与头文件严格性两个阻塞点
  4. 缺关键组件 → BLOCKED
  5. 缺可选组件 → DEGRADED（不是 BLOCKED）
  6. CLI --shell 输出契约

运行： python3 tests/test_wayland.py
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core import wayland


def _mkroot() -> str:
    return tempfile.mkdtemp(prefix="wayland_root_")


def _touch(root: str, rel: str) -> None:
    p = os.path.join(root, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as f:
        f.write("stub\n")


def _glibc(root: str, version: str = "2.39") -> None:
    """放一个 glibc 环境。"""
    _touch(root, "lib/.gnu-ld.so.cfg")
    with open(os.path.join(root, "lib/.gnu-ld.so.cfg"), "w") as f:
        f.write(f"libc.so.6 (GLIBC {version}) => /lib/libc.so.6\n"
                f"{version} # GNU C Library (Ubuntu GLIBC {version})\n")


def _musl(root: str) -> None:
    """放一个 musl 环境。"""
    _touch(root, "lib/ld-musl-x86_64.so.1")


def _full_stack(root: str) -> None:
    """放齐全部组件。"""
    for rel in (
        "lib/x86_64-linux-gnu/libwayland-client.so.0",
        "lib/x86_64-linux-gnu/libwayland-server.so.0",
        "lib/x86_64-linux-gnu/libwayland-egl.so.1",
        "lib/x86_64-linux-gnu/libdrm.so.2",
        "lib/x86_64-linux-gnu/libinput.so.10",
        "lib/x86_64-linux-gnu/libatomic.so.1",
        "usr/bin/weston",
        "usr/share/wayland-protocols",
        "lib/x86_64-linux-gnu/libEGL.so.1",
        "usr/lib/x86_64-linux-gnu/dri/swrast_dri.so",
    ):
        _touch(root, rel)


# ---------------------------------------------------------------------------
# 用例
# ---------------------------------------------------------------------------
def test_components_detected():
    root = _mkroot()
    _full_stack(root)
    p = wayland.probe(root)
    for key in ("libwayland-client", "libwayland-server", "libdrm",
                "compositor", "libatomic"):
        assert p.components.get(key), f"应检测到组件 {key}"
    assert not p.missing_critical, f"不应缺关键组件：{p.missing_critical}"
    print("[1] ✓ 组件齐备度检测")


def test_glibc_no_blockers():
    """glibc 环境不应报 musl 阻塞点 —— 这是最常见的误报来源。"""
    root = _mkroot()
    _glibc(root)
    _full_stack(root)
    p = wayland.probe(root)
    assert p.libc["kind"] == "glibc", f"应识别为 glibc，实际 {p.libc}"
    assert not p.blockers, f"glibc 环境不应有 musl 阻塞点：{p.blockers}"
    assert p.verdict == "READY", f"应判 READY，实际 {p.verdict}"
    print("[2] ✓ glibc 环境：无 musl 阻塞点，判 READY")


def test_musl_detects_atomic_blocker():
    """musl + compositor + libdrm → 必须检出 atomic 提交阻塞点。"""
    root = _mkroot()
    _musl(root)
    _full_stack(root)
    p = wayland.probe(root)
    assert p.libc["kind"] == "musl", f"应识别为 musl，实际 {p.libc}"
    keys = {b.key for b in p.blockers}
    assert "musl_atomic_commit" in keys, \
        f"应检出 libdrm C11 atomics 阻塞点：{keys}"
    assert "musl_header_strictness" in keys, \
        f"应检出 musl 头文件严格性阻塞点：{keys}"
    assert p.verdict == "BLOCKED", f"应判 BLOCKED，实际 {p.verdict}"
    print("[3] ✓ musl 环境：检出 C11 atomics + 头文件严格性两个阻塞点")


def test_musl_blocker_content_is_actionable():
    """阻塞点必须给出可执行绕法，不能只说「有问题」。"""
    root = _mkroot()
    _musl(root)
    _full_stack(root)
    p = wayland.probe(root)
    for b in p.blockers:
        assert b.workaround, f"阻塞点 {b.key} 缺少绕法"
        assert b.detail, f"阻塞点 {b.key} 缺少现象描述"
    atomic = next(b for b in p.blockers if b.key == "musl_atomic_commit")
    assert "WESTON_DISABLE_ATOMIC" in atomic.workaround, \
        f"原子阻塞点的绕法应给出具体环境变量：{atomic.workaround}"
    print("[4] ✓ 阻塞点带可执行绕法")


def test_musl_without_compositor_no_atomic_blocker():
    """没 compositor 就没有 atomic 提交路径 → 不该报那个阻塞点。

    这是「不照抄清单」的反证。
    """
    root = _mkroot()
    _musl(root)
    # 只放 libdrm，不放 compositor
    _touch(root, "lib/x86_64-linux-gnu/libdrm.so.2")
    p = wayland.probe(root)
    keys = {b.key for b in p.blockers}
    assert "musl_atomic_commit" not in keys, \
        f"没有 compositor 时不应报 atomic 阻塞点：{keys}"
    assert "musl_header_strictness" in keys, \
        f"编译期问题与 compositor 无关，应仍报出：{keys}"
    print("[5] ✓ 只在实际路径存在时报阻塞点（不照抄清单）")


def test_missing_critical_blocks():
    """缺关键组件 → BLOCKED。"""
    root = _mkroot()
    _glibc(root)
    _touch(root, "usr/bin/weston")          # 只有 compositor
    # 缺 libwayland-client / server / libdrm
    p = wayland.probe(root)
    assert p.missing_critical, "应检出缺失的关键组件"
    assert p.verdict == "BLOCKED", f"应判 BLOCKED，实际 {p.verdict}"
    print("[6] ✓ 缺关键组件 → BLOCKED")


def test_missing_optional_degrades_not_blocks():
    """缺可选组件 → DEGRADED，不是 BLOCKED。"""
    root = _mkroot()
    _glibc(root)
    for rel in ("lib/x86_64-linux-gnu/libwayland-client.so.0",
                "lib/x86_64-linux-gnu/libwayland-server.so.0",
                "lib/x86_64-linux-gnu/libdrm.so.2",
                "usr/bin/weston"):
        _touch(root, rel)
    # 缺 libinput / libatomic / mesa / egl / protocols
    p = wayland.probe(root)
    assert not p.missing_critical, f"关键组件应齐备：{p.missing_critical}"
    assert p.missing_optional, "应检出缺失的可选组件"
    assert p.verdict == "DEGRADED", f"应判 DEGRADED，实际 {p.verdict}"
    print("[7] ✓ 缺可选组件 → DEGRADED（不误判为 BLOCKED）")


def test_empty_root_unknown():
    """空环境 → UNKNOWN，不崩。"""
    root = _mkroot()
    p = wayland.probe(root)
    assert p.verdict in ("UNKNOWN", "BLOCKED"), f"实际 {p.verdict}"
    print("[8] ✓ 空环境：安全降级，不抛异常")


def test_cli_shell_contract():
    root = _mkroot()
    _musl(root)
    _full_stack(root)
    out = subprocess.run(
        [sys.executable, "-m", "core.wayland", "--root", root, "--shell"],
        capture_output=True, text=True,
        cwd=os.path.join(os.path.dirname(__file__), ".."),
    )
    assert out.returncode == 2, f"BLOCKED 应返回 2，实际 {out.returncode}"
    env = {}
    for line in out.stdout.strip().splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            env[k] = v.strip("'")
    assert env.get("WAYLAND_VERDICT") == "BLOCKED", f"契约不符：{env}"
    assert env.get("WAYLAND_LIBC") == "musl", f"契约不符：{env}"
    assert "musl_atomic_commit" in env.get("WAYLAND_BLOCKERS", ""), \
        f"契约不符：{env}"
    print("[9] ✓ CLI --shell 输出契约正确")


if __name__ == "__main__":
    test_components_detected()
    test_glibc_no_blockers()
    test_musl_detects_atomic_blocker()
    test_musl_blocker_content_is_actionable()
    test_musl_without_compositor_no_atomic_blocker()
    test_missing_critical_blocks()
    test_missing_optional_degrades_not_blocks()
    test_empty_root_unknown()
    test_cli_shell_contract()
    print("\n=== Wayland 就绪度探测全部自测通过 ✓ ===")
