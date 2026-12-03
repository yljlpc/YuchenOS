#!/usr/bin/env python3
"""
core/modaliascheck.py — 驱动自动加载链路检查器（零依赖）
================================================================
来自《MODULE_DEVICE_TABLE 工作原理及其在 modprobe/udev 中的应用》
（linux_kernel 合集第 1 篇）。

现有 peripheral.py 只回答「协议内核认不认得」（VID/PID 风险分级），
没回答另一半 —— 「认得之后，驱动模块到底能不能被 udev 自动加载起来」。

本篇把驱动自动加载的**整条链路**做成零依赖检查器：

    设备 MODALIAS → modules.alias(fnmatch 通配) → .ko 是否在 /lib/modules
                   → 是否被 blacklist → udev 规则有没有消费 MODALIAS

沿这条链逐段判定，输出结构化结论。全部只读文本（modules.alias /
modules.dep / modprobe.d），不依赖 pyudev / libkmod，安装介质上可直接跑。

核心语义（全部来自文章事实）：
1. 匹配用 fnmatch 风格通配：modules.alias 里 `usb:v046DpC52Bd*dc*...`
   这种带 `*` 的 pattern 去对设备的 MODALIAS。
2. blacklist **只拦截 alias 触发的自动加载**；直接 `modprobe <模块名>`
   不受影响。所以「被 blacklist」≠「驱动没了」，而是「热插拔不会自动拉」。
3. 驱动若 built-in（编进内核），走 modules.builtin.alias，udev 不会再加载，
   属于正常情况，不算缺陷。
4. udev 标准规则 80-drivers.rules 里 `RUN+="kmod load $env{MODALIAS}"`
   是自动加载的触发点；规则缺失 = MODALIAS 生成了但没人消费。

用法：
    python3 -m core.modaliascheck "usb:v046DpC52Bd01dc*dsc*dp*ic03isc01ip02in*"
    python3 -m core.modaliascheck <modalias> --moddir /lib/modules/$(uname -r)
    python3 -m core.modaliascheck <modalias> --shell   # 输出 KEY=VALUE 契约
"""

from __future__ import annotations

import argparse
import fnmatch
import os
import sys
from dataclasses import asdict, dataclass, field
from typing import Callable


# ---------------------------------------------------------------------------
# 数据模型
# ---------------------------------------------------------------------------
@dataclass
class AliasMatch:
    """一条 modules.alias 命中：pattern → 模块名。"""
    pattern: str
    module: str
    source: str = ""          # modules.alias / modules.builtin.alias / modprobe.d

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class LinkReport:
    """驱动自动加载链路的整段判定结果。"""
    modalias: str = ""
    matches: list[AliasMatch] = field(default_factory=list)   # alias 通配命中
    available_modules: list[str] = field(default_factory=list)  # 确实存在的 .ko
    builtin_modules: list[str] = field(default_factory=list)   # built-in（走 builtin alias）
    blacklisted: list[str] = field(default_factory=list)      # 被 modprobe.d 拉黑
    verdict: str = "UNKNOWN"   # OK / BUILTIN_OK / MODULE_MISSING / BLACKLISTED / NO_ALIAS_MATCH / UDEV_GAP
    findings: list[dict] = field(default_factory=list)
    ok: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


