#!/usr/bin/env python3
"""
tests/test_qemugdb.py — QEMU+GDB 早停点抓栈辅助自测
=================================================================
用**合成 gdb 输出文本**驱动 classify_dump()，不依赖真 gdb / QEMU，
保证 CI 与任何环境结果一致。

覆盖五类判定：
  1. CAPTURED：有寄存器 + 有符号栈帧 + 有反汇编
  2. NO_SYMBOLS：有栈但全是裸地址（无 vmlinux 符号）
  3. NO_DATA：空 dump / 未连上
  4. gdbstub 参数生成（-gdb tcp:::port -S）
  5. gdb batch 命令生成 + 工具探测 + CLI 契约

运行： python3 tests/test_qemugdb.py
"""

from __future__ import annotations

import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core import qemugdb


# ---------------------------------------------------------------------------
# 合成 gdb 输出
# ---------------------------------------------------------------------------
DUMP_WITH_SYMBOLS = """[QEMUGDB] stopped, dumping crash scene
#0  0xffffffff81234567 in panic+0x12/0x100
#1  0xffffffff81230000 in oom_kill_process+0x50/0x200
#2  0xffffffff81200000 in out_of_memory+0x80/0x400
rax            0x0000000000000000
rbx            0xffffffff81000000
rcx            0x0000000000000001
[New Thread 4 from guest]
  ffffffff81234567 <panic+0x12/0x100>:  ud2
"""

DUMP_NO_SYMBOLS = """[QEMUGDB] stopped, dumping crash scene
#0  0xffffffff81234567
#1  0xffffffff81230000
rax            0x0000000000000000
rbx            0xffffffff81000000
  ffffffff81234567 <unknown>:  ud2
"""

DUMP_EMPTY = ""


# ---------------------------------------------------------------------------
# 测试 1：CAPTURED（有符号）
# ---------------------------------------------------------------------------
def test_captured_with_symbols():
    rep = qemugdb.classify_dump(DUMP_WITH_SYMBOLS)
    assert rep.verdict == "CAPTURED", f"有符号栈应判 CAPTURED，实际 {rep.verdict}"
    assert rep.has_symbols is True
    assert rep.has_backtrace is True
    assert rep.has_registers is True
    assert rep.has_disasm is True
    assert rep.backtrace_depth >= 3, f"栈帧应≥3，实际 {rep.backtrace_depth}"
    assert rep.register_count >= 3, f"寄存器应≥3，实际 {rep.register_count}"
    print(f"  ✓ test_captured_with_symbols passed (frames={rep.backtrace_depth}, reg={rep.register_count})")


# ---------------------------------------------------------------------------
# 测试 2：NO_SYMBOLS（裸地址栈）
# ---------------------------------------------------------------------------
def test_no_symbols():
    rep = qemugdb.classify_dump(DUMP_NO_SYMBOLS)
    assert rep.verdict == "NO_SYMBOLS", f"裸地址栈应判 NO_SYMBOLS，实际 {rep.verdict}"
    assert rep.has_symbols is False, "无 'in funcname' 不应识别出符号"
    assert rep.has_backtrace is True, "栈帧还在（只是裸地址）"
    assert rep.has_registers is True
    # 诚实标注：需 vmlinux 解符号
    assert any("vmlinux" in e for e in rep.evidence), \
        "NO_SYMBOLS 应提示需 vmlinux 解符号"
    print("  ✓ test_no_symbols passed")


# ---------------------------------------------------------------------------
# 测试 3：NO_DATA（空 dump）
# ---------------------------------------------------------------------------
def test_no_data():
    rep = qemugdb.classify_dump(DUMP_EMPTY)
    assert rep.verdict == "NO_DATA", f"空 dump 应判 NO_DATA，实际 {rep.verdict}"
    assert rep.register_count == 0
    assert rep.backtrace_depth == 0
    # 全空格也算空
    rep2 = qemugdb.classify_dump("   \n  \n")
    assert rep2.verdict == "NO_DATA", f"纯空白应判 NO_DATA，实际 {rep2.verdict}"
    print("  ✓ test_no_data passed")


