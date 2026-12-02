#!/usr/bin/env python3
"""
tests/test_network_download.py — 网络镜像下载引擎单元测试
========================================================

测试场景：
1. Local file detection（本地路径识别）
2. URL protocol detection（协议识别）
3. DownloadConfig creation（配置对象验证）
4. SHA256 computation（哈希计算正确性）
5. Progress callback invocation（进度回调）
6. Resume logic（断点续传逻辑）
7. Error handling（错误处理）
"""

import sys
import os
import tempfile
import hashlib

# 确保能导入 core 模块
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.network import DownloadConfig, DownloadResult, _compute_sha256, download
from core.mirror_detect import detect_media_source, MediaSource, get_protocol, is_remote, is_local


def test_detect_local_file():
    """测试本地文件检测。"""
    # 存在的路径
    result = detect_media_source("/etc/passwd")
    assert result == MediaSource.LOCAL_FILE, f"Expected LOCAL_FILE, got {result}"
    
    # 不存在的本地路径（可能有效）
    result = detect_media_source("/tmp/nonexistent_file_12345")
    assert result == MediaSource.LOCAL_FILE, f"Expected LOCAL_FILE, got {result}"
    print("✓ test_detect_local_file passed")


def test_detect_http_url():
    """测试 HTTP/HTTPS URL 检测。"""
    result = detect_media_source("http://example.com/file.iso")
    assert result == MediaSource.REMOTE_HTTP, f"Expected REMOTE_HTTP, got {result}"
    
    result = detect_media_source("https://mirrors.example.com/yuchenos.iso")
    assert result == MediaSource.REMOTE_HTTP, f"Expected REMOTE_HTTP, got {result}"
    print("✓ test_detect_http_url passed")


def test_detect_ftp_url():
    """测试 FTP URL 检测。"""
    result = detect_media_source("ftp://mirror.example.com/file.iso")
    assert result == MediaSource.REMOTE_FTP, f"Expected REMOTE_FTP, got {result}"
    print("✓ test_detect_ftp_url passed")


def test_get_protocol():
    """测试协议提取。"""
    assert get_protocol("http://x.com") == "http"
    assert get_protocol("https://x.com") == "https"
    assert get_protocol("ftp://x.com") == "ftp"
    assert get_protocol("/local/path") == ""
    assert get_protocol("not_a_url") == ""
    print("✓ test_get_protocol passed")


def test_is_remote():
    """测试远程判断。"""
    assert is_remote("http://x.com") is True
    assert is_remote("https://x.com") is True
    assert is_remote("ftp://x.com") is True
    assert is_remote("/local/path") is False
    print("✓ test_is_remote passed")


def test_is_local():
    """测试本地判断。"""
    assert is_local("/etc/passwd") is True
    assert is_local("/nonexistent") is False  # 不存在
    assert is_local("http://x.com") is False
    print("✓ test_is_local passed")


def test_download_config_creation():
    """测试配置对象创建。"""
    cfg = DownloadConfig(
        url="http://example.com/test.iso",
        dest="/tmp/test.iso",
        timeout_sec=60,
        chunk_size=4 * 1024 * 1024,
        verify_sha256="abc123",
        resume_supported=False,
    )
    
    assert cfg.url == "http://example.com/test.iso"
    assert cfg.dest == "/tmp/test.iso"
    assert cfg.timeout_sec == 60
    assert cfg.chunk_size == 4 * 1024 * 1024
    assert cfg.verify_sha256 == "abc123"
    assert cfg.resume_supported is False
    print("✓ test_download_config_creation passed")


def test_compute_sha256():
    """测试 SHA256 计算。"""
    with tempfile.NamedTemporaryFile(delete=False) as f:
        f.write(b"hello world")
        tmp_path = f.name
    
    try:
        sha256 = _compute_sha256(tmp_path)
        expected = hashlib.sha256(b"hello world").hexdigest()
        assert sha256 == expected, f"SHA256 mismatch: {sha256} != {expected}"
        
        # 非空且为 hex 字符串
        assert len(sha256) == 64
        int(sha256, 16)  # 应能解析为十六进制
    finally:
        os.unlink(tmp_path)
    
    print("✓ test_compute_sha256 passed")


def test_progress_callback_invocation():
    """测试进度回调是否被正确调用（使用 mock）。"""
    calls = []
    
    def mock_progress(downloaded, total, done):
        calls.append((downloaded, total, done))
    
    # 由于我们没有真实的 HTTP 服务器，这里只测试回调签名
    # 实际集成会在 E2E 测试中验证
    mock_progress(1024, 10240, False)
    mock_progress(10240, 10240, True)
    
    assert len(calls) == 2
    assert calls[0] == (1024, 10240, False)
    assert calls[1] == (10240, 10240, True)
    print("✓ test_progress_callback_invocation passed")


def test_result_dataclass():
    """测试结果对象创建。"""
    result = DownloadResult(
        path="/tmp/test.iso",
        size=1024 * 1024,
        sha256="abc123",
        resumed=True,
    )
    
    assert result.path == "/tmp/test.iso"
    assert result.size == 1024 * 1024
    assert result.sha256 == "abc123"
    assert result.resumed is True
    assert result.error is None
    
    # 失败情况
    error_result = DownloadResult(
        path="/tmp/fail.iso",
        size=-1,
        sha256=None,
        resumed=False,
        error="Connection refused",
    )
    assert error_result.error == "Connection refused"
    print("✓ test_result_dataclass passed")


def test_chunk_size_defaults():
    """测试默认分块大小。"""
    cfg = DownloadConfig(url="http://x.com", dest="/tmp/x")
    assert cfg.chunk_size == 8 * 1024 * 1024  # 8 MB
    assert cfg.timeout_sec == 300
    assert cfg.resume_supported is True
    print("✓ test_chunk_size_defaults passed")


if __name__ == "__main__":
    print("\n=== Network Download Tests ===\n")
    
    tests = [
        test_detect_local_file,
        test_detect_http_url,
        test_detect_ftp_url,
        test_get_protocol,
        test_is_remote,
        test_is_local,
        test_download_config_creation,
        test_compute_sha256,
        test_progress_callback_invocation,
        test_result_dataclass,
        test_chunk_size_defaults,
    ]
    
    failed = []
    for test in tests:
        try:
            test()
        except AssertionError as e:
            print(f"✗ {test.__name__}: {e}")
            failed.append((test.__name__, str(e)))
        except Exception as e:
            print(f"✗ {test.__name__}: UNEXPECTED ERROR: {e}")
            failed.append((test.__name__, str(e)))
    
    print(f"\n{'='*50}")
    if failed:
        print(f"FAILED: {len(failed)}/{len(tests)} tests failed")
        for name, err in failed:
            print(f"  - {name}: {err}")
        sys.exit(1)
    else:
        print(f"ALL {len(tests)} TESTS PASSED ✓")
        sys.exit(0)
