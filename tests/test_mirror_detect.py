#!/usr/bin/env python3
"""
tests/test_mirror_detect.py — 介质来源识别单元测试
====================================================
覆盖 detect_media_source / get_protocol / is_remote / is_local。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.mirror_detect import MediaSource, detect_media_source, get_protocol, is_local, is_remote


def test_detect_local_existing():
    """现有本地路径应返回 LOCAL_FILE。"""
    assert detect_media_source("/etc/passwd") == MediaSource.LOCAL_FILE
    assert detect_media_source("/tmp/yuchenos.iso") == MediaSource.LOCAL_FILE
    print("✓ test_detect_local_existing passed")


def test_detect_nonexistent_local():
    """不存在的本地路径仍视为 LOCAL_FILE（调用方决定）。"""
    result = detect_media_source("/tmp/nonexistent_xyz_12345")
    assert result == MediaSource.LOCAL_FILE, f"Expected LOCAL_FILE, got {result}"
    print("✓ test_detect_nonexistent_local passed")


def test_detect_http_url():
    """HTTP/HTTPS URL 应返回 REMOTE_HTTP。"""
    assert detect_media_source("http://example.com/file.iso") == MediaSource.REMOTE_HTTP
    assert detect_media_source("https://mirrors.example.com/yuchenos.iso") == MediaSource.REMOTE_HTTP
    print("✓ test_detect_http_url passed")


def test_detect_ftp_url():
    """FTP URL 应返回 REMOTE_FTP。"""
    assert detect_media_source("ftp://mirror.example.com/yuchenos.iso") == MediaSource.REMOTE_FTP
    print("✓ test_detect_ftp_url passed")


def test_get_protocol():
    """get_protocol 应正确提取协议前缀。"""
    assert get_protocol("https://example.com") == "https"
    assert get_protocol("http://example.com") == "http"
    assert get_protocol("ftp://example.com") == "ftp"
    assert get_protocol("/local/path") == ""
    assert get_protocol("") == ""
    print("✓ test_get_protocol passed")


def test_is_remote():
    """is_remote 对 URL 应返回 True，对本地路径返回 False。"""
    assert is_remote("http://example.com") is True
    assert is_remote("https://example.com") is True
    assert is_remote("ftp://example.com") is True
    assert is_remote("/etc/passwd") is False
    assert is_remote("") is False
    print("✓ test_is_remote passed")


def test_is_local():
    """is_local：存在的本地路径返回 True，URL 返回 False。"""
    # 存在的路径
    assert is_local("/etc/passwd") is True
    # URL 或不存在路径
    assert is_local("http://example.com") is False
    assert is_local("/nonexistent_path_xyz") is False
    print("✓ test_is_local passed")


def main():
    print("=" * 60)
    print("YuchenOS Mirror Detect Module Tests")
    print("=" * 60)
    tests = [
        test_detect_local_existing,
        test_detect_nonexistent_local,
        test_detect_http_url,
        test_detect_ftp_url,
        test_get_protocol,
        test_is_remote,
        test_is_local,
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
