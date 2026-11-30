#!/usr/bin/env python3
"""写盘前双预检集成测试：C 库 ABI 地板 + Wayland/musl 就绪度。

核心断言：预检不能只是「算了个结论」，必须在真写路径上产生后果
（ABI 冲突硬拦截、Wayland 阻塞仅告警）。
"""
import os
import sys
import tempfile
import shutil

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import install, libcabi
# 复用 ABI 测试里已验证的合成 ELF 构造器（同时支持 verneed / verdef）
from test_libcabi import _synth_elf

PASS = 0
FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ✓ {name}")
    else:
        FAIL += 1
        print(f"  ✗ {name}  {detail}")


def make_elf_with_verneed(path, versions):
    """造一个要求指定 GLIBC 版本的 ELF64 二进制（复用已验证构造器）。"""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(_synth_elf(list(versions)))


def make_libc(root, versions):
    """在 root 下造一个提供指定 GLIBC 版本的 libc.so.6（带 verdef）。

    detect_libc 靠 verdef 判定 glibc 并读能力上限 —— 必须是真 ELF，
    写文本版本号会被判成 musl/unknown 从而跳过校验。
    """
    libdir = os.path.join(root, "lib", "x86_64-linux-gnu")
    os.makedirs(libdir, exist_ok=True)
    with open(os.path.join(libdir, "libc.so.6"), "wb") as f:
        f.write(_synth_elf([], provided=list(versions)))


def main():
    tmp = tempfile.mkdtemp(prefix="install_preflight_")
    try:
        payload = os.path.join(tmp, "payload")
        target = os.path.join(tmp, "target")
        os.makedirs(payload, exist_ok=True)
        os.makedirs(target, exist_ok=True)

        print("\n[1] 预检接入 build_plan")
        make_libc(target, ["GLIBC_2.17", "GLIBC_2.38"])
        # 载荷二进制要求 GLIBC_2.41（高于目标 2.38）
        make_elf_with_verneed(os.path.join(payload, "usr", "bin", "app"), ["GLIBC_2.41"])
        # 载荷自带一个 libc 供 detect 用（=target）
        make_libc(payload, ["GLIBC_2.38"])

        plan = install.build_plan(
            "/dev/sdb", source_rootfs=payload, target_rootfs_dir=target,
            dry_run=True,
        )
        check("ABI 预检已挂载", plan.abi is not None)
        check("检出 ABI 冲突", plan.abi is not None and not plan.abi.ok,
              f"abi={plan.abi.note if plan.abi else None}")
        check("缺少版本含 GLIBC_2.41",
              "GLIBC_2.41" in (plan.abi.missing_versions if plan.abi else []))
        check("Wayland 探测已挂载", plan.wayland is not None)
        check("to_dict 含双预检", "abi" in plan.to_dict() and
              "wayland" in plan.to_dict())

        print("\n[2] 硬拦截：真写模式遇 ABI 冲突必须拒绝")
        p2 = install.build_plan(
            "/dev/sdb", source_rootfs=payload, target_rootfs_dir=target,
            dry_run=False,
        )
        before = list(p2.actions)
        log_lines = len(p2.log)
        # execute 需要 allow_write=True 才进真写路径
        install.execute(p2, allow_write=True)
        new_log = "\n".join(p2.log[log_lines:])
        check("真写路径被拦截", "拒绝真写" in new_log, new_log[:200])
        check("未执行任何安装命令",
              not any(line.startswith("$ ") for line in p2.log[log_lines:]),
              f"命令被执行了: {[l for l in p2.log[log_lines:] if l.startswith('$ ')][:2]}")

        print("\n[3] 预览模式：只生成命令，不硬拦")
        p3 = install.build_plan(
            "/dev/sdb", source_rootfs=payload, target_rootfs_dir=target,
            dry_run=True,
        )
        install.execute(p3, allow_write=False)
        check("预览仍生成命令", any("mkfs" in l for l in p3.log))
        check("预览无拒绝字样", not any("拒绝真写" in l for l in p3.log))

        print("\n[4] 无冲突时真写放行（不因预检误伤）")
        payload2 = os.path.join(tmp, "payload2")
        os.makedirs(payload2, exist_ok=True)
        # 载荷要求 2.38，目标提供 2.38 → 无冲突
        make_elf_with_verneed(os.path.join(payload2, "app"), ["GLIBC_2.38"])
        make_libc(payload2, ["GLIBC_2.38"])
        p4 = install.build_plan(
            "/dev/sdb", source_rootfs=payload2, target_rootfs_dir=target,
            dry_run=False,
        )
        # 只验证预检通过，不真执行命令（会碰 /dev/sdb）
        check("无冲突时 ABI 放行", p4.abi is not None and p4.abi.ok,
              f"abi={p4.abi.note if p4.abi else None}")

        print(f"\n=== 写盘前双预检集成测试 {'通过' if FAIL == 0 else '失败'} "
              f"({PASS}/{PASS + FAIL}) ===")
        return 0 if FAIL == 0 else 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
