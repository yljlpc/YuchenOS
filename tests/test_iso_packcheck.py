#!/usr/bin/env python3
"""
tests/test_iso_packcheck.py — ISO 打包侧预检自测
=================================================================
复用 payloadcheck 的手工 ext4 blob 造法，覆盖 7.4.0-rc4 的根因场景：
  1. 稀疏 ext4：物理小但逻辑（superblock 总块×块大小）大 → 按逻辑计 → 超容量
  2. 全在容量内 → OK
  3. 明显超容量 → OVER_CAPACITY
  4. 非 ext4 载荷 → 按物理大小估算（保守不漏判物理就超了的）
  5. 空目录 / 非法容量 → UNKNOWN
  6. shell 契约 + 报告
  7. CLI 退出码（OK=0, OVER=1, 非法=2）

运行： python3 tests/test_iso_packcheck.py
"""

from __future__ import annotations

import os
import struct
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core import iso_packcheck


def make_ext4_blob(block_size: int, total_blocks: int, free_blocks: int,
                   size_bytes: int) -> bytes:
    """构造 size_bytes 大小的 buffer，内嵌 offset=1024 的合法 ext4 superblock。
    刻意让 size_bytes < total_blocks*block_size 制造「物理比逻辑小」的稀疏场景。
    """
    log_block_size = 0
    while (1024 << log_block_size) < block_size:
        log_block_size += 1
    buf = bytearray(size_bytes)
    sb = bytearray(1024)
    struct.pack_into("<i", sb, 4, total_blocks)
    struct.pack_into("<i", sb, 12, free_blocks)
    struct.pack_into("<i", sb, 24, log_block_size)
    struct.pack_into("<H", sb, 56, 0xEF53)
    buf[1024:1024 + 1024] = sb
    return bytes(buf)


def _write(path: str, data: bytes) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)


def _make_tree(tmp: str, files: dict) -> str:
    """按 {relpath: bytes} 建 ISO 目录树。"""
    for rel, data in files.items():
        _write(os.path.join(tmp, "tree", rel), data)
    return os.path.join(tmp, "tree")


# ---------------------------------------------------------------------------
# 测试 1：稀疏 ext4 → 按逻辑尺寸计 → 超容量（7.4.0-rc4 根因）
# ---------------------------------------------------------------------------
def test_sparse_ext4_over_capacity():
    tmp = tempfile.mkdtemp()
    # ext4：块=4096，总块=4096 → 逻辑 16 MiB；但物理只写了 8 MiB
    bs, total = 4096, 4096
    logical = bs * total                # 16 MiB
    physical = bs * 2048               # 8 MiB（稀疏）
    tree = _make_tree(tmp, {
        "yuchen/rootfs.img": make_ext4_blob(bs, total, free_blocks=100,
                                            size_bytes=physical),
    })
    # 介质容量给 12 MiB（物理 8 MiB 够，但逻辑 16 MiB + 开销不够）
    cap = 12 * 1024 * 1024
    rep = iso_packcheck.check(tree, cap)
    assert rep.payloads[0].is_ext4, "应识别 ext4"
    assert rep.payloads[0].is_sparse, "物理<逻辑 应标 sparse"
    assert rep.payloads[0].effective_bytes == logical
    assert rep.verdict == "OVER_CAPACITY", \
        f"逻辑 {logical} 超介质 {cap} 应判超容量，实际 {rep.verdict}"
    assert rep.is_over
    print(f"  ✓ test_sparse_ext4_over_capacity passed (logical={logical}, cap={cap})")


# ---------------------------------------------------------------------------
# 测试 2：全在容量内 → OK
# ---------------------------------------------------------------------------
def test_ok_within_capacity():
    tmp = tempfile.mkdtemp()
    bs, total = 4096, 4096             # 逻辑 16 MiB
    logical = bs * total
    tree = _make_tree(tmp, {
        "yuchen/rootfs.img": make_ext4_blob(bs, total, 100, size_bytes=logical),
        "boot/bzimage": b"\x00" * (1024 * 1024),   # 1 MiB 非 ext4
    })
    cap = 32 * 1024 * 1024             # 32 MiB 足够
    rep = iso_packcheck.check(tree, cap)
    assert rep.verdict == "OK", f"全在容量内应 OK，实际 {rep.verdict}"
    assert not rep.is_over
    # 顺序不定（os.walk），按路径查具体载荷
    rfs = next(p for p in rep.payloads if p.path.endswith("rootfs.img"))
    assert rfs.effective_bytes == logical
    assert rep.margin_bytes > 0
    print(f"  ✓ test_ok_within_capacity passed (total={rep.estimated_total}, margin={rep.margin_bytes})")


