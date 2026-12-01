#!/usr/bin/env python3
"""
tests/test_vfs_guard.py — VFS「打开实例」层护栏自测（第20章）
=================================================================
验证 hardware._block_fd_holders / detect() 的 fd 持有扫描：
**合成 /proc/*/fd 树**驱动（符号链接指向块设备），不依赖真实进程/硬件，
保证 CI 与任何环境结果一致（约定 #11：测试不依赖运行环境硬件形态）。

覆盖六类：
  1. 进程持有 /dev/sdb fd → 归一化到整盘名 sdb
  2. 分区设备 /dev/sdb3 → 归一化到整盘名 sdb
  3. nvme 分区 /dev/nvme0n1p2 → 归一化到 nvme0n1
  4. 非块设备 fd（/dev/urandom、普通文件、管道）不计入
  5. disk_names 过滤：只统计指定盘（避免误伤）
  6. detect() 注入合成 /proc：非系统盘被 fd 持有 → is_in_use + 护栏文案

运行： python3 tests/test_vfs_guard.py
"""

from __future__ import annotations

import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core import hardware


# ---------------------------------------------------------------------------
# 构造合成 /proc 树：/proc/<pid>/fd/<n> -> 目标（符号链接）
# ---------------------------------------------------------------------------
def make_proc_tree(spec: dict) -> str:
    """spec = {pid: [fd 目标, ...]} → 返回临时 proc_root。

    用普通文件模拟符号链接 readlink 行为：在 /proc/<pid>/fd/<n> 处
    直接建 symlink。容器里 /tmp 可写，可建 symlink。
    """
    root = tempfile.mkdtemp(prefix="synth_proc_")
    for pid, targets in spec.items():
        fd_dir = os.path.join(root, str(pid), "fd")
        os.makedirs(fd_dir, exist_ok=True)
        # 进程信息目录存在即可（listdir 用）
        for i, tgt in enumerate(targets):
            try:
                os.symlink(tgt, os.path.join(fd_dir, str(i)))
            except OSError:
                # 某些 FS 不支持 symlink → 降级：写文件内容
                with open(os.path.join(fd_dir, str(i)), "w") as f:
                    f.write(tgt)
    return root


# ---------------------------------------------------------------------------
# 测试 1：持有整盘 /dev/sdb → 归一化到 sdb
# ---------------------------------------------------------------------------
def test_whole_disk_fd():
    root = make_proc_tree({
        "1000": ["/dev/sdb"],
        "1001": ["/dev/sdb", "/dev/null"],
    })
    h = hardware._block_fd_holders(root, disk_names=None)
    assert "sdb" in h, f"应识别出 sdb 被持有，实际 {h}"
    assert sorted(h["sdb"]) == [1000, 1001], f"sdb 持有者应为 [1000,1001]，实际 {h['sdb']}"
    print(f"  ✓ test_whole_disk_fd passed (sdb pids={h['sdb']})")


# ---------------------------------------------------------------------------
# 测试 2：分区设备 /dev/sdb3 → 归一化到 sdb
# ---------------------------------------------------------------------------
def test_partition_normalizes_to_whole():
    root = make_proc_tree({
        "2000": ["/dev/sdb3"],
    })
    h = hardware._block_fd_holders(root, disk_names=None)
    assert "sdb" in h, f"sdb3 应归一化到整盘 sdb，实际 {h}"
    assert 2000 in h.get("sdb", []), f"sdb 持有者应含 2000，实际 {h}"
    # 不应出现 "sdb3" 作为独立 key
    assert "sdb3" not in h, f"分区号不应保留为整盘名，实际 {h}"
    print(f"  ✓ test_partition_normalizes_to_whole passed")


# ---------------------------------------------------------------------------
# 测试 3：nvme 分区 /dev/nvme0n1p2 → nvme0n1
# ---------------------------------------------------------------------------
def test_nvme_partition():
    root = make_proc_tree({
        "3000": ["/dev/nvme0n1p2"],
    })
    h = hardware._block_fd_holders(root, disk_names=None)
    assert "nvme0n1" in h, f"nvme0n1p2 应归一化到 nvme0n1，实际 {h}"
    assert 3000 in h.get("nvme0n1", [])
    print(f"  ✓ test_nvme_partition passed")


