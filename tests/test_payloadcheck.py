#!/usr/bin/env python3
"""
tests/test_payloadcheck.py — ISO 载荷截断校验器自测
=================================================================
用**手工构造的 ext4 superblock blob**驱动，不依赖 mkfs.ext4 / debugfs，
保证 CI 与任何环境结果一致（安装介质上没有这些工具）。

覆盖六类判定：
  1. 无截断 → HEALTHY
  2. ext4 截断落空闲区 → BENIGN_TRUNCATION（无害）
  3. ext4 截断覆盖已用数据 → FATAL_TRUNCATION
  4. 非 ext4（读不出 superblock）+ 缺失 → 保守 FATAL
  5. 读不出 ext4 字段（魔数/块大小异常）→ 降级
  6. 四坐标 + --shell 契约

运行： python3 tests/test_payloadcheck.py
"""

from __future__ import annotations

import os
import struct
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core import payloadcheck


# ---------------------------------------------------------------------------
# 手工造一个"看起来像 ext4"的 blob
# ---------------------------------------------------------------------------
def make_ext4_blob(block_size: int, total_blocks: int, free_blocks: int,
                   size_bytes: int) -> bytes:
    """构造 size_bytes 大小的 buffer，内嵌一个 offset=1024 的合法 ext4 superblock。

    块大小由 log 推算：block_size = 1024 << log_block_size
    """
    log_block_size = 0
    while (1024 << log_block_size) < block_size:
        log_block_size += 1

    buf = bytearray(size_bytes)
    sb = bytearray(1024)
    struct.pack_into("<i", sb, 4, total_blocks)      # s_blocks_count
    struct.pack_into("<i", sb, 12, free_blocks)      # s_free_blocks_count
    struct.pack_into("<i", sb, 24, log_block_size)   # s_log_block_size
    struct.pack_into("<H", sb, 56, 0xEF53)           # s_magic
    buf[1024:1024 + 1024] = sb
    return bytes(buf)


def _write(path: str, data: bytes) -> None:
    with open(path, "wb") as f:
        f.write(data)


# ---------------------------------------------------------------------------
# 测试 1：无截断 → HEALTHY
# ---------------------------------------------------------------------------
def test_healthy():
    # 实际大小 == 声明大小 → 无缺失
    tmp = tempfile.mkdtemp()
    blob = make_ext4_blob(block_size=4096, total_blocks=4096,
                          free_blocks=100, size_bytes=4096 * 4096)
    p = os.path.join(tmp, "rootfs.img")
    _write(p, blob)
    rep = payloadcheck.check_truncation(p, declared_bytes=len(blob))
    assert rep.verdict == "HEALTHY", f"无截断应判 HEALTHY，实际 {rep.verdict}"
    assert rep.actual == len(blob)
    print(f"  ✓ test_healthy passed (actual={rep.actual})")


# ---------------------------------------------------------------------------
# 测试 2：ext4 截断落空闲区 → BENIGN_TRUNCATION
# ---------------------------------------------------------------------------
def test_benign_truncation():
    # 设备只剩一半块，但已用块上界（total - free）≤ 设备可用块
    # total=4096, free=2000 → 已用=2096
    # 设备大小砍到 3000 块 → 设备可用块=3000 ≥ 2096 → 无害
    tmp = tempfile.mkdtemp()
    bs = 4096
    total, free = 4096, 2000
    full_size = bs * total
    actual_blocks = 3000
    actual_size = bs * actual_blocks
    buf = make_ext4_blob(block_size=bs, total_blocks=total,
                         free_blocks=free, size_bytes=full_size)
    p = os.path.join(tmp, "rootfs.img")
    _write(p, buf[:actual_size])   # 物理砍到 actual_size
    rep = payloadcheck.check_truncation(p, declared_bytes=full_size)
    assert rep.is_ext4, "应识别为 ext4"
    assert rep.fs_used_blocks == total - free
    assert rep.device_blocks == actual_blocks
    assert rep.verdict == "BENIGN_TRUNCATION", \
        f"已用{rep.fs_used_blocks}≤可用{rep.device_blocks} 应判无害，实际 {rep.verdict}"
    assert not rep.is_fatal
    print(f"  ✓ test_benign_truncation passed (used={rep.fs_used_blocks}, dev={rep.device_blocks})")


# ---------------------------------------------------------------------------
# 测试 3：ext4 截断覆盖已用数据 → FATAL
# ---------------------------------------------------------------------------
def test_fatal_truncation():
    # total=4096, free=2000 → 已用=2096
    # 设备砍到 1500 块 < 已用 2096 → 缺失区覆盖已分配数据 → 致命
    tmp = tempfile.mkdtemp()
    bs = 4096
    total, free = 4096, 2000
    full_size = bs * total
    actual_blocks = 1500
    actual_size = bs * actual_blocks
    buf = make_ext4_blob(block_size=bs, total_blocks=total,
                         free_blocks=free, size_bytes=full_size)
    p = os.path.join(tmp, "rootfs.img")
    _write(p, buf[:actual_size])
    rep = payloadcheck.check_truncation(p, declared_bytes=full_size)
    assert rep.verdict == "FATAL_TRUNCATION", \
        f"已用{rep.fs_used_blocks}>可用{rep.device_blocks} 应判致命，实际 {rep.verdict}"
    assert rep.is_fatal
    print(f"  ✓ test_fatal_truncation passed (used={rep.fs_used_blocks} > dev={rep.device_blocks})")


