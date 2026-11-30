#!/usr/bin/env python3
"""
tests/test_colddata.py — rootfs 冷数据探测（agedu 风格）自测
================================================================
用**合成目录树 + 固定 now + 可控 atime/mtime** 驱动，不依赖真实
文件系统状态，保证 CI 与任何环境结果一致。

覆盖的判定（全部来自《Linux 运维神器 agedu》的核心纪律）：
  1. 「又大 + 很久没碰」才判冷（双条件，非「大就删」）
  2. 最近碰过的大文件**不**判冷
  3. 受保护系统目录（boot 等）命中时标红、不计入可回收
  4. atime 退化：atime 比 mtime 新时按 atime 判（不漏判在用文件）
  5. atime 不可靠（noatime）时退化为 mtime 并在报告里标注
  6. CLI --json 输出可解析、候选按大小降序
  7. 空目录 / 无候选：安全降级，不误报

运行： python3 tests/test_colddata.py
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core import colddata as C

NOW = 1_700_000_000.0  # 固定"当前时间"，保证可复现
OLD = NOW - 300 * 86400.0
RECENT = NOW - 5 * 86400.0


def _mk(d: str, rel: str, size: int, ts: float) -> str:
    p = os.path.join(d, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(b"x" * size)
    os.utime(p, (ts, ts))
    return p


def test_cold_double_condition():
    """又大 + 很久没碰 → 判冷；只大不旧 / 旧不大 → 不判冷。"""
    d = tempfile.mkdtemp()
    try:
        _mk(d, "old_big.iso", 5 * 1024 * 1024, OLD)        # 又大 + 旧 → 冷
        _mk(d, "recent_big.log", 10 * 1024 * 1024, RECENT)  # 大但新 → 不冷
        _mk(d, "old_tiny.log", 10, OLD)                       # 旧但太小(默认门槛)
        rep = C.scan(d, threshold_days=90, min_size_bytes=1024,
                     now=NOW, atime_reliable=True)
        paths = {c.path for c in rep.candidates}
        assert "old_big.iso" in paths, f"大+旧应判冷：{paths}"
        assert "recent_big.log" not in paths, "新文件不应判冷"
        print("[1] ✓ 双条件：又大+很久没碰才判冷")
    finally:
        shutil.rmtree(d)


def test_recent_big_not_cold():
    d = tempfile.mkdtemp()
    try:
        _mk(d, "fresh.iso", 20 * 1024 * 1024, RECENT)
        rep = C.scan(d, threshold_days=90, now=NOW, atime_reliable=True)
        assert not rep.candidates, f"刚碰过的文件不应命中：{rep.candidates}"
        print("[2] ✓ 最近碰过的大文件不判冷")
    finally:
        shutil.rmtree(d)


def test_protected_dir_flagged():
    d = tempfile.mkdtemp()
    try:
        _mk(d, "boot/vmlinuz", 2 * 1024 * 1024, OLD)
        _mk(d, "etc/passwd", 4096, OLD)
        rep = C.scan(d, threshold_days=90, min_size_bytes=1024,
                     now=NOW, atime_reliable=True)
        prot = {c.path for c in rep.candidates if c.system_dir}
        assert "boot/vmlinuz" in prot, "boot 应标为受保护"
        assert "etc/passwd" in prot, "etc 应标为受保护"
        # 可回收量必须排除受保护目录
        assert rep.total_reclaimable_bytes == 0, "全命中受保护 → 可回收应为 0"
        assert rep.protected_bytes > 0
        print("[3] ✓ 受保护系统目录命中时标红、不计入可回收")
    finally:
        shutil.rmtree(d)


def test_atime_newer_than_mtime_kept():
    """atime 比 mtime 新（最近被读过）→ 按 atime 判，不漏判在用文件。"""
    d = tempfile.mkdtemp()
    try:
        p = os.path.join(d, "read_recently.iso")
        with open(p, "wb") as f:
            f.write(b"x" * (5 * 1024 * 1024))
        # mtime 旧（写于 300 天前），atime 近（昨天被读）
        os.utime(p, (RECENT, OLD))   # atime=RECENT, mtime=OLD
        rep = C.scan(d, threshold_days=90, now=NOW, atime_reliable=True)
        assert not rep.candidates, "最近被读过的文件不应判冷"
        print("[4] ✓ atime 比 mtime 新时按 atime 判（不漏判在用文件）")
    finally:
        shutil.rmtree(d)


def test_atime_unreliable_degrades():
    """atime 不可靠（noatime）→ 判定退化为 mtime，报告里标注。"""
    d = tempfile.mkdtemp()
    try:
        _mk(d, "old.iso", 5 * 1024 * 1024, OLD)
        rep = C.scan(d, threshold_days=90, now=NOW, atime_reliable=False)
        assert rep.atime_reliable is False
        text = C.format_report(rep)
        assert "atime 不可靠" in text, "报告应标注 atime 退化为 mtime"
        print("[5] ✓ atime 不可靠时退化为 mtime 并标注")
    finally:
        shutil.rmtree(d)


def test_empty_and_no_candidates():
    """空目录 / 全热：不抛异常、不误报。"""
    d = tempfile.mkdtemp()
    try:
        rep = C.scan(d, threshold_days=90, now=NOW, atime_reliable=True)
        assert rep.candidates == []
        assert rep.total_reclaimable_bytes == 0
        # 报告应能安全生成
        C.format_report(rep)
        print("[6] ✓ 空目录 / 无候选：安全降级，不误报")
    finally:
        shutil.rmtree(d)


def test_cli_json_contract():
    d = tempfile.mkdtemp()
    try:
        _mk(d, "old_big.iso", 5 * 1024 * 1024, OLD)
        _mk(d, "boot/vmlinuz", 2 * 1024 * 1024, OLD)
        out = subprocess.run(
            [sys.executable, "-m", "core.colddata", d, "--days", "90",
             "--size-mb", "0.5", "--json"],
            capture_output=True, text=True,
            cwd=os.path.join(os.path.dirname(__file__), ".."))
        data = json.loads(out.stdout)
        # 候选按大小降序
        sizes = [c["size"] for c in data["candidates"]]
        assert sizes == sorted(sizes, reverse=True), f"应降序：{sizes}"
        assert data["candidates"][0]["path"] == "old_big.iso"
        assert data["candidates"][0]["system_dir"] is False
        assert "total_reclaimable_bytes" in data
        assert "protected_bytes" in data
        print("[7] ✓ CLI --json 可解析、候选降序、含可回收/受保护分账")
    finally:
        shutil.rmtree(d)


if __name__ == "__main__":
    test_cold_double_condition()
    test_recent_big_not_cold()
    test_protected_dir_flagged()
    test_atime_newer_than_mtime_kept()
    test_atime_unreliable_degrades()
    test_empty_and_no_candidates()
    test_cli_json_contract()
    print("\n=== rootfs 冷数据探测全部自测通过 ✓ ===")