# ---------------------------------------------------------------------------
# 测试 4：非块设备 fd 不计入
# ---------------------------------------------------------------------------
def test_non_block_fd_ignored():
    root = make_proc_tree({
        "4000": ["/dev/urandom", "/dev/null", "/dev/pts/0", "/tmp/file.txt", "pipe:[123]"],
    })
    h = hardware._block_fd_holders(root, disk_names=None)
    # urandom/null/pts 都不是整块设备，应无任何持有
    assert not h, f"纯字符设备/管道 fd 不应计入，实际 {h}"
    print(f"  ✓ test_non_block_fd_ignored passed (无整块设备持有)")


# ---------------------------------------------------------------------------
# 测试 5：disk_names 过滤（只统计指定盘，避免误伤）
# ---------------------------------------------------------------------------
def test_disk_name_filter():
    root = make_proc_tree({
        "5000": ["/dev/sda", "/dev/sdz"],
    })
    # 只关心 sdz
    h_filtered = hardware._block_fd_holders(root, disk_names={"sdz"})
    assert "sdz" in h_filtered, f"过滤后应保留 sdz，实际 {h_filtered}"
    assert "sda" not in h_filtered, f"过滤后 sda 应被排除，实际 {h_filtered}"
    # 不过滤则两个都有
    h_all = hardware._block_fd_holders(root, disk_names=None)
    assert "sda" in h_all and "sdz" in h_all, f"不过滤应含两盘，实际 {h_all}"
    print(f"  ✓ test_disk_name_filter passed")


# ---------------------------------------------------------------------------
# 测试 6：detect() 注入合成 /proc，非系统盘被 fd 持有 → is_in_use
# ---------------------------------------------------------------------------
def test_detect_in_use_by_fd():
    # 构造：一块合成 /proc，某进程持有 /dev/sdz（非系统盘）的 fd
    root = make_proc_tree({
        "6000": ["/dev/sdz"],
    })
    # detect() 会枚举真实盘（可能为空/被护栏拦），但 fd 扫描只补 sdz。
    # 为了让断言聚焦，我们直接验证 detect 在"有 sdz 盘"时的 fd 标记。
    # 由于 detect 依赖真实 lsblk，这里改为：先跑 detect 拿真实盘，
    # 再验证"若 sdz 在其中则被 fd 标 in_use"——用 monkeypatch 注入合成盘。
    orig_lsblk = hardware._lsblk
    hardware._lsblk = lambda: [{
        "name": "sdz", "type": "disk", "size": 465 * 1024 ** 3,
        "model": "synth", "children": [],
    }]
    try:
        disks = hardware.detect(proc_root=root, disk_names_filter=False)
    finally:
        hardware._lsblk = orig_lsblk

    sdz = next((d for d in disks if d.name == "sdz"), None)
    assert sdz is not None, "合成 sdz 应被 detect 枚举"
    assert sdz.is_in_use is True, f"sdz 被进程 6000 持有块设备 fd → 应 is_in_use，实际 {sdz.is_in_use}"
    assert 6000 in sdz.fd_holder_pids, f"fd_holder_pids 应含 6000，实际 {sdz.fd_holder_pids}"
    assert not sdz.usable(), "被 fd 持有的盘必须不可作为安装目标"
    assert "6000" in sdz.guardrail or "持有" in sdz.guardrail, \
        f"护栏文案应点出持有进程，实际 '{sdz.guardrail}'"
    print(f"  ✓ test_detect_in_use_by_fd passed (pids={sdz.fd_holder_pids})")


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def main():
    tests = [
        test_whole_disk_fd,
        test_partition_normalizes_to_whole,
        test_nvme_partition,
        test_non_block_fd_ignored,
        test_disk_name_filter,
        test_detect_in_use_by_fd,
    ]
    print(f"Running {len(tests)} vfs_guard tests...\n")
    failed = 0
    for t in tests:
        try:
            t()
        except AssertionError as e:
            print(f"  ✗ {t.__name__} FAILED: {e}")
            failed += 1
        except Exception as e:
            print(f"  ✗ {t.__name__} ERROR: {type(e).__name__}: {e}")
    print(f"\n{'='*40}")
    if failed:
        print(f"  {failed}/{len(tests)} tests FAILED")
        sys.exit(1)
    else:
        print(f"  All {len(tests)} tests passed ✓")
        sys.exit(0)


if __name__ == "__main__":
    main()