# ---------------------------------------------------------------------------
# 测试 4：非 ext4（魔数不对 / 读不出）+ 缺失 → 保守 FATAL
# ---------------------------------------------------------------------------
def test_non_ext4_truncation():
    tmp = tempfile.mkdtemp()
    # 全零 blob（魔数 = 0，不是 0xEF53），声明比实际大
    p = os.path.join(tmp, "nested.iso")
    _write(p, b"\x00" * 10000)
    rep = payloadcheck.check_truncation(p, declared_bytes=20000)
    # 全零不是合法 ext4（魔数不符），应保守判致命（无法证明缺失在空闲区）
    assert rep.is_ext4 is False, "全零 blob 不应识别为 ext4"
    assert rep.verdict == "FATAL_TRUNCATION", \
        f"非 ext4 + 缺失应保守判致命，实际 {rep.verdict}"
    assert rep.is_fatal
    print(f"  ✓ test_non_ext4_truncation passed (verdict={rep.verdict})")


# ---------------------------------------------------------------------------
# 测试 5：声明 < 实际（实际更大）→ 无缺失 → HEALTHY
# ---------------------------------------------------------------------------
def test_actual_larger_than_declared():
    tmp = tempfile.mkdtemp()
    p = os.path.join(tmp, "x.img")
    _write(p, b"\x00" * 5000)
    rep = payloadcheck.check_truncation(p, declared_bytes=3000)  # 声明比实际小
    assert rep.verdict == "HEALTHY", \
        f"实际≥声明 无缺失 应 HEALTHY，实际 {rep.verdict}"
    print("  ✓ test_actual_larger_than_declared passed")


# ---------------------------------------------------------------------------
# 测试 6：四坐标生成 + --shell 契约
# ---------------------------------------------------------------------------
def test_four_coordinates_and_shell():
    # 四坐标
    coord = payloadcheck.four_coordinates(
        host_os="ci-runner", iso_path="/x.iso",
        build_id="rc4", input_params="--no-qemu --mem=2048")
    assert "执行位置" in coord and "ci-runner" in coord
    assert "被测产物" in coord and "/x.iso" in coord
    assert "产物版本" in coord and "rc4" in coord
    assert "构建配置" in coord and "--no-qemu" in coord

    # shell 契约
    tmp = tempfile.mkdtemp()
    p = os.path.join(tmp, "y.img")
    _write(p, b"\x00" * 4096)
    rep = payloadcheck.check_truncation(p, declared_bytes=8192)
    env = payloadcheck.shell_env(rep)
    for key in ("PAYLOAD_VERDICT", "PAYLOAD_IS_FATAL", "PAYLOAD_MISSING",
                "PAYLOAD_IS_EXT4"):
        assert f"{key}=" in env, f"shell_env 应含 {key}"
    print("  ✓ test_four_coordinates_and_shell passed")


# ---------------------------------------------------------------------------
# 测试 7：CLI 退出码（HEALTHY=0, FATAL=1）
# ---------------------------------------------------------------------------
def test_cli_exit_codes():
    tmp = tempfile.mkdtemp()
    # FATAL：非 ext4 + 缺失
    fatal_path = os.path.join(tmp, "fatal.img")
    _write(fatal_path, b"\x00" * 1024)
    r1 = subprocess.run(
        [sys.executable, "-m", "core.payloadcheck", fatal_path, "2048"],
        capture_output=True, text=True,
        cwd=os.path.join(os.path.dirname(__file__), ".."))
    assert r1.returncode == 1, f"致命截断退出码应 1，实际 {r1.returncode}"

    # HEALTHY：无缺失
    ok_path = os.path.join(tmp, "ok.img")
    _write(ok_path, b"\x00" * 2048)
    r2 = subprocess.run(
        [sys.executable, "-m", "core.payloadcheck", ok_path, "2048"],
        capture_output=True, text=True,
        cwd=os.path.join(os.path.dirname(__file__), ".."))
    assert r2.returncode == 0, f"无缺失退出码应 0，实际 {r2.returncode}"
    print(f"  ✓ test_cli_exit_codes passed (fatal=1, ok=0)")


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def main():
    tests = [
        test_healthy,
        test_benign_truncation,
        test_fatal_truncation,
        test_non_ext4_truncation,
        test_actual_larger_than_declared,
        test_four_coordinates_and_shell,
        test_cli_exit_codes,
    ]
    print(f"Running {len(tests)} payloadcheck tests...\n")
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
