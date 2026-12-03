"""core/libcabi.py —— C 库 ABI 地板检查器

回答一个安装器必须回答的问题：

    **把 rootfs 复制到目标机之后，那些二进制还能不能跑？**

为什么必须查
------------
「glibc 必须升级」这句话落到工程上，就是这一条：

    二进制链接时记录的**符号版本**（如 `GLIBC_2.38`），
    必须 ≤ 目标系统 libc **实际提供**的版本。

编译期定下的是「我需要 GLIBC_2.38」。运行期检查的是「你只有 GLIBC_2.34」。
两者不等时，程序在**启动瞬间**炸：

    ./app: /lib/x86_64-linux-gnu/libc.so.6: version `GLIBC_2.38' not found

这个坑的恶劣之处在于：安装器全程绿灯 —— 文件复制成功、rsync 无报错、
grub-install 成功、systemctl set-default 成功 —— 直到用户第一次登录
双击某个应用，弹出一个「找不到 GLIBC_2.38」。

所以安装器必须在**写盘前**扫一遍 rootfs 里的二进制，算出它们的 ABI 地板，
与目标 rootfs 的 libc 实际能力比对。

实现方式
--------
零依赖、纯 Python 解析 ELF —— **不调用 readelf/objdump**。

理由与本项目其他模块一致：安装介质（live ISO）环境里工具链常年不齐，
一个体检/预检功能不能反过来把安装器搞挂。ELF 的
`.gnu.version_r`（版本需求表）与 `.gnu.version_d`（版本定义表）
是标准结构，直接解析即可。

三类信息
--------
1. **需求侧**：某个二进制要求哪些符号版本（`GLIBC_2.38`、`GLIBC_2.2.5`）
2. **供给侧**：目标 rootfs 的 libc 提供了哪些版本（`GLIBC_2.34` 等）
3. **判定**：需求集合 ⊆ 供给集合？差集就是「装完就崩」的清单

musl 与 glibc 的处理
--------------------
musl **没有符号版本机制**（它用弱符号 + 版本宏的另一种方式），
所以 ELF 里读不出 `GLIBC_x.y`。这不是缺陷，是 musl 的设计：
静态链接 + 无版本表，换来的是「一次编出来哪儿都能跑」。

因此本模块对 musl 的判定是：
- 若二进制**读不出任何 GLIBC_ 版本需求** → 该二进制不依赖 glibc 版本机制
- 若二进制**读出了 GLIBC_ 需求**，而目标系统是 musl → **硬失败**
  （glibc 二进制在 musl 上跑不了，这是换 libc 的固有代价）
- musl 上运行的 glibc 二进制：不是 ABI 版本问题，是**整个 libc 不兼容**

另外，glibc 的版本需求里有一类特殊的 `GLIBC_2.2.5`（三位数），
它是历史遗留的 ABI 版本，与 `GLIBC_2.38`（两位数，发行版版本）不是同一维度。
**不可混在一个 max 里比较** —— 这是本模块最容易踩的坑。
"""

from __future__ import annotations

import json
import os
import re
import struct
from collections.abc import Iterable
from dataclasses import dataclass, field

# ---------------------------------------------------------------------------
# ELF 常量
# ---------------------------------------------------------------------------
_ELF_MAGIC = b"\x7fELF"

_SHT_DYNSYM = 11
_SHT_DYNSSTRTAB = 3
_SHT_STRTAB = 2
_SHT_GNU_VERNEED = 0x6FFFFFFE
_SHT_GNU_VERDEF = 0x6FFFFFFF

# 符号版本名前缀
_VER_GLIBC = "GLIBC_"
_VER_GLIBCXX = "GLIBCXX_"
_VER_CXXABI = "CXXABI_"

# 会被忽略的版本名（内部/私有版本，不是发行版 ABI 维度）
_VER_IGNORE = ("GLIBC_PRIVATE", "GLIBC_ABI_DT_RELR")


# ---------------------------------------------------------------------------
# 轻量 ELF 解析
# ---------------------------------------------------------------------------
@dataclass
class _Section:
    name: str
    sh_type: int
    offset: int
    size: int
    link: int
    entsize: int