# ---------------------------------------------------------------------------
# 文本解析（零依赖：只读 modules.alias / modules.dep / modprobe.d）
# ---------------------------------------------------------------------------
def parse_modules_alias(path: str) -> list[AliasMatch]:
    """解析 modules.alias（文本）：每行 `alias <pattern> <module> [<extra>]`。

    文章事实：alias 数据库是 depmod 汇总的，pattern 可带 `*` 通配。
    """
    out: list[AliasMatch] = []
    if not os.path.isfile(path):
        return out
    try:
        with open(path, errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                parts = line.split()
                if len(parts) < 3 or parts[0] != "alias":
                    continue
                pattern, module = parts[1], parts[2]
                out.append(AliasMatch(pattern=pattern, module=module,
                                      source=os.path.basename(path)))
    except OSError:
        return out
    return out


def _find_module_file(moddir: str, module: str, is_builtin: bool) -> str:
    """给定模块名，在 moddir（或其 builtin 区）找 .ko，返回相对路径或 ''。

    depmod 的 modules.dep 按目录组织，这里退化成遍历找 `<module>.ko*`。
    """
    if not moddir or not os.path.isdir(moddir):
        return ""
    for root, _dirs, files in os.walk(moddir):
        for f in files:
            if f == module + ".ko" or f.startswith(module + ".ko."):
                return os.path.join(root, f)
    return ""


def parse_blacklists(moddir: str) -> list[str]:
    """收集 modprobe.d 里 blacklist 的模块名。

    文章事实：blacklist 只拦 alias 触发的自动加载；要彻底禁用得
    `install <mod> /bin/false`。这里只认 blacklist（与自动加载链路相关的那部分）。
    """
    out: list[str] = []
    if not moddir:
        return out
    candidates = [
        os.path.normpath(os.path.join(moddir, "..", "modprobe.d")),
        os.path.join(moddir, "modprobe.d"),
        "/lib/modprobe.d",
        "/etc/modprobe.d",
    ]
    seen = set()
    for d in candidates:
        if not os.path.isdir(d):
            continue
        try:
            for fn in os.listdir(d):
                if not fn.endswith(".conf"):
                    continue
                with open(os.path.join(d, fn), errors="replace") as fh:
                    for line in fh:
                        line = line.strip()
                        if line.startswith("blacklist"):
                            parts = line.split()
                            if len(parts) >= 2 and parts[1] not in seen:
                                seen.add(parts[1])
                                out.append(parts[1])
        except OSError:
            continue
    return out


def parse_udev_kmod_rule(rules_dir: str = "/usr/lib/udev/rules.d") -> bool:
    """80-drivers.rules 里有没有 `kmod load $env{MODALIAS}` 这类自动加载规则。

    文章事实：systemd-udevd 内置 kmod 命令消费 MODALIAS。规则缺失 =
    MODALIAS 生成了但没人消费（UEDEV_GAP）。
    """
    if not os.path.isdir(rules_dir):
        return False
    marker = "kmod load"
    try:
        for fn in os.listdir(rules_dir):
            if not fn.endswith(".rules"):
                continue
            with open(os.path.join(rules_dir, fn), errors="replace") as fh:
                for line in fh:
                    if marker in line:
                        return True
    except OSError:
        return False
    return False


# ---------------------------------------------------------------------------
# 核心判定
# ---------------------------------------------------------------------------
def _finding(rep: LinkReport, kind: str, summary: str, detail: str = "",
             severity: str = "info") -> None:
    """向报告追加一条链路判定结论（kind / summary / detail / severity）。"""
    rep.findings.append({"kind": kind, "summary": summary,
                         "detail": detail, "severity": severity})


def match_modalias(modalias: str, alias_db: list[AliasMatch]) -> list[AliasMatch]:
    """用设备的 MODALIAS 去 fnmatch 命中 alias 数据库。

    双向通配：数据库 pattern 可能带 `*`（如 usb:v046DpC52Bd*dc*），
    设备 MODALIAS 也可能带 `*`。fnmatch 对「带星号的被匹配串」不展开，
    所以：先按「数据库 pattern 匹配 设备串」试一次；若设备串本身含 `*`，
    再做一次「把设备串当 pattern 匹配数据库 pattern」。任一命中即记为匹配。
    """
    hits: list[AliasMatch] = []
    for am in alias_db:
        pat = am.pattern
        if fnmatch.fnmatchcase(modalias, pat) or (
                "*" in modalias and fnmatch.fnmatchcase(pat, modalias)):
            hits.append(am)
    return hits


def check(modalias: str,
          moddir: str = "",
          alias_db: list[AliasMatch] | None = None,
          builtin_alias_db: list[AliasMatch] | None = None,
          blacklisted: list[str] | None = None,
          udev_has_kmod_rule: bool | None = None,
          udev_rules_dir: str = "/usr/lib/udev/rules.d",
          mod_file_exists: Callable[[str], bool] | None = None) -> LinkReport:
    """沿 MODALIAS 链路逐段判定驱动能否被 udev 自动加载。

    mod_file_exists : 可选 callable(module)->bool，注入「该模块 .ko 是否存在」
                      的判定（合成测试时传内存函数，避免依赖真实文件系统）。
    udev_rules_dir  : udev rules.d 目录（合成测试可指向别处）。
    """
    rep = LinkReport(modalias=modalias)

    if alias_db is None:
        alias_db = (parse_modules_alias(os.path.join(moddir, "modules.alias"))
                    if moddir else [])
    if builtin_alias_db is None:
        builtin_alias_db = (parse_modules_alias(os.path.join(moddir, "modules.builtin.alias"))
                           if moddir else [])
    bl = blacklisted if blacklisted is not None else (
        parse_blacklists(moddir) if moddir else [])
    if udev_has_kmod_rule is None:
        udev_has_kmod_rule = parse_udev_kmod_rule(udev_rules_dir)

    # 1) alias 通配命中
    rep.matches = match_modalias(modalias, alias_db)
    # 2) 命中的模块里，哪些其实被 blacklist 了
    rep.blacklisted = [am.module for am in rep.matches if am.module in bl]
    # 3) 命中的模块里，哪些确实有 .ko 文件
    for am in rep.matches:
        if am.module in rep.blacklisted:
            continue
        exists = (mod_file_exists(am.module) if mod_file_exists
                  else bool(_find_module_file(moddir, am.module, False)))
        if exists:
            rep.available_modules.append(am.module)
    # 4) built-in 命中（走 builtin alias，udev 不再加载 = 正常）
    for am in match_modalias(modalias, builtin_alias_db):
        rep.builtin_modules.append(am.module)

    # ---- 定 verdict（按优先级从高到低）----
    if rep.blacklisted and not rep.available_modules:
        rep.verdict = "BLACKLISTED"
        _finding(rep, "blacklisted", "自动加载被 blacklist 拦下",
                 f"模块 {', '.join(sorted(set(rep.blacklisted)))} 被 modprobe.d blacklist；"
                 "热插拔不会自动拉，需手动 modprobe（blacklist 不拦手动加载）。",
                 "warning")
    elif rep.available_modules:
        rep.verdict = "OK"
        _finding(rep, "ok", "驱动可被自动加载",
                 f"alias 命中且模块 {', '.join(sorted(set(rep.available_modules)))} 的 .ko 存在。")
        if not udev_has_kmod_rule:
            _finding(rep, "udev_gap", "缺少 udev kmod 自动加载规则",
                     "驱动在，但 80-drivers.rules 没找到 `kmod load $MODALIAS`，"
                     "热插拔可能不会自动拉（需人工 modprobe）。", "warning")
    elif rep.builtin_modules:
        rep.verdict = "BUILTIN_OK"
        _finding(rep, "builtin", "驱动已 built-in（正常）",
                 f"模块 {', '.join(sorted(set(rep.builtin_modules)))} 编进内核，"
                 "udev 走 modules.builtin.alias，不会再加载 .ko —— 这是正常情况，不是缺陷。")
    else:
        if rep.matches:
            rep.verdict = "MODULE_MISSING"
            _finding(rep, "module_missing", "alias 命中但 .ko 缺失",
                     f"alias 命中模块 {', '.join(sorted({am.module for am in rep.matches}))}"
                     " 但在 /lib/modules 下找不到对应 .ko —— 模块没装进目标系统。",
                     "high")
        else:
            rep.verdict = "NO_ALIAS_MATCH"
            _finding(rep, "no_alias_match", "无任何 alias 命中该 MODALIAS",
                     "该设备在 modules.alias / builtin.alias 里找不到通配匹配 —— "
                     "驱动没声明 MODULE_DEVICE_TABLE，或 depmod 未重新生成 alias 库。"
                     "沿 ID 表→alias→modules.alias 这条链逐段核查。", "high")
        if not udev_has_kmod_rule:
            _finding(rep, "udev_gap", "且缺少 udev kmod 自动加载规则",
                     "即使补上驱动，热插拔也不会自动拉。", "warning")

    rep.ok = rep.verdict in ("OK", "BUILTIN_OK")
    return rep


# ---------------------------------------------------------------------------
# 便捷构造：从 peripheral 的 USB 设备生成 MODALIAS
# ---------------------------------------------------------------------------
def usb_modalias(vid: str, pid: str,
                 bcd_device: str = "",
                 dc: str = "", sc: str = "", dp: str = "",
                 ic: str = "", isc: str = "", ip: str = "",
                 inum: str = "") -> str:
    """按文章 USB MODALIAS 格式拼出可匹配的 pattern。

    格式：usb:v<VID>p<PID>d<BcdDevice>dc<dsc>dsc<scs>dp<dp>ic<ic>isc<isc>ip<ip>in<in>
    未知字段填 `*`（与 modules.alias 里未指定字段输出 `*` 一致）。
    """
    def g(v: str, default: str = "*") -> str:
        """取字段值：空串或 `*` 时回退到 default（USB 场景 default='*'）。"""
        return v if v and v != "*" else default
    return (f"usb:v{g(vid, '0000')}p{g(pid, '0000')}"
            f"d{g(bcd_device)}dc{g(dc)}dsc{g(sc)}dp{g(dp)}"
            f"ic{g(ic)}isc{g(isc)}ip{g(ip)}in{g(inum)}")


def pci_modalias(vid: str, did: str,
                 svid: str = "", sdid: str = "",
                 class_code: str = "", sub_class: str = "",
                 interface: str = "", revision: str = "") -> str:
    """按内核 PCI MODALIAS 格式拼出可匹配的 pattern。

    内核驱动用 MODULE_DEVICE_TABLE(pci, ...) 声明
    `pci:v<VENDOR> d<DEVICE> sv<SUBVENDOR> sd<SUBDEVICE> c<CLASS>s<SUBCLASS>f<INTERFACE>r<REVISION>`。
    modules.alias 里 depmod 会为不同匹配粒度生成多条 alias（如
    `pci:v10DEd1234*` 与 `pci:v10DEd1234sv*sd*...`），因此这里的构造
    采用 4 字段简化形式（只保留 vid/did + 厂商可选的 svid/sdid），
    未知字段填 `*`，与 modules.alias 中未指定字段输出 `*` 的约定一致。

    参数全为十六进制字符串（不带 0x 前缀）。例如：
        pci_modalias("10de", "1b06")           -> "pci:v10DEDd1B06*"
        pci_modalias("8086", "590b", svid="8086") -> "pci:v8086Dd590Bsv8086*"
    注意：PCI 字段按内核约定用小写 d 表示 device（区别于 USB 的大写 d=bcDevice），
    匹配时 fnmatch 区分大小写，务必保持与 modules.alias 里的写法一致。
    """
    def g(v: str, default: str = "*") -> str:
        """取字段值：空串或 `*` 时回退到 default，并转大写（PCI 字段大写）。"""
        return v.upper() if v and v != "*" else default
    return (f"pci:v{g(vid, '0000')}Dd{g(did, '0000')}"
            f"sv{g(svid, '0000')}sd{g(sdid, '0000')}")


def platform_modalias(name: str, data: str = "") -> str:
    """按内核 platform MODALIAS 格式拼出可匹配的 pattern。

    platform 设备的 MODALIAS 就是驱动声明的设备名（MODULE_DEVICE_TABLE(platform,
    里 .compatible = 的字符串），例如 `sdhci-msm` / `imx6q-fsl-guspi`。
    构造很简单：`platform:<name>`（可选 `platform:<name>:<data>` 带数据）。
    未知/未指定时 name 必须显式给（platform 设备没有 vid/did 可兜底）。
    """
    if not name:
        return "platform:*"
    return f"platform:{name}" + (f":{data}" if data else "")


# ---------------------------------------------------------------------------
# CLI / 报告
# ---------------------------------------------------------------------------
def format_report(rep: LinkReport) -> str:
    """Format LinkReport as human-readable driver availability report.    """
    lines = [
        "== 驱动自动加载链路检查（modaliascheck）==",
        f"  MODALIAS : {rep.modalias or '<未提供>'}",
        f"  判定      : {rep.verdict}"
        + ("  ✓ 可自动加载" if rep.ok else "  ✗ 需人工处理"),
    ]
    if rep.matches:
        lines.append("  alias 命中 : "
                    + ", ".join(f"{am.module} ({am.source or '?'})"
                                 for am in rep.matches))
    if rep.available_modules:
        lines.append(f"  可用 .ko   : {', '.join(sorted(set(rep.available_modules)))}")
    if rep.builtin_modules:
        lines.append(f"  built-in   : {', '.join(sorted(set(rep.builtin_modules)))}")
    if rep.blacklisted:
        lines.append(f"  blacklisted: {', '.join(sorted(set(rep.blacklisted)))}")
    if rep.findings:
        lines.append("  逐段结论：")
        for f in rep.findings:
            lines.append(f"    [{f['severity']}] {f['summary']}")
            if f.get("detail"):
                lines.append(f"           {f['detail']}")
    return "\n".join(lines)


def _shell_contract(rep: LinkReport) -> None:
    """--shell 输出：KEY=VALUE 契约，供 CI / 脚本消费。"""
    print(f"MODALIAS={rep.modalias}")
    print(f"VERDICT={rep.verdict}")
    print(f"OK={1 if rep.ok else 0}")
    print(f"MATCHES={','.join(sorted({am.module for am in rep.matches})) or '-'}")
    print(f"AVAILABLE={','.join(sorted(set(rep.available_modules))) or '-'}")
    print(f"BUILTIN={','.join(sorted(set(rep.builtin_modules))) or '-'}")
    print(f"BLACKLISTED={','.join(sorted(set(rep.blacklisted))) or '-'}")
    kinds = ",".join(f["kind"] for f in rep.findings) or "-"
    print(f"FINDINGS={kinds}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="驱动自动加载链路检查（MODALIAS → alias → .ko → blacklist → udev）")
    ap.add_argument("modalias", nargs="?", default="",
                   help="设备 MODALIAS 字符串（或 --vid/--pid 构造 USB MODALIAS）")
    ap.add_argument("--moddir", default="",
                   help="/lib/modules/$(uname -r) 根目录")
    ap.add_argument("--vid", default="", help="USB VID（十六进制，构造 USB MODALIAS 用）")
    ap.add_argument("--pid", default="", help="USB PID")
    ap.add_argument("--pci-vid", default="", help="PCI 厂商 ID（十六进制，构造 PCI MODALIAS 用）")
    ap.add_argument("--pci-did", default="", help="PCI 设备 ID（十六进制）")
    ap.add_argument("--pci-svid", default="", help="PCI 子系统厂商 ID（可选）")
    ap.add_argument("--pci-sdid", default="", help="PCI 子系统设备 ID（可选）")
    ap.add_argument("--platform", default="", help="platform 设备名（构造 platform MODALIAS 用，如 sdhci-msm）")
    ap.add_argument("--platform-data", default="", help="platform MODALIAS 的数据段（可选）")
    ap.add_argument("--udev-rules", default="/usr/lib/udev/rules.d",
                    help="udev rules.d 目录（合成测试可指向别处）")
    ap.add_argument("--shell", action="store_true", help="输出 KEY=VALUE 契约")
    args = ap.parse_args(argv)

    modalias = args.modalias
    if not modalias and (args.vid or args.pid):
        modalias = usb_modalias(args.vid, args.pid)
    if not modalias and (args.pci_vid or args.pci_did):
        modalias = pci_modalias(args.pci_vid, args.pci_did,
                                svid=args.pci_svid, sdid=args.pci_sdid)
    if not modalias and args.platform:
        modalias = platform_modalias(args.platform, args.platform_data)
    if not modalias:
        print("用法：提供 MODALIAS，或用 --vid/--pid（USB）、--pci-vid/--pci-did（PCI）、"
              "--platform（platform）构造", file=sys.stderr)
        return 2

    rep = check(modalias, moddir=args.moddir, udev_rules_dir=args.udev_rules)

    if args.shell:
        _shell_contract(rep)
    else:
        print(format_report(rep))
    return 0 if rep.ok else 1


if __name__ == "__main__":
    sys.exit(main())
