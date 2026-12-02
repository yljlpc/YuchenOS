#!/usr/bin/env python3
"""
core/mirror_detect.py — 介质来源自动识别
========================================

根据路径或 URL 自动判断是本地文件、HTTP 还是 FTP，
为下载引擎或本地处理分支提供路由。
"""

from __future__ import annotations

import os
from enum import Enum


class MediaSource(Enum):
    """介质来源类型。"""
    LOCAL_FILE = "local"
    REMOTE_HTTP = "http"
    REMOTE_FTP = "ftp"
    UNKNOWN = "unknown"


def detect_media_source(path_or_url: str) -> MediaSource:
    """识别输入是本地文件、HTTP URL 还是 FTP URL。

    参数：
        path_or_url : 本地路径或 URL

    返回：
        MediaSource 枚举值

    异常：
        ValueError : 无法识别的来源
    """
    if path_or_url.startswith("http://") or path_or_url.startswith("https://"):
        return MediaSource.REMOTE_HTTP
    elif path_or_url.startswith("ftp://"):
        return MediaSource.REMOTE_FTP
    elif os.path.isfile(path_or_url):
        return MediaSource.LOCAL_FILE
    else:
        # 尝试作为路径（即使不存在也可能有效，由调用方决定）
        return MediaSource.LOCAL_FILE


def get_protocol(url: str) -> str:
    """提取 URL 协议前缀（http/https/ftp）。

    返回空字符串表示非 URL。
    """
    if url.startswith("https://"):
        return "https"
    elif url.startswith("http://"):
        return "http"
    elif url.startswith("ftp://"):
        return "ftp"
    return ""


def is_remote(url: str) -> bool:
    """判断是否为远程 URL（HTTP/HTTPS/FTP）。"""
    return get_protocol(url) != ""


def is_local(path: str) -> bool:
    """判断是否为本地文件系统路径。"""
    return not is_remote(path) and os.path.exists(path)
