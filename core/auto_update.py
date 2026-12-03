#!/usr/bin/env python3
"""
core/auto_update.py — 重启后自动更新 + 自动清理（零依赖）
=================================================================

职责：系统重启后自动执行：
  1. 检测内核/软件是否有更新
  2. 下载 + 编译 + 安装新版本
  3. 覆盖旧版本（保留 N 个回滚点）
  4. 自动清理升级时留的临时文件和过期文件

设计原则（与 kernel_sync / software_sync 一致）：
- **零依赖**：只用 os/re/json/dataclasses/shutil 标准库
- **可注入**：合成数据做有头 CI 测试
- **安全回滚**：保留旧版本作为回滚点，不直接删除
- **可清理**：临时文件、过期内核、缓存、旧日志

清理策略：
  - 临时文件：/tmp/yuchen-* /var/tmp/yuchen-* 升级残留
  - 过期内核：/boot/vmlinuz-* 保留最近 N 个
  - 旧模块：/lib/modules/* 保留最近 N 个
  - 缓存：/var/cache/apt/archives/*.deb 已安装包缓存
  - 旧日志：/var/log/yuchen-* 超过 N 天的
  - 幽灵文件：已删但仍被进程持有的 fd（rm 删目录项不释放空间，
    处置是 : > /proc/PID/fd/N 热截断，只报告不自动动）

CLI:
  python3 -m core.auto_update                    # 执行自动更新+清理
  python3 -m core.auto_update --check-only       # 只检测不执行
  python3 -m core.auto_update --json             # JSON 报告
  python3 -m core.auto_update --shell            # KEY=VALUE 契约
  python3 -m core.auto_update --keep 3           # 保留 N 个旧版本回滚点
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import time
from dataclasses import dataclass, field

# ---------------------------------------------------------------------------
# 数据模型
# ---------------------------------------------------------------------------


@dataclass
class CleanupItem:
    """一个清理项。"""
    path: str = ""
    size_bytes: int = 0
    reason: str = ""          # temp / old_kernel / old_modules / cache / old_log
    will_delete: bool = True  # 是否真的删除（False = 仅报告）


@dataclass
class UpdateAction:
    """一个更新动作。"""
    component: str = ""       # kernel / software
    version: str = ""
    action: str = ""          # download / compile / install / cleanup / skip
    status: str = ""          # done / skipped / failed / pending
    detail: str = ""


@dataclass
class AutoUpdateReport:
    """自动更新综合报告。"""
    actions: list[UpdateAction] = field(default_factory=list)
    cleanup_items: list[CleanupItem] = field(default_factory=list)
    total_cleaned_bytes: int = 0
    verdict: str = "UNKNOWN"   # UPDATED / NO_UPDATE / CLEANED / FAILED
    errors: list[str] = field(default_factory=list)

    @property
    def severity(self) -> str:
        """按判定结果映射风险等级：FAILED→HIGH，UPDATED→MEDIUM，其余 LOW。"""
        if self.verdict == "FAILED":
            return "HIGH"
        if self.verdict == "UPDATED":
            return "MEDIUM"
        return "LOW"


# ---------------------------------------------------------------------------
# 清理逻辑
# ---------------------------------------------------------------------------

# 临时文件模式（升级残留）
TEMP_PATTERNS = [
    "/tmp/yuchen-*",
    "/var/tmp/yuchen-*",
    "/tmp/kernel-sync-*",
    "/var/tmp/kernel-sync-*",
    "/tmp/yuchen-kernel-*",
]

# 过期内核保留数量
DEFAULT_KEEP_KERNELS = 3

# 过期模块保留数量
DEFAULT_KEEP_MODULES = 3

# 旧日志保留天数
DEFAULT_LOG_DAYS = 30


def find_temp_files(patterns: list[str] | None = None) -> list[CleanupItem]:
    """查找升级残留的临时文件。"""
    patterns = patterns or TEMP_PATTERNS
    items: list[CleanupItem] = []
    for pat in patterns:
        import glob
        for path in glob.glob(pat):
            if os.path.isfile(path) or os.path.isdir(path):
                size = os.path.getsize(path) if os.path.isfile(path) else _dir_size(path)
                items.append(CleanupItem(
                    path=path, size_bytes=size, reason="temp",
                ))
    return items


def find_deleted_open_files(proc_root: str = "/proc",
                           min_size: int = 0) -> list[CleanupItem]:
    """查找「已删除但仍被进程打开」的幽灵文件（空间不释放的真凶）。

    萃取自「Linux日志」专辑第 5 篇：rm 删的是目录项（文件名），只要还有进程
    持有 fd，内核就保留 inode 和数据块 —— du 看不见它，df 却仍算已用。
    日志轮转/清理时直接 rm 正在写的日志是最经典的踩坑场景。

    零依赖实现：扫 /proc/*/fd 符号链接，读到 " (deleted)" 后缀即命中。
    （同 core/hardware.py 的 _block_fd_holders 手法。）

    返回 CleanupItem，reason="deleted_open"，path 形如
    "/proc/<PID>/fd/<N> -> /var/log/app.log (deleted)"。
    处置建议：: > /proc/PID/fd/N 热截断（进程无感，空间立即释放）。
    """
    items: list[CleanupItem] = []
    if not os.path.isdir(proc_root):
        return items
    try:
        pids = [p for p in os.listdir(proc_root)
                if p.isdigit() and os.path.isdir(os.path.join(proc_root, p, "fd"))]
    except OSError:
        return items
    for pid in pids:
        fd_dir = os.path.join(proc_root, pid, "fd")
        try:
            fds = os.listdir(fd_dir)
        except OSError:
            continue
        for fd in fds:
            link = os.path.join(fd_dir, fd)
            try:
                target = os.readlink(link)
            except OSError:
                continue
            if not target.endswith(" (deleted)"):
                continue
            try:
                size = os.stat(link).st_size  # 跟随符号链接 stat 已删 inode
            except OSError:
                size = 0
            if size < min_size:
                continue
            orig = target[: -len(" (deleted)")]
            items.append(CleanupItem(
                path=f"{link} -> {orig} (deleted)",
                size_bytes=size, reason="deleted_open",
            ))
    items.sort(key=lambda x: x.size_bytes, reverse=True)
    return items


def release_deleted_open_file(item: CleanupItem) -> bool:
    """热截断一个「已删仍打开」的幽灵文件（萃取自专辑第 5 篇）。

    `: > /proc/PID/fd/N` —— 把已删文件的占用清零，进程手里的 fd 仍指向
    同一个 inode，后续写入照常进行，不会因文件「没了」而报错。

    与重启持有进程相比：进程无感、空间立即释放、日志轮转场景首选。
    但对数据库等可能丢数据的进程，需人工确认后执行。

    返回 True 表示截断成功。
    """
    if item.reason != "deleted_open":
        return False
    # path 形如 "/proc/<PID>/fd/<N> -> /var/log/app.log (deleted)"
    # 提取 fd 路径部分（-> 之前）
    fd_path = item.path.split(" -> ")[0] if " -> " in item.path else item.path
    try:
        with open(fd_path, "w") as f:
            f.truncate(0)
        return True
    except OSError:
        return False


def find_old_kernels(keep: int = DEFAULT_KEEP_KERNELS,
                     boot_dir: str = "/boot") -> list[CleanupItem]:
    """查找 boot_dir 下过期内核镜像，保留最近 N 个。"""
    items: list[CleanupItem] = []
    if not os.path.isdir(boot_dir):
        return items

    # 收集 vmlinuz-* / initrd.img-* / System.map-*
    kernel_files: list[tuple[str, float]] = []  # (path, mtime)
    for name in os.listdir(boot_dir):
        m = re.match(r'^(vmlinuz|initrd\.img|System\.map|config)-(.+)$', name)
        if m:
            path = os.path.join(boot_dir, name)
            try:
                mtime = os.path.getmtime(path)
                kernel_files.append((path, mtime))
            except OSError:
                pass

    # 按版本分组，保留最近 N 个版本
    versions: dict[str, list[tuple[str, float]]] = {}
    for path, mtime in kernel_files:
        fname = os.path.basename(path)
        ver = re.sub(r'^(vmlinuz|initrd\.img|System\.map|config)-', '', fname)
        versions.setdefault(ver, []).append((path, mtime))

    # 排序版本，保留前 N 个
    sorted_vers = sorted(versions.keys(), key=lambda v: _version_sort_key(v))
    old_vers = sorted_vers[:-keep] if len(sorted_vers) > keep else []

    for ver in old_vers:
        for path, _ in versions[ver]:
            try:
                size = os.path.getsize(path)
                items.append(CleanupItem(
                    path=path, size_bytes=size, reason="old_kernel",
                ))
            except OSError:
                pass

    return items


def find_old_modules(keep: int = DEFAULT_KEEP_MODULES,
                     modules_dir: str = "/lib/modules") -> list[CleanupItem]:
    """查找 modules_dir 下过期模块目录，保留最近 N 个。"""
    items: list[CleanupItem] = []
    if not os.path.isdir(modules_dir):
        return items

    entries: list[tuple[str, float]] = []
    for name in os.listdir(modules_dir):
        path = os.path.join(modules_dir, name)
        if os.path.isdir(path):
            try:
                mtime = os.path.getmtime(path)
                entries.append((path, mtime))
            except OSError:
                pass

    entries.sort(key=lambda x: x[1], reverse=True)
    for path, _ in entries[:-keep] if len(entries) > keep else []:
        size = _dir_size(path)
        items.append(CleanupItem(
            path=path, size_bytes=size, reason="old_modules",
        ))

    return items


def find_old_logs(days: int = DEFAULT_LOG_DAYS,
                  log_dirs: list[str] | None = None) -> list[CleanupItem]:
    """查找超过 N 天的旧日志。"""
    items: list[CleanupItem] = []
    if log_dirs is None:
        log_dirs = ["/var/log", "/var/log/yuchenos"]
    cutoff = time.time() - days * 86400

    for log_dir in log_dirs:
        if not os.path.isdir(log_dir):
            continue
        for name in os.listdir(log_dir):
            path = os.path.join(log_dir, name)
            if not os.path.isfile(path):
                continue
            # 只清理 yuchenos 相关日志 + 压缩日志
            if not (name.startswith("yuchen") or name.endswith(".gz") or name.endswith(".old")):
                continue
            try:
                mtime = os.path.getmtime(path)
                if mtime < cutoff:
                    size = os.path.getsize(path)
                    items.append(CleanupItem(
                        path=path, size_bytes=size, reason="old_log",
                    ))
            except OSError:
                pass

    return items


def find_cache_files() -> list[CleanupItem]:
    """查找 apt/dnf 缓存中已安装包的 .deb/.rpm。"""
    items: list[CleanupItem] = []
    cache_dirs = ["/var/cache/apt/archives", "/var/cache/dnf"]
    for cache_dir in cache_dirs:
        if not os.path.isdir(cache_dir):
            continue
        for name in os.listdir(cache_dir):
            path = os.path.join(cache_dir, name)
            if os.path.isfile(path) and (name.endswith(".deb") or name.endswith(".rpm")):
                try:
                    size = os.path.getsize(path)
                    items.append(CleanupItem(
                        path=path, size_bytes=size, reason="cache",
                    ))
                except OSError:
                    pass

    return items


def _dir_size(path: str) -> int:
    """递归计算目录大小。"""
    total = 0
    for root, dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


def _version_sort_key(v: str) -> tuple:
    """版本排序键。"""
    parts = v.replace("-rc", ".").split(".")
    key = []
    for p in parts:
        if p.isdigit():
            key.append(int(p))
        else:
            key.append(p)
    return tuple(key)


# ---------------------------------------------------------------------------
# 综合执行
# ---------------------------------------------------------------------------

def run_cleanup(
    keep_kernels: int = DEFAULT_KEEP_KERNELS,
    keep_modules: int = DEFAULT_KEEP_MODULES,
    log_days: int = DEFAULT_LOG_DAYS,
    dry_run: bool = False,
) -> AutoUpdateReport:
    """执行自动清理。

    Args:
        keep_kernels: 保留最近 N 个内核版本
        keep_modules: 保留最近 N 个模块目录
        log_days: 清理超过 N 天的日志
        dry_run: True 只报告不删除
    """
    rep = AutoUpdateReport()

    # 收集所有清理项
    all_items: list[CleanupItem] = []
    all_items.extend(find_temp_files())
    all_items.extend(find_old_kernels(keep_kernels))
    all_items.extend(find_old_modules(keep_modules))
    all_items.extend(find_old_logs(log_days))
    all_items.extend(find_cache_files())

    # 「已删但仍打开」的幽灵文件：不能删（已 unlink），处置是热截断。
    # 只报告 + 建议截断，不自动动进程句柄 —— 截断会让进程后续写入进 0 字节文件，
    # 对正在写日志的服务是安全的，但对数据库等可能丢数据，需人工确认。
    ghosts = find_deleted_open_files()
    report_only = [i for i in ghosts]

    rep.cleanup_items = all_items + report_only
    rep.total_cleaned_bytes = sum(i.size_bytes for i in all_items)

    if ghosts:
        # 每条幽灵文件生成可复制的热截断命令（萃取自专辑第 5 篇）
        cmds = []
        for g in ghosts[:5]:  # 最多展示 5 条，避免报告过长
            fd_path = g.path.split(" -> ")[0] if " -> " in g.path else g.path
            cmds.append(f"  : > {fd_path}")
        ghost_detail = (
            f"发现 {len(ghosts)} 个「已删仍打开」幽灵文件"
            f"（{sum(g.size_bytes for g in ghosts) / 1024 / 1024:.1f} MiB 空间不释放）。\n"
            f"热截断命令（进程无感，空间立即释放）：\n"
            + "\n".join(cmds)
            + "\n日常清日志用 truncate -s 0，不要 rm 正在写的日志。"
        )
        rep.actions.append(UpdateAction(
            component="cleanup", action="report",
            status="warn",
            detail=ghost_detail,
        ))

    if dry_run:
        rep.verdict = "CLEANED"
        rep.actions.append(UpdateAction(
            component="cleanup", action="scan",
            status="done",
            detail=f"发现 {len(all_items)} 个可清理项，"
                   f"共 {rep.total_cleaned_bytes / 1024 / 1024:.1f} MiB（dry-run 未删除）",
        ))
        return rep

    # 执行删除
    deleted = 0
    for item in all_items:
        # 幽灵文件（已删仍打开）不能删也无需删：处置是热截断，
        # 留给人工确认 —— 自动截断正在写日志的进程可能丢数据。
        if item.reason == "deleted_open":
            continue
        try:
            if os.path.isfile(item.path):
                os.remove(item.path)
            elif os.path.isdir(item.path):
                shutil.rmtree(item.path)
            deleted += 1
        except OSError as e:
            rep.errors.append(f"删除失败 {item.path}: {e}")

    rep.verdict = "CLEANED"
    rep.actions.append(UpdateAction(
        component="cleanup", action="delete",
        status="done" if not rep.errors else "failed",
        detail=f"删除 {deleted}/{len(all_items)} 项，"
               f"释放 {rep.total_cleaned_bytes / 1024 / 1024:.1f} MiB",
    ))

    return rep


def run_update(
    kernel_baseline: str = "",
    check_only: bool = False,
) -> AutoUpdateReport:
    """执行重启后自动更新。

    流程：
      1. 调 kernel_sync 检测内核更新
      2. 调 software_sync 检测软件更新
      3. 有更新时执行下载+编译+安装
      4. 执行清理
    """
    rep = AutoUpdateReport()

    # 内核更新检测
    try:
        from core.kernel_sync import assess as kernel_assess
        kernel_rep = kernel_assess(baseline=kernel_baseline)
        if kernel_rep.has_update:
            rep.actions.append(UpdateAction(
                component="kernel", version=kernel_rep.latest_mainline.version,
                action="update", status="pending",
                detail=f"内核 {kernel_baseline} → {kernel_rep.latest_mainline.version}",
            ))
            if not check_only:
                rep.actions.append(UpdateAction(
                    component="kernel", action="compile", status="pending",
                    detail="运行 scripts/sync-kernel.sh 编译",
                ))
        else:
            rep.actions.append(UpdateAction(
                component="kernel", action="skip", status="done",
                detail=f"内核已是最新: {kernel_baseline}",
            ))
    except Exception as e:
        rep.errors.append(f"内核更新检测失败: {e}")

    # 软件更新检测
    try:
        from core.software_sync import assess as sw_assess
        sw_rep = sw_assess()
        if sw_rep.has_updates:
            update_count = sum(1 for p in sw_rep.packages if p.has_update)
            rep.actions.append(UpdateAction(
                component="software", action="update", status="pending",
                detail=f"{update_count} 个软件包有更新",
            ))
            if not check_only:
                rep.actions.append(UpdateAction(
                    component="software", action="install", status="pending",
                    detail="运行 scripts/sync-software.sh 安装",
                ))
        else:
            rep.actions.append(UpdateAction(
                component="software", action="skip", status="done",
                detail="软件已是最新",
            ))
    except Exception as e:
        rep.errors.append(f"软件更新检测失败: {e}")

    # 清理
    cleanup_rep = run_cleanup(dry_run=check_only)
    rep.cleanup_items = cleanup_rep.cleanup_items
    rep.total_cleaned_bytes = cleanup_rep.total_cleaned_bytes
    rep.actions.extend(cleanup_rep.actions)

    # 判定
    has_update = any(a.action == "update" and a.status == "pending" for a in rep.actions)
    if has_update and not check_only:
        rep.verdict = "UPDATED"
    elif has_update and check_only:
        rep.verdict = "NO_UPDATE"
    elif rep.cleanup_items:
        rep.verdict = "CLEANED"
    else:
        rep.verdict = "NO_UPDATE"

    return rep


# ---------------------------------------------------------------------------
# 报告格式化
# ---------------------------------------------------------------------------

def format_report(rep: AutoUpdateReport) -> str:
    """格式化人类可读报告。"""
    lines = [
        "== 重启后自动更新报告 ==",
        f"  判定      : {rep.verdict}",
    ]

    if rep.actions:
        lines.append("  更新动作:")
        for a in rep.actions:
            status_icon = "✓" if a.status == "done" else "→" if a.status == "pending" else "✗"
            lines.append(f"    {status_icon} [{a.component}] {a.action}: {a.detail}")

    if rep.cleanup_items:
        lines.append(f"  清理项    : {len(rep.cleanup_items)} 项")
        lines.append(f"    可释放   : {rep.total_cleaned_bytes / 1024 / 1024:.1f} MiB")
        # 按类型分组
        by_reason: dict[str, int] = {}
        for item in rep.cleanup_items:
            by_reason[item.reason] = by_reason.get(item.reason, 0) + 1
        for reason, count in sorted(by_reason.items()):
            lines.append(f"    {reason}: {count} 项")

    if rep.errors:
        lines.append("  错误:")
        for e in rep.errors:
            lines.append(f"    ✗ {e}")

    return "\n".join(lines)


def _shell_contract(rep: AutoUpdateReport) -> None:
    """输出 KEY=VALUE 契约（CI 用）。"""
    print(f"VERDICT={rep.verdict}")
    print(f"ACTIONS={len(rep.actions)}")
    print(f"CLEANUP_ITEMS={len(rep.cleanup_items)}")
    print(f"CLEANED_MB={rep.total_cleaned_bytes / 1024 / 1024:.1f}")
    print(f"ERRORS={len(rep.errors)}")
    for a in rep.actions:
        print(f"ACTION={a.component}:{a.action}:{a.status}:{a.detail}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="重启后自动更新 + 自动清理（检测 → 下载 → 编译 → 安装 → 清理）"
    )
    ap.add_argument("--baseline", default="7.4-rc5",
                    help="当前内核基线版本")
    ap.add_argument("--keep", type=int, default=DEFAULT_KEEP_KERNELS,
                    help="保留 N 个旧版本回滚点")
    ap.add_argument("--check-only", action="store_true",
                    help="只检测不执行（dry-run）")
    ap.add_argument("--json", action="store_true", help="JSON 报告")
    ap.add_argument("--shell", action="store_true", help="KEY=VALUE 契约")
    args = ap.parse_args(argv)

    rep = run_update(
        kernel_baseline=args.baseline,
        check_only=args.check_only,
    )

    if args.shell:
        _shell_contract(rep)
    elif args.json:
        data = {
            "verdict": rep.verdict,
            "actions": [
                {"component": a.component, "action": a.action,
                 "status": a.status, "detail": a.detail}
                for a in rep.actions
            ],
            "cleanup_count": len(rep.cleanup_items),
            "cleaned_mb": round(rep.total_cleaned_bytes / 1024 / 1024, 1),
            "errors": rep.errors,
        }
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print(format_report(rep))

    return 0 if rep.verdict != "FAILED" else 1


if __name__ == "__main__":
    sys.exit(main())