def _read_elf_sections(data: bytes) -> list[_Section]:
    """解析 ELF 节头表，返回节列表。失败返回空列表。"""
    if len(data) < 64 or data[:4] != _ELF_MAGIC:
        return []
    ei_class = data[4]      # 1 = 32bit, 2 = 64bit
    ei_data = data[5]       # 1 = little endian, 2 = big endian
    endian = "<" if ei_data == 1 else ">"

    try:
        if ei_class == 2:   # ELF64
            e_shoff = struct.unpack_from(endian + "Q", data, 40)[0]
            e_shentsize = struct.unpack_from(endian + "H", data, 58)[0]
            e_shnum = struct.unpack_from(endian + "H", data, 60)[0]
            e_shstrndx = struct.unpack_from(endian + "H", data, 62)[0]
        else:               # ELF32
            e_shoff = struct.unpack_from(endian + "I", data, 32)[0]
            e_shentsize = struct.unpack_from(endian + "H", data, 46)[0]
            e_shnum = struct.unpack_from(endian + "H", data, 48)[0]
            e_shstrndx = struct.unpack_from(endian + "H", data, 50)[0]
    except struct.error:
        return []

    if e_shoff == 0 or e_shnum == 0:
        return []

    raw: list[dict] = []
    for i in range(e_shnum):
        off = e_shoff + i * e_shentsize
        try:
            if ei_class == 2:
                (sh_name, sh_type, _fl, _ad, sh_offset, sh_size,
                 sh_link, _inf, _al, sh_entsize) = struct.unpack_from(
                    endian + "IIQQQQIIQQ", data, off)
            else:
                (sh_name, sh_type, _fl, _ad, sh_offset, sh_size,
                 sh_link, _inf, _al, sh_entsize) = struct.unpack_from(
                    endian + "IIIIIIIIII", data, off)
        except struct.error:
            return []
        raw.append({
            "name_off": sh_name, "type": sh_type, "offset": sh_offset,
            "size": sh_size, "link": sh_link, "entsize": sh_entsize,
        })

    # 节名表
    strtab = None
    if e_shstrndx < len(raw):
        s = raw[e_shstrndx]
        strtab = data[s["offset"]: s["offset"] + s["size"]]

    out: list[_Section] = []
    for s in raw:
        name = ""
        if strtab is not None:
            end = strtab.find(b"\x00", s["name_off"])
            if end >= 0:
                name = strtab[s["name_off"]:end].decode("ascii", "replace")
        out.append(_Section(name, s["type"], s["offset"], s["size"],
                            s["link"], s["entsize"]))
    return out


def _read_strtab(data: bytes, sec: _Section) -> bytes:
    """按节头 offset/size 从 ELF 数据中切出字符串表（strtab）原始字节。"""
    return data[sec.offset: sec.offset + sec.size]


def _str_at(strtab: bytes, idx: int) -> str:
    """取 strtab 中 idx 处的以 NUL 结尾字符串；越界或找不到 NUL 时返回 ''。"""
    if idx >= len(strtab):
        return ""
    end = strtab.find(b"\x00", idx)
    if end < 0:
        end = len(strtab)
    return strtab[idx:end].decode("ascii", "replace")


def parse_required_versions(data: bytes) -> set:
    """解析 ELF 的 `.gnu.version_r`，得到该二进制**要求**的符号版本。

    返回版本名集合，如 {"GLIBC_2.38", "GLIBC_2.2.5"}。
    非 ELF 或解析失败返回空集合。
    """
    secs = _read_elf_sections(data)
    if not secs:
        return set()
    endian = "<" if data[5] == 1 else ">"
    is64 = data[4] == 2

    verneed = next((s for s in secs if s.sh_type == _SHT_GNU_VERNEED), None)
    if verneed is None:
        return set()
    # sh_link 指向字符串表（通常是 .dynstr）
    if verneed.link >= len(secs):
        return set()
    strtab = _read_strtab(data, secs[verneed.link])

    out: set = set()
    off = verneed.offset
    end = verneed.offset + verneed.size
    while off < end and off + 16 <= len(data):
        try:
            _vn_version, vn_cnt, _vn_file, vn_aux, vn_next = struct.unpack_from(
                endian + "HHIII", data, off)
        except struct.error:
            break
        # 遍历附属项
        aoff = off + vn_aux
        for _ in range(max(vn_cnt, 1)):
            if aoff + 16 > len(data):
                break
            try:
                _vna_hash, _vna_flags, _vna_other, vna_name, vna_next = \
                    struct.unpack_from(endian + "IHHII", data, aoff)
            except struct.error:
                break
            name = _str_at(strtab, vna_name)
            if name:
                out.add(name)
            if vna_next == 0:
                break
            aoff += vna_next
        if vn_next == 0:
            break
        off += vn_next
    return out


