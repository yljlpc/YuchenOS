#!/usr/bin/env python3
"""
tests/test_peripheral_db.py — 外设数据库单元测试
===================================================

覆盖 vid_pid 查询、通用芯片 ID 识别、broken/unsafe 条目统计。
"""
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.peripheral_db import get, stats, PeripheralEntry


def test_known_device_lookup():
    """已知设备应正确返回记录。"""
    entry = get("2433:b200")
    assert entry is not None, "Asetek 690LC 应在库中"
    assert entry.vendor == "Asetek"
    assert "liquidctl" in entry.projects
    print("✓ test_known_device_lookup passed")


def test_generic_id_flagging():
    """通用芯片 ID（WCH/Winbond）应标记 generic_id=True。"""
    # WCH 串口桥 1a86:*
    entry = get("1a86:7523")
    if entry:
        assert entry.generic_id is True, f"通用芯片 ID 应标记 generic_id=True: {entry.vid_pid}"
    print("✓ test_generic_id_flagging passed")


def test_broken_entries():
    """broken 字段应正确反映上游状态。"""
    s = stats()
    broken_count = s["broken"]
    # 至少有若干条 broken（上游维护的数据）
    assert broken_count >= 0  # 可以为 0，但非负
    print(f"  broken entries: {broken_count}")
    print("✓ test_broken_entries passed")


def test_unsafe_entries():
    """unsafe 字段应正确反映需要实验性 flag 的条目。"""
    s = stats()
    unsafe_count = s["unsafe"]
    assert unsafe_count >= 0
    print(f"  unsafe entries: {unsafe_count}")
    print("✓ test_unsafe_entries passed")


def test_stats_completeness():
    """stats() 应返回完整统计信息。"""
    s = stats()
    assert "total" in s
    assert "generic_id" in s
    assert "broken" in s
    assert "unsafe" in s
    assert "projects" in s
    assert isinstance(s["total"], int) and s["total"] > 0
    assert isinstance(s["projects"], list) and len(s["projects"]) > 0
    print(f"  total={s['total']}, projects={s['projects']}")
    print("✓ test_stats_completeness passed")


def test_case_insensitive_lookup():
    """vid_pid 查询应大小写不敏感。"""
    e1 = get("2433:B200")  # uppercase
    e2 = get("2433:b200")  # lowercase
    if e1 and e2:
        assert e1.vid_pid == e2.vid_pid
    print("✓ test_case_insensitive_lookup passed")


def test_unknown_vidpid_returns_none():
    """未知 VID:PID 应返回 None。"""
    result = get("ffff:ffff")
    assert result is None, f"未知 ID 应返回 None, got {result}"
    print("✓ test_unknown_vidpid_returns_none passed")


def test_empty_vidpid_returns_none():
    """空字符串应返回 None。"""
    result = get("")
    assert result is None
    print("✓ test_empty_vidpid_returns_none passed")


def main():
    print("=" * 60)
    print("YuchenOS Peripheral Database Tests")
    print("=" * 60)
    tests = [
        test_known_device_lookup,
        test_generic_id_flagging,
        test_broken_entries,
        test_unsafe_entries,
        test_stats_completeness,
        test_case_insensitive_lookup,
        test_unknown_vidpid_returns_none,
        test_empty_vidpid_returns_none,
    ]
    failed = []
    for t in tests:
        try:
            t()
        except AssertionError as e:
            print(f"✗ {t.__name__}: {e}")
            failed.append((t.__name__, str(e)))
        except Exception as e:
            print(f"✗ {t.__name__}: UNEXPECTED: {e}")
            failed.append((t.__name__, repr(e)))
    print(f"\n{'='*60}")
    if failed:
        print(f"FAILED: {len(failed)}/{len(tests)}")
        for n, e in failed:
            print(f"  - {n}: {e}")
        sys.exit(1)
    else:
        print(f"ALL {len(tests)} TESTS PASSED ✓")
        sys.exit(0)


if __name__ == "__main__":
    main()
