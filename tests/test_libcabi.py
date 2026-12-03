#!/usr/bin/env python3
"""
tests/test_libcabi.py — C 库 ABI 地板检查器自测
=================================================

用**合成 ELF** 驱动，不依赖真实系统二进制，保证任何环境结果一致。

覆盖的判定：
  1. ELF 版本需求解析（.gnu.version_r）
  2. ELF 版本供给解析（.gnu.version_d）
  3. 版本比较 —— 含**三维度历史 ABI 与两维度发行版版本不可混比**这个核心坑
  4. 目标 libc 探测（glibc / musl / 找不到）
  5. 二进制扫描与不兼容判定
  6. CLI --shell 输出契约

运行： python3 tests/test_libcabi.py
"""

from __future__ import annotations

import os
import struct
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


from core import libcabi


# ---------------------------------------------------------------------------
# 合成 ELF 构造
# ---------------------------------------------------------------------------
def _synth_elf(versions: list, provided: list | None = None, machine: int = 62) -> bytes:
    """构造一个含 `.gnu.version_r` / `.gnu.version_d` 的最小 ELF64。

    versions  : 该二进制**要求**的版本名（写入 verneed）
    provided  : 该文件**提供**的版本名（写入 verdef）
    """
    is64 = True
    endian = "<"

    # ---- 字符串表 ----
    names = list(versions) + list(provided or [])
    strtab = b"\x00"
    name_off = {}
    for n in names:
        name_off[n] = len(strtab)
        strtab += n.encode() + b"\x00"

    # ---- verneed 段内容 ----
    # 真实格式：1 个 verneed 项，vn_cnt 声明挂几个 vernaux，
    # vernaux 之间用 vna_next（相对偏移）串成链。
    verneed = b""
    if versions:
        aux_blobs = []
        for i, n in enumerate(versions):
            nxt = 16 if i < len(versions) - 1 else 0
            aux_blobs.append(struct.pack(endian + "IHHII", 0, 0, 1,
                                         name_off[n], nxt))
        verneed += struct.pack(endian + "HHIII", 1, len(versions), 0, 16, 0)
        verneed += b"".join(aux_blobs)

    # ---- verdef 段内容 ----
    verdef = b""
    if provided:
        aux_blobs = []
        for i, n in enumerate(provided):
            nxt = 8 if i < len(provided) - 1 else 0
            aux_blobs.append(struct.pack(endian + "II", name_off[n], nxt))
        verdef += struct.pack(endian + "HHHHIII", 1, 0, 1, len(provided),
                              0, 20, 0)
        verdef += b"".join(aux_blobs)

    # ---- 组装节 ----
    # 顺序：0=NULL, 1=.dynstr, 2=.gnu.version_r, 3=.gnu.version_d, 4=.shstrtab
    shstr = b"\x00.shstrtab\x00.gnu.version_r\x00.gnu.version_d\x00.dynstr\x00"
    off_shstr = {".shstrtab": 1, ".gnu.version_r": 12, ".gnu.version_d": 26,
                 ".dynstr": 39}

    ehsize = 64
    shentsize = 64

    # 布局：elf头 | dynstr | verneed | verdef | shstrtab | 节头表
    off_dynstr = ehsize
    len_dynstr = len(strtab)
    off_verneed = off_dynstr + len_dynstr
    len_verneed = len(verneed)
    off_verdef = off_verneed + len_verneed
    len_verdef = len(verdef)
    off_shstrtab = off_verdef + len_verdef
    len_shstrtab = len(shstr)
    off_shdr = off_shstrtab + len_shstrtab
    # 对齐
    off_shdr = (off_shdr + 7) & ~7

    # 节头表
    def shdr(name_off: int, sh_type: int, offset: int, size: int,
             link: int = 0, entsize: int = 0) -> bytes:
        return struct.pack(endian + "IIQQQQIIQQ",
                           name_off, sh_type, 0, 0, offset, size,
                           link, 0, 1, entsize)

    shdrs = b""
    shdrs += shdr(0, 0, 0, 0)                       # NULL
    shdrs += shdr(off_shstr[".dynstr"], 3, off_dynstr, len_dynstr, 0, 0)
    shdrs += shdr(off_shstr[".gnu.version_r"], 0x6FFFFFFE, off_verneed,
                  len_verneed, 1, 16)
    shdrs += shdr(off_shstr[".gnu.version_d"], 0x6FFFFFFF, off_verdef,
                  len_verdef, 1, 20)
    shdrs += shdr(off_shstr[".shstrtab"], 3, off_shstrtab, len_shstrtab, 0, 0)

    # ELF 头
    e_ident = b"\x7fELF" + bytes([2, 1, 1, 0]) + b"\x00" * 8
    ehdr = e_ident + struct.pack(
        endian + "HHIQQQIHHHHHH",
        2,              # e_type = ET_EXEC
        machine,        # e_machine
        1,              # e_version
        0,              # e_entry
        0,              # e_phoff
        off_shdr,       # e_shoff
        0,              # e_flags
        ehsize,         # e_ehsize
        56, 0,          # e_phentsize, e_phnum
        shentsize,      # e_shentsize
        5,              # e_shnum
        4,              # e_shstrndx
    )

    blob = bytearray(ehdr)
    blob += strtab
    blob += verneed
    blob += verdef
    blob += shstr
    blob += b"\x00" * (off_shdr - len(blob))
    blob += shdrs
    return bytes(blob)


