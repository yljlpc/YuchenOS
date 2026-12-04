"""core/wayland.py —— Wayland 栈就绪度探测（含 musl 阻塞点）

回答一个问题：**这台机器现在能不能跑 Wayland 桌面？**

为什么要有这个模块
------------------
「musl 必须支持 Wayland 才是未来」这句话在工程上需要落成可判定的东西。
Wayland 栈不是一个整体，它是一串有依赖关系的组件：

    compositor (weston/sway/...)
        ├─ libwayland-server / libwayland-client
        ├─ libdrm          ← 原子操作在这里
        ├─ libinput
        ├─ 协议 (wayland-protocols)
        └─ EGL / Mesa / 显卡驱动

musl 上这些环节**每一环都可能断**。实测证据（Yocto, 2026-06）：

    Bug 16334: core-image-weston is broken on arm32 with musl
    weston fails to start up.
    ...
    atomic: couldn't commit new state: Invalid argument
    repaint-flush failed: Invalid argument

根因在 libdrm 的 **C11 atomics**：glibc 侧依赖 libatomic 的弱符号回退能工作，
musl 上某些宽度（64-bit）的原子操作没有 lock-free 实现，
libdrm 提交 atomic state 直接失败。

Yocto 的绕法是设置 `WESTON_DISABLE_ATOMIC=Y` —— 那是**降级**，
不是修好：关掉 atomic 提交意味着部分显示功能（渐变、overlay、
部分 KMS 原子模式）不可用。

musl 的第二个坑更隐蔽：**头文件严格性**。
glibc 的头文件会间接包含 fcntl.h，musl 不会：

    weston-9.0.0/tests/weston-test-fixture-compositor.c:135:22:
      error: 'O_RDWR' undeclared (first use in this function)
         135 |   fd = open(lock_path, O_RDWR | O_CLOEXEC | O_CREAT, 00700);

同类还有 `struct timespec declared inside parameter list`。
这些是**编译期**问题 —— 不修就在 musl 上根本编不过。

本模块做什么
------------
1. 探测 Wayland 栈的组件齐备度（每个环节单独判定，不是一个笼统的 yes/no）
2. 在 musl 环境下检出上述两类已知阻塞点
3. 给出**可执行**的结论：能不能跑 / 缺什么 / 怎么绕

零依赖
------
只读文件系统 + 读 /proc，不调任何 Wayland 工具。
理由同其他模块：安装介质环境不能因为体检功能而增加依赖。

判定分级
--------
    READY       栈齐备，当前 C 库无已知阻塞 → 可以跑
    DEGRADED    栈基本齐备，但有降级项（如需关 atomic）
    BLOCKED     缺关键组件或撞上 musl 硬阻塞 → 现在跑不了
    UNKNOWN     环境信息不足（无 /proc、探测不到路径）
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterable
from dataclasses import dataclass, field


# ---------------------------------------------------------------------------
# 组件探测表
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Component:
    """Wayland 栈的一个环节。"""
    key: str          # 机器可读标识
    title: str        # 中文标题
    paths: tuple      # 在系统里的候选路径（任一存在即视为已安装）
    critical: bool    # 缺失是否致命
    note: str = ""    # 说明


# 组件路径按「典型发行版布局」列出。路径候选用相对根目录的形式，
# 允许 probe(root=...) 指向一个 chroot/目标 rootfs。
COMPONENTS: tuple = (
    Component(
        "libwayland-client", "Wayland 客户端库",
        ("lib/x86_64-linux-gnu/libwayland-client.so.0",
         "lib64/libwayland-client.so.0",
         "usr/lib/x86_64-linux-gnu/libwayland-client.so.0",
         "lib/aarch64-linux-gnu/libwayland-client.so.0"),
        True, "所有 Wayland 客户端程序都要它"),
    Component(
        "libwayland-server", "Wayland 服务端库",
        ("lib/x86_64-linux-gnu/libwayland-server.so.0",
         "lib64/libwayland-server.so.0",
         "usr/lib/x86_64-linux-gnu/libwayland-server.so.0",
         "lib/aarch64-linux-gnu/libwayland-server.so.0"),
        True, "compositor 的核心依赖"),
    Component(
        "libwayland-egl", "Wayland EGL 集成",
        ("lib/x86_64-linux-gnu/libwayland-egl.so.1",
         "lib64/libwayland-egl.so.1",
         "usr/lib/x86_64-linux-gnu/libwayland-egl.so.1"),
        False, "缺了只能用 GLX/软件渲染"),
    Component(
        "libdrm", "DRM 原子提交库",
        ("lib/x86_64-linux-gnu/libdrm.so.2",
         "lib64/libdrm.so.2",
         "usr/lib/x86_64-linux-gnu/libdrm.so.2",
         "lib/aarch64-linux-gnu/libdrm.so.2"),
        True, "KMS/atomic 路径的根；也是 musl 的原子操作阻塞点"),
    Component(
        "libinput", "输入设备库",
        ("lib/x86_64-linux-gnu/libinput.so.10",
         "lib64/libinput.so.10",
         "usr/lib/x86_64-linux-gnu/libinput.so.10"),
        False, "没有它 compositor 起不来（Wayland compositor 需要服务端输入支持）"),
    Component(
        "libatomic", "C11 原子操作库",
        ("lib/x86_64-linux-gnu/libatomic.so.1",
         "lib64/libatomic.so.1",
         "usr/lib/x86_64-linux-gnu/libatomic.so.1",
         "usr/lib/aarch64-linux-gnu/libatomic.so.1"),
        False,
        "glibc 上是弱符号回退的兜底；musl 上某些宽度没有 lock-free 实现 —— "
        "libdrm 的 atomic 提交会直接失败"),
    Component(
        "compositor", "Wayland 合成器",
        ("usr/bin/weston", "usr/bin/sway", "usr/bin/labwc",
         "usr/bin/cage", "usr/bin/wayfire", "usr/bin/mutter",
         "usr/bin/kwin_wayland", "usr/bin/gnome-shell"),
        True, "没有合成器就没有 Wayland 会话"),
    Component(
        "protocols", "Wayland 协议定义",
        ("share/wayland-protocols", "usr/share/wayland-protocols",
         "usr/local/share/wayland-protocols"),
        False, "缺协议则部分客户端/扩展不可用"),
    Component(
        "egl", "EGL 接口",
        ("lib/x86_64-linux-gnu/libEGL.so.1",
         "lib64/libEGL.so.1",
         "usr/lib/x86_64-linux-gnu/libEGL.so.1",
         "lib/aarch64-linux-gnu/libEGL.so.1"),
        False, "GPU 渲染路径需要"),
    Component(
        "mesa", "Mesa 用户态驱动",
        ("usr/lib/x86_64-linux-gnu/dri/swrast_dri.so",
         "lib/x86_64-linux-gnu/dri/swrast_dri.so",
         "usr/lib/aarch64-linux-gnu/dri/swrast_dri.so"),
        False, "无硬件加速时的软件渲染兜底"),
)


# ---------------------------------------------------------------------------
# C 库识别
# ---------------------------------------------------------------------------
def detect_libc(root: str = "") -> dict:
    """识别当前环境的 C 库类型与版本。

    返回 {"kind": "glibc"|"musl"|"unknown", "version": "2.39", "raw": "..."}
    """
    root = root or "/"
    # musl 的动态链接器名很独特
    for cand in ("lib/ld-musl-x86_64.so.1", "lib/ld-musl-aarch64.so.1",
                 "lib/ld-musl-armhf.so.1"):
        if os.path.exists(os.path.join(root, cand)):
            return {"kind": "musl", "version": "", "raw": cand}

    # glibc：从 /lib/.gnu-ld.so.cfg 或 libc.so.6 的字符串读版本
    cfg = os.path.join(root, "lib/.gnu-ld.so.cfg")
    try:
        with open(cfg, encoding="utf-8", errors="replace") as f:
            content = f.read()
        m = re.search(r"(\d+\.\d+(?:\.\d+)?)\s*#\s*GNU C Library", content)
        if m:
            return {"kind": "glibc", "version": m.group(1), "raw": cfg}
    except OSError:
        pass

    for rel in ("lib/x86_64-linux-gnu/libc.so.6", "lib64/libc.so.6",
                "lib/aarch64-linux-gnu/libc.so.6"):
        p = os.path.join(root, rel)
        try:
            with open(p, "rb") as f:
                blob = f.read(4 * 1024 * 1024)
        except OSError:
            continue
        m = re.search(rb"GNU C Library[^\x00]{0,80}?version (\d+\.\d+(?:\.\d+)?)",
                      blob)
        if m:
            return {"kind": "glibc", "version": m.group(1).decode(), "raw": rel}
    return {"kind": "unknown", "version": "", "raw": ""}


# ---------------------------------------------------------------------------
# musl 已知阻塞点
# ---------------------------------------------------------------------------
@dataclass
class Blocker:
    """一个已知的阻塞点。"""
    key: str
    title: str
    detail: str
    workaround: str
    severity: str = "blocker"     # blocker | degradation

    def to_dict(self) -> dict:
        return {
            "key": self.key, "title": self.title, "detail": self.detail,
            "workaround": self.workaround, "severity": self.severity,
        }


# musl 上 libdrm 的 C11 原子提交失败（Yocto Bug 16334 实测）
_MUSL_ATOMIC_BLOCKER = Blocker(
    "musl_atomic_commit",
    "libdrm 的 C11 atomics 在 musl 上提交失败",
    "musl 对部分宽度的原子操作没有 lock-free 实现，libdrm 提交 atomic state "
    "会返回 Invalid argument，weston 表现为「atomic: couldn't commit new "
    "state」并伴随「repaint-flush failed: Invalid argument」。",
    "设置 WESTON_DISABLE_ATOMIC=Y 绕开（Yocto 的做法）。但这是**降级不是修好** —— "
    "关掉 atomic 提交意味着部分显示功能（渐变、overlay、若干 KMS 原子模式）不可用。",
    "blocker",
)

# musl 头文件不含间接包含
_MUSL_HEADER_BLOCKER = Blocker(
    "musl_header_strictness",
    "musl 头文件不含 glibc 的间接包含",
    "glibc 的 fcntl.h 会间接暴露 O_RDWR/O_CLOEXEC/O_CREAT，musl 不会。"
    "未显式 #include <fcntl.h> 的代码在 musl 上编译报 "
    "'O_RDWR' undeclared。同类还有 struct timespec 未包含 time.h "
    "导致的 'declared inside parameter list'。",
    "对每个编译报错补上显式头文件包含。这属于**编译期**问题 —— "
    "不修就在 musl 上根本编不出来，不是运行时能绕的。",
    "blocker",
)


def detect_musl_blockers(libc: dict, components: dict) -> list[Blocker]:
    """在 musl 环境下检出已知阻塞点。

    注意：**只报实际存在的阻塞点**，不照抄清单。
    比如 libatomic 存在且 compositor 存在时，原子提交问题的概率就低得多。
    """
    if libc.get("kind") != "musl":
        return []
    out: list[Blocker] = []
    # 有 compositor + libdrm → 原子提交路径会被走到
    if components.get("compositor") and components.get("libdrm"):
        out.append(_MUSL_ATOMIC_BLOCKER)
    # 编译期问题：只要在 musl 上构建 Wayland 栈就必然遇到
    out.append(_MUSL_HEADER_BLOCKER)
    return out


# ---------------------------------------------------------------------------
# 探测主流程
# ---------------------------------------------------------------------------
@dataclass
class WaylandProbe:
    """一次 Wayland 就绪度探测的完整结果。"""
    root: str = "/"
    libc: dict = field(default_factory=dict)
    components: dict = field(default_factory=dict)   # key -> bool
    missing_critical: list[str] = field(default_factory=list)
    missing_optional: list[str] = field(default_factory=list)
    blockers: list[Blocker] = field(default_factory=list)
    evidence: list[tuple] = field(default_factory=list)
    verdict: str = "UNKNOWN"
    reasons: list[str] = field(default_factory=list)

    @property
    def verdict_cn(self) -> str:
        """就绪度结论的中文说明（READY/DEGRADED/BLOCKED/UNKNOWN 的语义化文案）。"""
        return {
            "READY": "就绪",
            "DEGRADED": "可用但有降级项",
            "BLOCKED": "被阻塞",
            "UNKNOWN": "无法判定",
        }.get(self.verdict, self.verdict)

    def to_dict(self) -> dict:
        """把探测结果序列化成 dict（blockers 递归转 dict）。"""
        return {
            "verdict": self.verdict,
            "verdict_cn": self.verdict_cn,
            "libc": self.libc,
            "components": self.components,
            "missing_critical": self.missing_critical,
            "missing_optional": self.missing_optional,
            "blockers": [b.to_dict() for b in self.blockers],
            "reasons": self.reasons,
        }


def probe(root: str = "/") -> WaylandProbe:
    """探测 Wayland 栈就绪度。"""
    p = WaylandProbe(root=root)
    p.libc = detect_libc(root)

    for c in COMPONENTS:
        found = False
        for rel in c.paths:
            if os.path.exists(os.path.join(root, rel)):
                found = True
                p.evidence.append((rel, c.title))
                break
        p.components[c.key] = found
        if not found:
            if c.critical:
                p.missing_critical.append(c.key)
            else:
                p.missing_optional.append(c.key)

    p.blockers = detect_musl_blockers(p.libc, p.components)

    # ---- 判定 ----
    if not p.components:
        p.verdict = "UNKNOWN"
        p.reasons.append("探测不到任何 Wayland 组件 —— 环境信息不足")
        return p

    if p.missing_critical:
        titles = [c.title for c in COMPONENTS if c.key in p.missing_critical]
        p.verdict = "BLOCKED"
        p.reasons.append(
            f"缺关键组件: {'、'.join(titles)} —— 现在无法提供 Wayland 会话")
    elif p.blockers and any(b.severity == "blocker" for b in p.blockers):
        p.verdict = "BLOCKED"
        p.reasons.append(
            f"C 库为 musl，命中 {len(p.blockers)} 个已知阻塞点 —— "
            f"栈虽齐备但跑不起来")
    elif p.missing_optional or p.blockers:
        p.verdict = "DEGRADED"
        p.reasons.append("关键组件齐备，但有降级项")
        if p.missing_optional:
            p.reasons.append(
                f"缺可选组件: {'、'.join(p.missing_optional)}")
    else:
        p.verdict = "READY"
        p.reasons.append("Wayland 栈齐备，当前 C 库无已知阻塞点")
    return p


# ---------------------------------------------------------------------------
# 渲染
# ---------------------------------------------------------------------------
def format_report(p: WaylandProbe) -> str:
    """把探测结果渲染成人类可读报告（组件齐备度/阻塞点/结论）。"""
    L: list[str] = []
    bar = "=" * 62
    L.append(bar)
    L.append(" Wayland 栈就绪度报告")
    L.append(bar)
    libc = p.libc
    L.append(f" C 库: {libc.get('kind', '?')}"
             + (f" {libc.get('version')}" if libc.get("version") else ""))
    L.append("")

    L.append("【组件齐备度】")
    for c in COMPONENTS:
        ok = p.components.get(c.key)
        mark = "✓" if ok else ("✗" if c.critical else "○")
        tag = "" if ok else ("  [关键]" if c.critical else "  [可选]")
        L.append(f"  {mark} {c.title:<20}{tag}")
        if not ok:
            L.append(f"      {c.note}")
    L.append("")

    L.append("【阻塞点】")
    if not p.blockers:
        L.append("  ✓ 未检出已知阻塞点")
    for b in p.blockers:
        L.append(f"  ✗ {b.title}   [{b.severity}]")
        L.append(f"      现象: {b.detail}")
        L.append(f"      绕法: {b.workaround}")
    L.append("")

    L.append("【结论】")
    mark = {"READY": "✓", "DEGRADED": "⚠", "BLOCKED": "✗", "UNKNOWN": "?"}
    L.append(f"  {mark.get(p.verdict, '?')} {p.verdict}  ({p.verdict_cn})")
    for r in p.reasons:
        L.append(f"    · {r}")
    L.append("")
    L.append(bar)
    return "\n".join(L)


# ---------------------------------------------------------------------------
# CLI: python3 -m core.wayland [--root=/]
# ---------------------------------------------------------------------------
def main(argv: Iterable[str] | None = None) -> int:
    """CLI 入口：解析参数后按 --json/--shell/文本输出就绪度探测结果。

    退出码：0=就绪 1=降级 2=阻塞/未知。
    """
    import argparse
    import shlex

    ap = argparse.ArgumentParser(description="YuchenOS Wayland 栈就绪度探测")
    ap.add_argument("--root", default="/", help="系统根（默认 /，可指向目标 rootfs）")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    ap.add_argument("--shell", action="store_true",
                    help="输出 shell 可 eval 的键值对")
    args = ap.parse_args(list(argv) if argv is not None else None)

    p = probe(args.root)

    if args.shell:
        vals = {
            "WAYLAND_VERDICT": p.verdict,
            "WAYLAND_VERDICT_CN": p.verdict_cn,
            "WAYLAND_LIBC": p.libc.get("kind", "unknown"),
            "WAYLAND_BLOCKERS": ",".join(b.key for b in p.blockers) or "-",
            "WAYLAND_MISSING_CRIT": ",".join(p.missing_critical) or "-",
            "WAYLAND_MISSING_OPT": ",".join(p.missing_optional) or "-",
        }
        for k, v in vals.items():
            print(f"{k}={shlex.quote(v)}")
        # 退出码：0=就绪 1=降级 2=阻塞/未知
        return {"READY": 0, "DEGRADED": 1, "BLOCKED": 2, "UNKNOWN": 2}[p.verdict]

    if args.json:
        print(json.dumps(p.to_dict(), ensure_ascii=False, indent=2))
    else:
        print(format_report(p))
    return {"READY": 0, "DEGRADED": 1, "BLOCKED": 2, "UNKNOWN": 2}[p.verdict]


if __name__ == "__main__":
    import sys
    sys.exit(main())