# ---------------------------------------------------------------------------
# 测试 3：多个载荷累加超容量 → OVER_CAPACITY
# ---------------------------------------------------------------------------
def test_multiple_payloads_over():
    tmp = tempfile.mkdtemp()
    tree = _make_tree(tmp, {
        "a.img": b"\x00" * (8 * 1024 * 1024),
        "b.img": b"\x00" * (8 * 1024 * 1024),
        "c.img": b"\x00" * (8 * 1024 * 1024),
    })
    cap = 20 * 1024 * 1024             # 三个 8 MiB + 开销 > 20 MiB
    rep = iso_packcheck.check(tree, cap)
    assert rep.verdict == "OVER_CAPACITY"
    assert rep.is_over
    assert rep.worst in ("a.img", "b.img", "c.img") or rep.worst.endswith(".img")
    print(f"  ✓ test_multiple_payloads_over passed (est={rep.estimated_total}, cap={cap})")


# ---------------------------------------------------------------------------
# 测试 4：非 ext4 → 按物理大小保守估算
# ---------------------------------------------------------------------------
def test_non_ext4_uses_physical():
    tmp = tempfile.mkdtemp()
    tree = _make_tree(tmp, {
        "cpio.bin": b"\x00" * 1024,    # 非 ext4（魔数全零），物理=声明
    })
    rep = iso_packcheck.check(tree, 16 * 1024 * 1024)
    est = rep.payloads[0]
    assert est.is_ext4 is False
    assert est.declared_bytes == 1024, "非 ext4 声明=物理"
    assert rep.verdict == "OK"
    print("  ✓ test_non_ext4_uses_physical passed")


# ---------------------------------------------------------------------------
# 测试 5：空目录 / 非法容量 → UNKNOWN
# ---------------------------------------------------------------------------
def test_unknown_cases():
    tmp = tempfile.mkdtemp()
    empty = os.path.join(tmp, "empty")
    os.makedirs(empty)
    rep = iso_packcheck.check(empty, 10 * 1024 * 1024)
    assert rep.verdict == "UNKNOWN", "空目录应 UNKNOWN"
    rep2 = iso_packcheck.check(empty, 0)
    assert rep2.verdict == "UNKNOWN", "容量 0 应 UNKNOWN"
    print("  ✓ test_unknown_cases passed")


# ---------------------------------------------------------------------------
# 测试 6：shell 契约 + 报告
# ---------------------------------------------------------------------------
def test_shell_and_report():
    tmp = tempfile.mkdtemp()
    tree = _make_tree(tmp, {"x.img": b"\x00" * 4096})
    rep = iso_packcheck.check(tree, 8 * 1024 * 1024)
    env = iso_packcheck.shell_env(rep)
    for key in ("PCK_VERDICT", "PCK_IS_OVER", "PCK_MEDIA_CAPACITY",
                "PCK_EST_TOTAL", "PCK_MARGIN", "PCK_WORST"):
        assert f"{key}=" in env, f"shell_env 应含 {key}"
    report = iso_packcheck.format_report(rep)
    assert "介质容量" in report and "OK" in report
    print("  ✓ test_shell_and_report passed")


# ---------------------------------------------------------------------------
# 测试 7：CLI 退出码（OK=0, OVER=1, 非法=2）
# ---------------------------------------------------------------------------
def test_cli_exit_codes():
    tmp = tempfile.mkdtemp()
    tree = _make_tree(tmp, {"big.img": b"\x00" * (16 * 1024 * 1024)})
    base = os.path.join(os.path.dirname(__file__), "..")
    ok = subprocess.run(
        [sys.executable, "-m", "core.iso_packcheck", tree, "--media", str(32 * 1024 * 1024)],
        capture_output=True, text=True, cwd=base)
    assert ok.returncode == 0, f"OK 应退出 0，实际 {ok.returncode}: {ok.stderr}"

    over = subprocess.run(
        [sys.executable, "-m", "core.iso_packcheck", tree, "--media", str(8 * 1024 * 1024)],
        capture_output=True, text=True, cwd=base)
    assert over.returncode == 1, f"OVER 应退出 1，实际 {over.returncode}: {over.stderr}"

    bad = subprocess.run(
        [sys.executable, "-m", "core.iso_packcheck", tree],
        capture_output=True, text=True, cwd=base)
    assert bad.returncode == 2, f"未给介质 应退出 2，实际 {bad.returncode}"
    print(f"  ✓ test_cli_exit_codes passed (ok=0, over=1, bad=2)")


def main():
    tests = [
        test_sparse_ext4_over_capacity,
        test_ok_within_capacity,
        test_multiple_payloads_over,
        test_non_ext4_uses_physical,
        test_unknown_cases,
        test_shell_and_report,
        test_cli_exit_codes,
    ]
    print(f"Running {len(tests)} iso_packcheck tests...\n")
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