def _write_elf(path: str, versions: list, provided: list | None = None) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(_synth_elf(versions, provided))


def _write_libc(root: str, provided: list) -> str:
    """在合成 rootfs 里放一个 glibc。"""
    rel = "lib/x86_64-linux-gnu/libc.so.6"
    _write_elf(os.path.join(root, rel), [], provided)
    return rel


def _write_musl(root: str) -> str:
    rel = "lib/ld-musl-x86_64.so.1"
    p = os.path.join(root, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(b"\x7fELF" + b"\x00" * 100)
    return rel


# ---------------------------------------------------------------------------
# 用例
# ---------------------------------------------------------------------------
def test_parse_required_versions():
    blob = _synth_elf(["GLIBC_2.38", "GLIBC_2.2.5", "GLIBC_2.14"])
    got = libcabi.parse_required_versions(blob)
    assert got == {"GLIBC_2.38", "GLIBC_2.2.5", "GLIBC_2.14"}, \
        f"版本需求解析错误：{got}"
    print("[1] ✓ 解析 ELF 版本需求表（.gnu.version_r）")


def test_parse_provided_versions():
    blob = _synth_elf([], ["GLIBC_2.39", "GLIBC_2.38", "GLIBC_2.14"])
    got = libcabi.parse_provided_versions(blob)
    assert got == {"GLIBC_2.39", "GLIBC_2.38", "GLIBC_2.14"}, \
        f"版本供给解析错误：{got}"
    print("[2] ✓ 解析 ELF 版本定义表（.gnu.version_d）")


def test_version_dimension_trap():
    """核心坑：GLIBC_2.2.5 与 GLIBC_2.38 不是同一维度，不可混比。"""
    # 供给只有 2.38（发行版维度）
    prov = {"GLIBC_2.38", "GLIBC_2.14"}
    # 需求 2.2.5（历史 ABI 维度）—— 2.38 的 glibc 确实满足它，
    # 但不是因为 "2.38 > 2.2.5"，而是因为供给侧另有 2.2.5 维度
    assert libcabi._ver_key("GLIBC_2.38")[0] == 0, "两位数应为发行版维度"
    assert libcabi._ver_key("GLIBC_2.2.5")[0] == 1, "三位数应为历史 ABI 维度"
    assert libcabi._ver_key("GLIBC_2.38")[0] != libcabi._ver_key("GLIBC_2.2.5")[0], \
        "两个维度必须不同"

    # 供给侧没有 2.2.5 维度 → 2.2.5 需求不被满足
    miss = libcabi.missing_versions({"GLIBC_2.2.5"}, prov)
    assert "GLIBC_2.2.5" in miss, \
        f"供给侧无历史 ABI 维度时应判为缺失：{miss}"

    # 供给侧有 2.2.5 维度 → 满足
    prov2 = {"GLIBC_2.38", "GLIBC_2.2.5"}
    miss2 = libcabi.missing_versions({"GLIBC_2.2.5"}, prov2)
    assert "GLIBC_2.2.5" not in miss2, f"有同维度供给时不应判缺失：{miss2}"

    # 关键反证：供给只有 2.38（两位数），需求 2.39（更高两位数）→ 缺失
    miss3 = libcabi.missing_versions({"GLIBC_2.39"}, {"GLIBC_2.38"})
    assert "GLIBC_2.39" in miss3, f"发行版维度比较错误：{miss3}"

    # 反证：2.2.5 的存在不能被用来满足 2.39
    miss4 = libcabi.missing_versions({"GLIBC_2.39"}, {"GLIBC_2.2.5"})
    assert "GLIBC_2.39" in miss4, \
        f"历史 ABI 版本不得被用来满足发行版版本需求：{miss4}"
    print("[3] ✓ 版本维度隔离：三位数历史 ABI 与两位数发行版版本不混比")


def test_missing_versions_basic():
    prov = {"GLIBC_2.39", "GLIBC_2.38", "GLIBC_2.14"}
    assert libcabi.missing_versions({"GLIBC_2.38"}, prov) == set(), \
        "2.38 ≤ 2.39 应满足"
    assert libcabi.missing_versions({"GLIBC_2.40"}, prov) == {"GLIBC_2.40"}, \
        "2.40 > 2.39 应缺失"
    # GLIBC_PRIVATE 不参与判定
    assert libcabi.missing_versions({"GLIBC_PRIVATE"}, prov) == set(), \
        "GLIBC_PRIVATE 不应参与判定"
    # 空需求 → 空缺失
    assert libcabi.missing_versions(set(), prov) == set()
    print("[4] ✓ 版本比较基本规则")


def test_max_glibc_version_ignores_legacy():
    """max_glibc_version 只取发行版维度 —— 三位数是历史 ABI，不是系统版本。"""
    vs = {"GLIBC_2.38", "GLIBC_2.2.5", "GLIBC_2.39"}
    got = libcabi.max_glibc_version(vs)
    assert got == "GLIBC_2.39", f"应取发行版维度最大值，实际 {got}"
    # 只有三位数版本时 → 取不到（正确）
    assert libcabi.max_glibc_version({"GLIBC_2.2.5"}) is None, \
        "不应把历史 ABI 版本当成系统版本"
    print("[5] ✓ max 版本只取发行版维度")


def test_detect_libc_glibc():
    root = tempfile.mkdtemp(prefix="libcabi_glibc_")
    _write_libc(root, ["GLIBC_2.39", "GLIBC_2.38", "GLIBC_2.14"])
    info = libcabi.detect_libc(root)
    assert info.kind == "glibc", f"应识别为 glibc，实际 {info.kind}"
    assert info.max_version == "GLIBC_2.39", \
        f"ABI 能力上限应为 2.39，实际 {info.max_version}"
    assert info.supports_glibc_abi
    print("[6] ✓ 探测 glibc：识别 + ABI 能力上限")


def test_detect_libc_musl():
    root = tempfile.mkdtemp(prefix="libcabi_musl_")
    _write_musl(root)
    info = libcabi.detect_libc(root)
    assert info.kind == "musl", f"应识别为 musl，实际 {info.kind}"
    assert not info.supports_glibc_abi, "musl 不支持 glibc 符号版本机制"
    print("[7] ✓ 探测 musl：识别 + 标记为不支持 GLIBC 符号版本")


def test_detect_libc_missing():
    root = tempfile.mkdtemp(prefix="libcabi_empty_")
    info = libcabi.detect_libc(root)
    assert info.kind == "unknown", f"应判为 unknown，实际 {info.kind}"
    print("[8] ✓ 探测不到 libc：安全降级为 unknown")


def test_scan_finds_incompatible():
    """端到端：目标 glibc 2.38，某个二进制要求 2.41 → 必须报出来。"""
    root = tempfile.mkdtemp(prefix="libcabi_scan_")
    _write_libc(root, ["GLIBC_2.38", "GLIBC_2.14"])
    # 合规二进制
    _write_elf(os.path.join(root, "usr/bin/ok-tool"), ["GLIBC_2.14"])
    # 超标二进制
    _write_elf(os.path.join(root, "usr/bin/new-tool"), ["GLIBC_2.41"])
    # 不依赖版本表（纯静态/无版本需求）
    _write_elf(os.path.join(root, "usr/bin/plain"), [])

    findings = libcabi.scan_binaries(root)
    paths = {f.path: f for f in findings}
    assert "usr/bin/new-tool" in paths, \
        f"应发现要求 GLIBC_2.41 的二进制：{list(paths)}"
    f = paths["usr/bin/new-tool"]
    assert f.kind == "missing_version"
    assert "GLIBC_2.41" in f.missing, f"缺失版本应精确到 2.41：{f.missing}"
    assert "usr/bin/ok-tool" not in paths, \
        f"合规二进制不应被误报：{list(paths)}"
    assert "usr/bin/plain" not in paths, \
        f"无版本需求的二进制不应被误报：{list(paths)}"
    print("[9] ✓ 扫描：精确报出超 ABI 地板的二进制，不误报合规项")


def test_scan_glibc_binary_on_musl_target():
    """目标 musl + 载荷是 glibc 二进制 → 报 musl_target。"""
    root = tempfile.mkdtemp(prefix="libcabi_mt_")
    _write_musl(root)
    _write_elf(os.path.join(root, "usr/bin/glibc-app"), ["GLIBC_2.14"])
    findings = libcabi.scan_binaries(root)
    assert findings, "应发现不兼容"
    f = findings[0]
    assert f.kind == "musl_target", f"应判为 musl_target，实际 {f.kind}"
    print("[10] ✓ glibc 二进制装到 musl 目标：判为 musl_target")


def test_cli_shell_contract():
    root = tempfile.mkdtemp(prefix="libcabi_cli_")
    _write_libc(root, ["GLIBC_2.38"])
    _write_elf(os.path.join(root, "usr/bin/new-tool"), ["GLIBC_2.41"])
    out = subprocess.run(
        [sys.executable, "-m", "core.libcabi", root, "--shell"],
        capture_output=True, text=True,
        cwd=os.path.join(os.path.dirname(__file__), ".."),
    )
    assert out.returncode == 1, f"有 ABI 冲突应返回 1，实际 {out.returncode}"
    env = {}
    for line in out.stdout.strip().splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            env[k] = v.strip("'")
    assert env.get("LIBC_KIND") == "glibc", f"LIBC_KIND 契约不符：{env}"
    assert env.get("LIBC_MAX") == "GLIBC_2.38", f"LIBC_MAX 契约不符：{env}"
    assert "GLIBC_2.41" in env.get("ABI_MISSING", ""), \
        f"ABI_MISSING 契约不符：{env}"
    assert env.get("ABI_OK") == "0", f"有冲突时 ABI_OK 应为 0：{env}"
    assert env.get("ABI_CONFLICTS") == "1", f"ABI_CONFLICTS 契约不符：{env}"
    print("[11] ✓ CLI --shell 输出契约正确")


def test_cli_ok_case():
    root = tempfile.mkdtemp(prefix="libcabi_cli_ok_")
    _write_libc(root, ["GLIBC_2.39"])
    _write_elf(os.path.join(root, "usr/bin/ok"), ["GLIBC_2.38"])
    out = subprocess.run(
        [sys.executable, "-m", "core.libcabi", root, "--shell"],
        capture_output=True, text=True,
        cwd=os.path.join(os.path.dirname(__file__), ".."),
    )
    assert out.returncode == 0, f"无冲突应返回 0，实际 {out.returncode}"
    assert "ABI_OK=1" in out.stdout, f"契约不符：{out.stdout}"
    print("[12] ✓ CLI 兼容场景：退出码 0")


if __name__ == "__main__":
    test_parse_required_versions()
    test_parse_provided_versions()
    test_version_dimension_trap()
    test_missing_versions_basic()
    test_max_glibc_version_ignores_legacy()
    test_detect_libc_glibc()
    test_detect_libc_musl()
    test_detect_libc_missing()
    test_scan_finds_incompatible()
    test_scan_glibc_binary_on_musl_target()
    test_cli_shell_contract()
    test_cli_ok_case()
    print("\n=== C 库 ABI 地板检查器全部自测通过 ✓ ===")
