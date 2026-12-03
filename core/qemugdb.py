#!/usr/bin/env python3
"""
core/qemugdb.py — QEMU + GDB 早停点抓栈辅助（零依赖）
================================================================
回答一个问题：**内核崩了，崩溃点在哪条指令、当时寄存器/栈长什么样？**

主题来源：内核教程第 25 章「QEMU + GDB 内核调试」。本模块把「QEMU 挂
gdbstub + 内核 panic 后自动抓 backtrace/寄存器」做成**可复用、可机读**
的辅助层，接入 regress_iso.sh 的 QEMU 实测段。

能力边界（诚实声明，别夸大）
---------------------------
- 没有与被测内核**同一次构建**的 vmlinux/符号时，gdb 的 `bt` 只有裸
  地址。但**寄存器 + `$pc` 周边反汇编**（`x/32i $pc`）不需要符号就有用——
  能看出 panic 落在哪条指令（ud2 / hlt / 异常返回）。
- 触发机制：内核 panic 走 `ud2` → #UD，QEMU 的 gdbstub 在 trap 时让
  gdb 的 `continue` 返回 → 随后自动 dump。

分层（可测的部分绝不依赖真 QEMU / gdb）
-------------------------------------
- 本模块（零依赖）：生成 gdbstub 参数、gdb batch 命令、归类抓到的 dump、
  探测 gdb/QEMU 是否可用。全部纯文本/逻辑，合成输入即可自测。
- 真跑 gdb 的薄壳在 scripts/qemu_gdb_probe.sh（可选能力，gated）。

CLI：
    python3 -m core.qemugdb --probe            # 探测 gdb / QEMU 是否可用
    python3 -m core.qemugdb --gdb-cmds <gdb-args>   # 生成 gdb batch 命令
    python3 -m core.qemugdb --classify <dump-file>   # 归类一次崩溃 dump
"""

from __future__ import annotations

import json
import re
import shutil
import sys
from dataclasses import asdict, dataclass, field


# ---------------------------------------------------------------------------
# gdbstub 参数
# ---------------------------------------------------------------------------
@dataclass
class GdbStubConfig:
    """QEMU 侧需要加的 gdbstub 参数。"""
    gdb_port: int = 1234
    stop_at_start: bool = True   # -S：首指令停，交给 gdb 控制

    def qemu_args(self) -> list[str]:
        """生成 QEMU 侧 gdbstub 参数：`-gdb tcp::<port>`，stop_at_start 时追加 `-S`。"""
        # QEMU gdbstub 监听语法：-s 等价于 -gdb tcp::1234（**两个**冒号：
        # "tcp" + 协议分隔":" + 空host + port分隔":" + 端口）。写成三冒号会连不上。
        args = ["-gdb", f"tcp::{self.gdb_port}"]
        if self.stop_at_start:
            args.append("-S")
        return args


# ---------------------------------------------------------------------------
# 崩溃 dump 归类结果
# ---------------------------------------------------------------------------
@dataclass
class CrashDump:
    """一次崩溃现场抓取 + 归类的结果。"""
    has_registers: bool = False
    has_backtrace: bool = False
    has_disasm: bool = False
    has_symbols: bool = False
    register_count: int = 0
    backtrace_depth: int = 0
    verdict: str = "NO_DATA"     # CAPTURED / NO_SYMBOLS / NO_DATA
    evidence: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        """把崩溃 dump 归类结果转成可 JSON 序列化的 dict。"""
        return asdict(self)


def gdb_batch_commands(
    host: str = "localhost",
    port: int = 1234,
    vmlinux: str | None = None,
    stop_count: int = 1,
    n_insns_disasm: int = 32,
) -> str:
    """生成 gdb 一次性 batch 命令（连接 QEMU gdbstub + 崩溃时 dump）。

    逻辑：
      target remote <host>:<port>        （若 vmlinux 给了就 set + 加载符号）
      [add-symbol-file vmlinux]
      continue                           （放内核跑，等 trap）
      停下后：
        info registers                   （寄存器）
        backtrace                        （栈，无符号=裸地址）
        x/<n>i $pc                       （pc 周边反汇编）
      若没 trap 就正常退出（超时由外部 kill）
    """
    lines: list[str] = []
    lines.append("set confirm off")
    lines.append("set pagination off")
    lines.append("set remotetimeout 5")
    if vmlinux:
        lines.append(f"file {vmlinux}")
        lines.append(f"add-symbol-file {vmlinux}")
    lines.append(f"target remote {host}:{port}")
    lines.append("continue")
    # 内核 trap（ud2/#UD/异常）后 gdb 停下，抓现场
    lines.append("echo\n[QEMUGDB] stopped, dumping crash scene\\n")
    lines.append("info registers")
    lines.append("backtrace")
    lines.append(f"x/{n_insns_disasm}i $pc")
    # 若只是断点/正常停，再放一次（覆盖 -S 首指令停的情况）
    if stop_count > 1:
        for _ in range(stop_count - 1):
            lines.append("continue")
            lines.append("backtrace")
    return "\n".join(lines) + "\n"


# 寄存器行形如 "rax            0xffffc90000000000"
_REG_RE = re.compile(r"^\s*([a-z0-9_]+)\s+0x[0-9a-f]+", re.IGNORECASE)
# 栈帧行形如 "#0  0xffffffff81000000 in native_queued_spin_lock_slowpath"
_FRAME_RE = re.compile(r"^#(\d+)\s+")
# 反汇编行形如 "  ffffffff81000000 <native_...>:    ud2"
_DISASM_LINE_RE = re.compile(r"^\s+0*x?[0-9a-f]+\s")