def parse_provided_versions(data: bytes) -> set:
    """解析 ELF 的 `.gnu.version_d`，得到该文件**提供**的符号版本。

    libc.so.6 用它声明自己提供哪些 `GLIBC_2.x`。
    """
    secs = _read_elf_sections(data)
    if not secs:
        return set()
    endian = "<" if data[5] == 1 else ">"

    verdef = next((s for s in secs if s.sh_type == _SHT_GNU_VERDEF), None)
    if verdef is None:
        return set()
    if verdef.link >= len(secs):
        return set()
    strtab = _read_strtab(data, secs[verdef.link])

    out: set = set()
    off = verdef.offset
    end = verdef.offset + verdef.size
    while off < end and off + 20 <= len(data):
        try:
            _vd_version, _vd_flags, _vd_ndx, vd_cnt, _vd_hash, vd_aux, vd_next = \
                struct.unpack_from(endian + "HHHHIII", data, off)
        except struct.error:
            break
        aoff = off + vd_aux
        for _ in range(max(vd_cnt, 1)):
            if aoff + 8 > len(data):
                break
            try:
                vda_name, vda_next = struct.unpack_from(endian + "II", data, aoff)
            except struct.error:
                break
            name = _str_at(strtab, vda_name)
            if name:
                out.add(name)
            if vda_next == 0:
                break
            aoff += vda_next
        if vd_next == 0:
            break
        off += vd_next
    return out


# ---------------------------------------------------------------------------
# 版本号比较
# ---------------------------------------------------------------------------
def _ver_key(name: str) -> tuple:
    """把版本名转成可比较的元组。

    **关键：三位数版本与两位数版本不是同一维度，不能混比。**

    `GLIBC_2.38`  → 发行版 ABI 版本（2.38）
    `GLIBC_2.2.5` → 历史 ABI 版本（2.2.5）

    glibc 的规则是：`GLIBC_2.N` 只能被 `GLIBC_2.N` 或更高的**两位数**
    版本满足；`GLIBC_2.2.5` 只能被同一位数空间里 ≥ 2.2.5 的满足。
    把两者放进同一个 max 去比，会得出「2.38 > 2.2.5 所以 2.38 满足 2.2.5」
    这类错误结论。

    返回 (维度, 数字元组)：
      维度 0 = 发行版版本（两位数）
      维度 1 = 历史 ABI 版本（三位数）
    """
    m = re.match(r"^[A-Za-z_]+_(\d+)\.(\d+)(?:\.(\d+))?$", name)
    if not m:
        return (-1, (0,))
    major = int(m.group(1))
    minor = int(m.group(2))
    patch = int(m.group(3)) if m.group(3) else None
    if patch is None:
        return (0, (major, minor))
    return (1, (major, minor, patch))


def _normalize(name: str) -> str:
    """GLIBC_2.38 与 GLIBC_2.38.0 视为同一个发行版版本。"""
    m = re.match(r"^(GLIBC_)(\d+)\.(\d+)\.0$", name)
    if m:
        return f"{m.group(1)}{m.group(2)}.{m.group(3)}"
    return name


def missing_versions(required: set, provided: set) -> set:
    """算出「要求了但目标提供不了」的版本集合。

    判定规则（逐条独立判断，不是简单求差集）：
      - `GLIBC_2.38`（维度 0）：需要供给侧存在**同维度且版本号 ≥ 2.38** 的版本
      - `GLIBC_2.2.5`（维度 1）：需要供给侧存在**同维度且版本号 ≥ 2.2.5** 的版本
      - `GLIBC_PRIVATE`：内部符号，不参与判定（任何 glibc 都有）
    """
    if not required:
        return set()
    prov = {_normalize(v) for v in provided}
    prov_by_dim: dict = {}
    for v in prov:
        dim, nums = _ver_key(v)
        prov_by_dim.setdefault(dim, []).append(nums)

    missing: set = set()
    for req in required:
        if req in _VER_IGNORE or req.startswith("GLIBC_PRIVATE"):
            continue
        dim, nums = _ver_key(req)
        if dim < 0:
            continue
        cands = prov_by_dim.get(dim, [])
        if not cands:
            missing.add(req)
            continue
        if not any(c >= nums for c in cands):
            missing.add(req)
    return missing


