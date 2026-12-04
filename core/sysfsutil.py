#!/usr/bin/env python3
"""
core/sysfsutil.py — sysfs 读取公共工具
======================================

安装介质常年缺包，本模块只用标准库。被 core/ 各探测模块共享，
避免同一份「安全读 sysfs 小文件」在多个模块里各复制一份。

历史：diskhealth / multiboot / syscheck / peripheral 四个模块各自
实现过一字不差的 _read_file/_read，审计后收敛到这里。
"""

from __future__ import annotations

from pathlib import Path


def read_sysfs(path: str) -> str:
    """安全读取 sysfs 小文件，失败返回空串。

    sysfs 里读不到（权限/不存在/未枚举）都属正常现象，不该抛异常：
    探测类模块必须把「读不到」当数据而不是错误。
    """
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def read_first(paths: list[str]) -> str:
    """依次尝试多个路径，返回第一个非空内容（全部落空返回空串）。"""
    for p in paths:
        v = read_sysfs(p)
        if v:
            return v
    return ""