# ---------------------------------------------------------------------------
# 测试 4：gdbstub 参数生成
# ---------------------------------------------------------------------------
def test_gdbstub_args():
    cfg = qemugdb.GdbStubConfig(gdb_port=1234, stop_at_start=True)
    args = cfg.qemu_args()
    # QEMU -s 等价 -gdb tcp::1234（两个冒号：tcp协议 + 空host + port）
    assert "-gdb" in args and "tcp::1234" in args, f"gdbstub 参数错误: {args}"
    assert "-S" in args, "首指令停应含 -S"

    cfg2 = qemugdb.GdbStubConfig(gdb_port=5678, stop_at_start=False)
    assert "tcp::5678" in cfg2.qemu_args()
    assert "-S" not in cfg2.qemu_args(), "stop_at_start=False 不应含 -S"
    print(f"  ✓ test_gdbstub_args passed ({args})")


# ---------------------------------------------------------------------------
# 测试 5：gdb batch 命令生成
# ---------------------------------------------------------------------------
def test_gdb_batch_commands():
    cmds = qemugdb.gdb_batch_commands(port=1234)
    assert "target remote localhost:1234" in cmds
    assert "continue" in cmds
    assert "info registers" in cmds
    assert "backtrace" in cmds
    assert "x/32i $pc" in cmds

    # 给 vmlinux → 加载符号
    cmds_sym = qemugdb.gdb_batch_commands(port=1234, vmlinux="/vmlinux.debug")
    assert "file /vmlinux.debug" in cmds_sym
    assert "add-symbol-file /vmlinux.debug" in cmds_sym
    print("  ✓ test_gdb_batch_commands passed")


# ---------------------------------------------------------------------------
# 测试 6：工具探测（不崩溃，结果取决于环境）
# ---------------------------------------------------------------------------
def test_probe_tools():
    av = qemugdb.probe_tools()
    assert isinstance(av, qemugdb.ToolAvailability)
    # 无论 gdb 有没有，结构必须完整
    assert "gdb" in av.to_dict() and "qemu" in av.to_dict()
    print(f"  ✓ test_probe_tools passed (gdb={av.gdb}, qemu={av.qemu})")


# ---------------------------------------------------------------------------
# 测试 7：CLI --classify 契约
# ---------------------------------------------------------------------------
def test_cli_classify():
    import tempfile
    with tempfile.NamedTemporaryFile(mode="w", suffix=".txt", delete=False) as f:
        f.write(DUMP_WITH_SYMBOLS)
        path = f.name
    try:
        r = subprocess.run(
            [sys.executable, "-m", "core.qemugdb", "--classify", path],
            capture_output=True, text=True,
            cwd=os.path.join(os.path.dirname(__file__), ".."),
            timeout=10,
        )
        assert r.returncode == 0, f"CLI 退出码应 0，实际 {r.returncode}，stderr={r.stderr[:200]}"
        assert "CAPTURED" in r.stdout, f"应输出 CAPTURED，实际:\n{r.stdout[:200]}"
        # JSON 形态可解析
        rj = subprocess.run(
            [sys.executable, "-m", "core.qemugdb", "--classify", path, "--json"],
            capture_output=True, text=True,
            cwd=os.path.join(os.path.dirname(__file__), ".."),
            timeout=10,
        )
        import json
        obj = json.loads(rj.stdout)
        assert obj["verdict"] == "CAPTURED"
        print(f"  ✓ test_cli_classify passed")
    finally:
        os.unlink(path)


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def main():
    tests = [
        test_captured_with_symbols,
        test_no_symbols,
        test_no_data,
        test_gdbstub_args,
        test_gdb_batch_commands,
        test_probe_tools,
        test_cli_classify,
    ]
    print(f"Running {len(tests)} qemugdb tests...\n")
    failed = 0
    for t in tests:
        try:
            t()
        except AssertionError as e:
            print(f"  ✗ {t.__name__} FAILED: {e}")
            failed += 1
        except Exception as e:
            print(f"  ✗ {t.__name__} ERROR: {type(e).__name__}: {e}")
            failed += 1
    print(f"\n{'='*40}")
    if failed:
        print(f"  {failed}/{len(tests)} tests FAILED")
        sys.exit(1)
    else:
        print(f"  All {len(tests)} tests passed ✓")
        sys.exit(0)


if __name__ == "__main__":
    main()