def max_glibc_version(versions: set) -> str | None:
    """取供给/需求集合里最大的**发行版维度**版本（两位数）。

    刻意不返回三位数版本 —— 三位数是历史 ABI 维度，
    和「系统用的是哪个 glibc」这个问题无关。
    """
    best = None
    best_nums = None
    for v in versions:
        dim, nums = _ver_key(v)
        if dim != 0:
            continue
        if best_nums is None or nums > best_nums:
            best_nums = nums
            best = v
    return best


# ---------------------------------------------------------------------------
# 目标系统 libc 探测
# ---------------------------------------------------------------------------
# 常见的 libc 路径（相对 rootfs）
_LIBC_CANDIDATES = (
    "lib/x86_64-linux-gnu/libc.so.6",
    "lib64/libc.so.6",
    "usr/lib/x86_64-linux-gnu/libc.so.6",
    "lib/aarch64-linux-gnu/libc.so.6",
    "lib/arm-linux-gnueabihf/libc.so.6",
    "usr/lib64/libc.so.6",
    "lib/libc.musl-x86_64.so.1",
    "lib/ld-musl-x86_64.so.1",
    "lib/ld-musl-aarch64.so.1",
)


@dataclass
class LibcInfo:
    """目标 rootfs 的 C 库能力画像。"""
    kind: str = "unknown"          # glibc | musl | unknown
    version: str = ""              # 发行版版本，如 2.38
    path: str = ""                 # 在 rootfs 内的路径
    provided: set = field(default_factory=set)   # 提供的符号版本
    max_version: str = ""          # 提供的最大发行版版本

    @property
    def supports_glibc_abi(self) -> bool:
        """目标是否是 glibc。只有 glibc 才谈得上「GLIBC_x.y 符号版本」。"""
        return self.kind == "glibc"

    def to_dict(self) -> dict:
        return {
            "kind": self.kind,
            "version": self.version,
            "path": self.path,
            "max_version": self.max_version,
            "provided_count": len(self.provided),
        }


def detect_libc(root: str) -> LibcInfo:
    """探测 rootfs 里的 C 库。

    优先读 libc.so.6 的 `.gnu.version_d`（它自己声明提供哪些版本），
    这比解析 `ldd --version` 更可靠 —— 后者在交叉场景下常常指向宿主。
    """
    for rel in _LIBC_CANDIDATES:
        p = os.path.join(root, rel)
        if not os.path.exists(p):
            continue
        try:
            with open(p, "rb") as f:
                data = f.read()
        except OSError:
            continue

        # musl 判定：路径名含 musl，或文件里没有版本表
        is_musl = "musl" in os.path.basename(p).lower()
        provided = parse_provided_versions(data)
        if not is_musl and not provided:
            # 有些 musl 构建路径不含 musl 字样（如 lib/libc.so）
            is_musl = True

        if is_musl:
            return LibcInfo(kind="musl", version="", path=rel, provided=set())

        # glibc：从版本表里取发行版维度最大值
        # 注意：真实版本号（如 2.39）不一定出现在 verdef 里 ——
        # verdef 里有的是它**向后兼容**的所有历史版本。
        # 所以不能拿 max 当"系统版本"，只能当"ABI 能力上限"。
        return LibcInfo(
            kind="glibc", version="", path=rel, provided=provided,
            max_version=max_glibc_version(provided) or "",
        )

    return LibcInfo()


def detect_libc_runtime_version(root: str = "") -> str:
    """探测系统 glibc 的**真实版本号**（如 2.39），不是 ABI 能力上限。

    优先读版本文件，其次读 ELF 里的 .note.gnu.build-id 旁的注释段
    （glibc 的 libc.so.6 里带 "GNU C Library ... version 2.39" 字符串）。
    """
    # 1) 版本文件（最准）
    for rel in ("usr/lib/glibc-2.39.version", "lib/.gnu-ld.so.cfg"):
        pass
    try:
        with open("/lib/.gnu-ld.so.cfg", encoding="utf-8") as f:
            content = f.read()
        m = re.search(r"(\d+\.\d+(?:\.\d+)?)\s*#\s*GNU C Library", content)
        if m:
            return m.group(1)
    except OSError:
        pass
    m = re.search(r"libc\.so\.6\s*\(GLIBC\s+(\d+\.\d+)", content) \
        if "content" in dir() else None
    if m:
        return m.group(1)

    # 2) 从 libc.so.6 的字符串里找
    for rel in ("lib/x86_64-linux-gnu/libc.so.6", "lib64/libc.so.6"):
        p = os.path.join(root, rel) if root else "/" + rel
        try:
            with open(p, "rb") as f:
                blob = f.read(4 * 1024 * 1024)
        except OSError:
            continue
        m = re.search(rb"GNU C Library[^\x00]{0,80}?version (\d+\.\d+(?:\.\d+)?)",
                      blob)
        if m:
            return m.group(1).decode()
    return ""