def classify_dump(dump_text: str) -> CrashDump:
    """归类一次 gdb 崩溃 dump（纯文本，合成输入即可测）。

    判定：
    - 有寄存器 + 有栈 + 有反汇编 → 抓全了
    - 栈帧里出现"符号名()"（形如 in funcname / funcname+0x..）→ 有符号
    - 栈帧全是裸 0x... → 无符号（诚实标注 NO_SYMBOLS）
    - 啥都没有 → NO_DATA
    """
    rep = CrashDump()
    if not dump_text or not dump_text.strip():
        rep.verdict = "NO_DATA"
        rep.evidence.append("dump 为空，gdb 未连上或超时")
        return rep

    lines = dump_text.splitlines()
    n_reg = 0
    n_frame = 0
    has_disasm = False
    has_symbol_in_frame = False

    for ln in lines:
        m_reg = _REG_RE.match(ln)
        if m_reg:
            n_reg += 1
            continue
        m_frame = _FRAME_RE.match(ln)
        if m_frame:
            n_frame += 1
            # 栈帧里有没有函数符号（"in funcname" 或 "funcname+0x.."）
            if "in " in ln and not re.search(r"in 0x[0-9a-f]+", ln):
                has_symbol_in_frame = True
            continue
        if _DISASM_LINE_RE.match(ln):
            has_disasm = True

    rep.register_count = n_reg
    rep.backtrace_depth = n_frame
    rep.has_registers = n_reg > 0
    rep.has_backtrace = n_frame > 0
    rep.has_disasm = has_disasm
    rep.has_symbols = has_symbol_in_frame

    if n_reg == 0 and n_frame == 0 and not has_disasm:
        rep.verdict = "NO_DATA"
        rep.evidence.append("dump 无寄存器/栈/反汇编（gdb 可能没连上）")
    elif has_symbol_in_frame:
        rep.verdict = "CAPTURED"
        rep.evidence.append(
            f"寄存器={n_reg} 栈帧={n_frame} 反汇编={has_disasm}，栈含函数符号")
    else:
        rep.verdict = "NO_SYMBOLS"
        rep.evidence.append(
            f"寄存器={n_reg} 栈帧={n_frame}（裸地址）反汇编={has_disasm}；"
            f"无函数符号 → 需与内核同构建的 vmlinux 才能解出符号")
    return rep


# ---------------------------------------------------------------------------
# 工具可用性探测
# ---------------------------------------------------------------------------
@dataclass
class ToolAvailability:
    gdb: bool = False
    gdb_path: str = ""
    qemu: bool = False
    qemu_path: str = ""
    gdb_version: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def probe_tools(qemu_candidate: str = "qemu-system-x86_64") -> ToolAvailability:
    """探测 gdb / QEMU 是否可用（shutil.which，零依赖）。"""
    av = ToolAvailability()
    av.gdb_path = shutil.which("gdb") or ""
    av.gdb = bool(av.gdb_path)
    av.qemu_path = shutil.which(qemu_candidate) or ""
    av.qemu = bool(av.qemu_path)
    if av.gdb:
        # 取版本号（gdb 不可用时容错）
        try:
            import subprocess
            r = subprocess.run([av.gdb_path, "--version"],
                               capture_output=True, text=True, timeout=5)
            for ln in r.stdout.splitlines():
                if ln.startswith("GNU gdb") or ("gdb" in ln.lower() and any(
                        c.isdigit() for c in ln)):
                    av.gdb_version = ln.strip()
                    break
        except (OSError, subprocess.SubprocessError):
            pass
    return av


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="python3 -m core.qemugdb",
                                 description="QEMU+GDB 早停点抓栈辅助（零依赖）")
    ap.add_argument("--probe", action="store_true", help="探测 gdb/QEMU 可用性")
    ap.add_argument("--gdb-cmds", metavar="PORT", type=int, default=0,
                    help="生成 gdb batch 命令（指定 gdbstub 端口）")
    ap.add_argument("--classify", metavar="DUMP_FILE",
                    help="归类一次崩溃 dump 文本文件")
    ap.add_argument("--vmlinux", default="", help="配合 --gdb-cmds 的 vmlinux 路径")
    ap.add_argument("--json", action="store_true", help="JSON 输出")
    args = ap.parse_args(argv)

    if args.classify:
        try:
            with open(args.classify) as f:
                dump = f.read()
        except OSError:
            dump = ""
        rep = classify_dump(dump)
        if args.json:
            print(json.dumps(rep.to_dict(), ensure_ascii=False, indent=2))
        else:
            print(f"verdict={rep.verdict}  reg={rep.register_count} "
                  f"frames={rep.backtrace_depth} symbols={rep.has_symbols} "
                  f"disasm={rep.has_disasm}")
            for e in rep.evidence:
                print(f"  • {e}")
        return 0

    if args.gdb_cmds:
        cmds = gdb_batch_commands(port=args.gdb_cmds, vmlinux=args.vmlinux or None)
        print(cmds)
        return 0

    # 默认：探测工具
    av = probe_tools()
    if args.json:
        print(json.dumps(av.to_dict(), ensure_ascii=False, indent=2))
    else:
        print(f"gdb : {'✓ ' + av.gdb_path if av.gdb else '✗ 不可用'}"
              + (f" ({av.gdb_version})" if av.gdb_version else ""))
        print(f"qemu: {'✓ ' + av.qemu_path if av.qemu else '✗ 不可用'}")
        if not av.gdb:
            print("提示: 无 gdb 时 QEMU 崩溃无法自动抓栈（可选能力降级）")
    # 缺 gdb 返回 1（提示可选能力不可用），否则 0
    return 0 if av.gdb else 1


if __name__ == "__main__":
    sys.exit(main())
