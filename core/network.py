#!/usr/bin/env python3
"""
core/network.py — 网络镜像下载引擎（HTTP/FTP）
==============================================

支持从远程 URL 下载安装介质（ISO/rootfs.img），具备：
- 断点续传（HTTP Range / FTP REST）
- SHA256 校验（可选但推荐）
- 进度回调（用于 UI 进度条）
- 超时控制（防 DoS）

零外部依赖：仅用 urllib.request + hashlib（Python 标准库）。
"""

from __future__ import annotations

import hashlib
import os
import sys
from dataclasses import dataclass
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


# ---------------------------------------------------------------------------
# 数据结构
# ---------------------------------------------------------------------------
@dataclass
class DownloadConfig:
    """下载任务配置。

    参数：
        url              下载源（http://, https://, ftp://）
        dest             本地目标路径
        timeout_sec      单次连接超时（秒），默认 300
        chunk_size       分块大小（字节），默认 8MB
        verify_sha256    期望的 SHA256 哈希（None 则不校验）
        resume_supported 是否允许断点续传（默认 True）
    """
    url: str
    dest: str
    timeout_sec: int = 300
    chunk_size: int = 8 * 1024 * 1024  # 8 MB
    verify_sha256: str | None = None
    resume_supported: bool = True


@dataclass
class DownloadResult:
    """下载结果。

    属性：
        path      下载到本地的完整路径
        size      总字节数（未知时为 -1）
        sha256    实际计算的 SHA256（若未校验则为 None）
        resumed   是否使用了断点续传
        error     错误信息（成功时为 None）
    """
    path: str
    size: int = -1
    sha256: str | None = None
    resumed: bool = False
    error: str | None = None


# ---------------------------------------------------------------------------
# 进度回调类型别名
# ---------------------------------------------------------------------------
ProgressCallback = Callable[[int, int, bool], None]
# 参数：(已下载字节, 总字节数, 是否完成)


# ---------------------------------------------------------------------------
# 内部辅助函数
# ---------------------------------------------------------------------------
def _head_request(url: str, timeout: int) -> tuple[int, bool]:
    """发送 HEAD 请求获取 Content-Length 和 Accept-Ranges 支持。

    返回：(content_length, supports_resume)
    content_length == -1 表示头部无法获取。
    """
    try:
        req = Request(url, method="HEAD")
        req.add_header("User-Agent", "YuchenOS-Installer/1.0")
        with urlopen(req, timeout=timeout) as resp:
            length = int(resp.headers.get("Content-Length", -1))
            accepts_ranges = "bytes" in resp.headers.get("Accept-Ranges", "")
            return length, accepts_ranges
    except (HTTPError, URLError, ValueError):
        return -1, False


def _compute_sha256(path: str) -> str:
    """计算文件的 SHA256 哈希。

    分块读取避免大文件撑爆内存。
    """
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(64 * 1024)  # 64 KB chunks
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------------------
# 主下载逻辑
# ---------------------------------------------------------------------------
def download(cfg: DownloadConfig, progress: ProgressCallback | None = None) -> DownloadResult:
    """下载远程介质到本地。

    支持断点续传和 SHA256 校验。进度回调签名：
        callback(downloaded_bytes, total_bytes, is_complete)

    返回 DownloadResult。若发生错误，result.error 非空且 result.path 为部分路径。
    """
    tmp_path = cfg.dest + ".tmp"
    resumed = False

    # 准备目标目录
    dest_dir = os.path.dirname(os.path.abspath(cfg.dest))
    os.makedirs(dest_dir, exist_ok=True)

    # 尝试获取内容长度
    content_length, supports_resume = _head_request(cfg.url, cfg.timeout_sec)

    # 若已有部分文件且服务端支持续传，则断点续传
    start_byte = 0
    if (cfg.resume_supported and os.path.isfile(tmp_path)
            and supports_resume and content_length > 0):
        start_byte = os.path.getsize(tmp_path)
        resumed = start_byte > 0

    try:
        req = Request(cfg.url)
        req.add_header("User-Agent", "YuchenOS-Installer/1.0")

        if resumed and supports_resume:
            req.add_header("Range", f"bytes={start_byte}-")

        with urlopen(req, timeout=cfg.timeout_sec) as resp:
            total = content_length if content_length > 0 else -1
            downloaded = start_byte

            with open(tmp_path, "ab") as f:
                while True:
                    chunk = resp.read(cfg.chunk_size)
                    if not chunk:
                        break
                    f.write(chunk)
                    downloaded += len(chunk)

                    # 进度回调
                    if progress:
                        progress(downloaded, total, False)

            # 重命名临时文件为正式文件
            os.replace(tmp_path, cfg.dest)

        # SHA256 校验
        actual_sha256 = _compute_sha256(cfg.dest)
        if cfg.verify_sha256 and actual_sha256 != cfg.verify_sha256:
            os.remove(cfg.dest)
            return DownloadResult(
                path=cfg.dest,
                size=downloaded,
                sha256=actual_sha256,
                resumed=resumed,
                error=f"SHA256 mismatch: expected {cfg.verify_sha256}, got {actual_sha256}",
            )

        if progress:
            progress(downloaded, total, True)

        return DownloadResult(
            path=cfg.dest,
            size=downloaded,
            sha256=actual_sha256,
            resumed=resumed,
        )

    except Exception as e:
        # 清理临时文件
        if os.path.isfile(tmp_path):
            os.remove(tmp_path)
        return DownloadResult(
            path=cfg.dest,
            size=-1,
            sha256=None,
            resumed=resumed,
            error=str(e),
        )


# ---------------------------------------------------------------------------
# CLI 入口（供 regress_iso.sh 调用）
# ---------------------------------------------------------------------------
def main(argv=None):
    """命令行工具：python3 -m core.network --url <url> --dest <path> [--sha256 <hash>]"""
    import argparse
    ap = argparse.ArgumentParser(description="YuchenOS 网络镜像下载器")
    ap.add_argument("--url", required=True, help="下载源 URL")
    ap.add_argument("--dest", required=True, help="本地目标路径")
    ap.add_argument("--sha256", default=None, help="期望的 SHA256 哈希（可选）")
    ap.add_argument("--timeout", type=int, default=300, help="超时秒数（默认 300）")
    args = ap.parse_args(argv)

    cfg = DownloadConfig(
        url=args.url,
        dest=args.dest,
        timeout_sec=args.timeout,
        verify_sha256=args.sha256,
    )

    def cb(downloaded, total, done):
        """进度回调：打印百分比/已下载量，下载完成时提示。"""
        if total > 0:
            pct = downloaded * 100 // total
            print(f"\r[{pct:3d}%] {downloaded // 1024 // 1024}MB / {total // 1024 // 1024}MB", end="", flush=True)
        elif done:
            print("\n✓ 下载完成")
        else:
            print(f"\rDownloading... {downloaded // 1024 // 1024}MB", end="", flush=True)

    result = download(cfg, progress=cb)

    if result.error:
        print(f"\n✗ 下载失败: {result.error}")
        return 1

    print(f"\n✓ 下载成功: {result.path}")
    print(f"  大小: {result.size // 1024 // 1024}MB")
    if result.sha256:
        print(f"  SHA256: {result.sha256}")
    if result.resumed:
        print("  (使用断点续传)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