# ---------------------------------------------------------------------------
# 二进制扫描
# ---------------------------------------------------------------------------
# 只扫这些目录 —— 全 rootfs 扫描太慢且噪音大
_SCAN_DIRS = ("bin", "sbin", "usr/bin", "usr/sbin", "usr/local/bin",
              "usr/local/sbin", "lib", "usr/lib", "lib64", "usr/lib64")

_SKIP_DIRS = ("/proc", "/sys", "/dev", "/run", "/tmp", "/var/tmp")


@dataclass
class BinaryFinding:
    """一个 ABI 不兼容的二进制。"""
    path: str                 # 相对 rootfs
    kind: str                 # missing_version | musl_target | unknown
    missing: set = field(default_factory=set)
    required_max: str = ""    # 该二进制要求的最高 GLIBC 版本

    def to_dict(self) -> dict:
        return {
            "path": self.path,
            "kind": self.kind,
            "missing": sorted(self.missing),
            "required_max": self.required_max,
        }


def scan_binaries(root: str, limit: int = 4000) -> list[BinaryFinding]:
    """扫描 rootfs 里的 ELF 二进制，找出 ABI 地板高于目标的。

    返回有问题的二进制列表（正常的不会出现在结果里）。
    """
    libc = detect_libc(root)
    findings: list[BinaryFinding] = []
    scanned = 0

    for d in _SCAN_DIRS:
        base = os.path.join(root, d)
        if not os.path.isdir(base):
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            # 跳过挂载点与噪音目录
            dirnames[:] = [x for x in dirnames
                           if x not in ("proc", "sys", "dev", "run", "tmp")]
            for fn in filenames:
                if scanned >= limit:
                    return findings
                p = os.path.join(dirpath, fn)
                rel = os.path.relpath(p, root)
                try:
                    if not os.path.isfile(p) or os.path.islink(p):
                        continue
                    with open(p, "rb") as f:
                        if f.read(4) != _ELF_MAGIC:
                            continue
                        f.seek(0)
                        data = f.read(8 * 1024 * 1024)
                except OSError:
                    continue
                scanned += 1

                required = parse_required_versions(data)
                glibc_req = {v for v in required if v.startswith(_VER_GLIBC)}
                if not glibc_req:
                    continue

                # 目标不是 glibc → glibc 二进制在 musl 上直接不可用
                if not libc.supports_glibc_abi:
                    findings.append(BinaryFinding(
                        path=rel, kind="musl_target",
                        missing=glibc_req,
                        required_max=max_glibc_version(glibc_req) or "",
                    ))
                    continue

                miss = missing_versions(glibc_req, libc.provided)
                if miss:
                    findings.append(BinaryFinding(
                        path=rel, kind="missing_version", missing=miss,
                        required_max=max_glibc_version(glibc_req) or "",
                    ))

    return findings


# ---------------------------------------------------------------------------
# 报告
# ---------------------------------------------------------------------------
def format_report(root: str, libc: LibcInfo | None = None,
                  findings: list[BinaryFinding] | None = None) -> str:
    """Format LibcInfo as human-readable ABI compatibility report.    """
    if libc is None:
        libc = detect_libc(root)
    if findings is None:
        findings = scan_binaries(root)

    L: list[str] = []
    bar = "=" * 62
    L.append(bar)
    L.append(" C 库 ABI 地板检查")
    L.append(bar)
    L.append(f" 目标根: {root}")
    L.append("")

    L.append("【目标 C 库】")
    if libc.kind == "unknown":
        L.append("  ✗ 未找到 libc —— 目标系统不完整或路径不对")
    elif libc.kind == "musl":
        L.append("  ℹ musl（无符号版本机制）")
        L.append("    musl 不使用 GLIBC_x.y 版本表，二进制在 musl 上不靠版本匹配")
        L.append("    但 glibc 编译的二进制**无法**在 musl 上运行 —— 这是换 libc 的固有代价")
    else:
        L.append(f"  ✓ glibc  ABI 能力上限: {libc.max_version or '?'}")
        L.append(f"    提供版本数: {len(libc.provided)}")
        L.append(f"    路径: {libc.path}")
    L.append("")

    L.append("【扫描结果】")
    if not findings:
        L.append("  ✓ 未发现 ABI 地板高于目标的二进制")
    else:
        by_kind: dict = {}
        for f in findings:
            by_kind.setdefault(f.kind, []).append(f)
        if "missing_version" in by_kind:
            L.append(f"  ✗ {len(by_kind['missing_version'])} 个二进制要求的 GLIBC 版本"
                     f"高于目标提供的能力：")
            for f in by_kind["missing_version"][:15]:
                miss = ", ".join(sorted(f.missing))
                L.append(f"      {f.path}")
                L.append(f"        需要 {miss}   （该二进制最高要求 GLIBC {f.required_max}）")
            if len(by_kind["missing_version"]) > 15:
                L.append(f"      …… 另有 "
                         f"{len(by_kind['missing_version']) - 15} 个")
        if "musl_target" in by_kind:
            L.append(f"  ✗ {len(by_kind['musl_target'])} 个 glibc 二进制，"
                     f"但目标是 musl —— 这些程序无法运行：")
            for f in by_kind["musl_target"][:10]:
                L.append(f"      {f.path}")
    L.append("")

    if findings:
        L.append("【处置建议】")
        if libc.kind == "musl":
            L.append("  · 目标用 musl，但载荷里有 glibc 二进制 —— 两者不能混装")
            L.append("  · 要么把目标换成 glibc 系统，要么重新用 musl 工具链编译载荷")
        else:
            need = sorted({v for f in findings for v in f.missing})
            L.append(f"  · 目标 glibc 能力不足，缺少: {', '.join(need)}")
            L.append("  · 两条路：")
            L.append("    (a) 升级目标系统的 glibc —— 满足 ABI 地板后重装")
            L.append("    (b) 用与目标匹配的旧工具链重编这些二进制")
        L.append("  · 注意：这类问题在安装器阶段完全看不出来 —— 文件复制全部成功，")
        L.append("    只有用户双击那个程序时才会炸。必须在写盘前拦住。")
        L.append("")

    L.append(bar)
    return "\n".join(L)


# ---------------------------------------------------------------------------
# CLI: python3 -m core.libcabi <rootfs>
# ---------------------------------------------------------------------------
def main(argv: Iterable[str] | None = None) -> int:
    import argparse
    import shlex

    ap = argparse.ArgumentParser(description="YuchenOS C 库 ABI 地板检查器")
    ap.add_argument("root", help="目标 rootfs 目录（已挂载的根分区）")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    ap.add_argument("--shell", action="store_true",
                    help="输出 shell 可 eval 的键值对")
    args = ap.parse_args(list(argv) if argv is not None else None)

    libc = detect_libc(args.root)
    findings = scan_binaries(args.root)

    if args.shell:
        need = sorted({v for f in findings for v in f.missing})
        vals = {
            "LIBC_KIND": libc.kind,
            "LIBC_MAX": libc.max_version or "-",
            "ABI_CONFLICTS": str(len(findings)),
            "ABI_MISSING": ",".join(need) or "-",
            # ABI_OK=1 表示「没有冲突」（1=true），与常见布尔语义一致
            "ABI_OK": "1" if not findings else "0",
        }
        for k, v in vals.items():
            print(f"{k}={shlex.quote(v)}")
        # 退出码：0=兼容 1=有不兼容 2=目标不完整
        if libc.kind == "unknown":
            return 2
        return 1 if findings else 0

    if args.json:
        print(json.dumps({
            "root": args.root,
            "libc": libc.to_dict(),
            "findings": [f.to_dict() for f in findings],
            "ok": not findings and libc.kind != "unknown",
        }, ensure_ascii=False, indent=2))
    else:
        print(format_report(args.root, libc, findings))

    if libc.kind == "unknown":
        return 2
    return 1 if findings else 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
