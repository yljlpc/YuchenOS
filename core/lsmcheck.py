#!/usr/bin/env python3
"""
core/lsmcheck.py — LSM 安全配置静态检查器（零依赖）
================================================================
把 v6.12 static-calls LSM 重构拆解里的**排障契约**落成一个装进
安装器的零依赖检查器：不依赖 pyudev / 任何第三方包，只在安装介质
上直接读 /proc/cmdline 与 /sys/kernel/security/lsm，就能把「配了
却静默禁用 / 白名单写错 / permissive 陷阱 / 互斥踩坑」这几类
"引导完成 ≠ 系统安全" 的软缺陷在**写盘前**报出来。

当前内核基线：Linux 7.4-rc5（v6.12 源码事实仍然适用，7.x 向后兼容）。

核心语义（全部来自 v6.12 源码事实，7.4-rc5 仍然适用）：

1. `lsm=` 是**完整白名单**，不是"在默认基础上追加"。
   写进去的名字若不在 MUTABLE 集合（如 capability / ima / evm），
   是无效的 no-op。
2. EXCLUSIVE 模块（SELinux / AppArmor / Smack）**只有第一个**启用，
   其余被**静默禁用**（不报错）。
3. `security=` 与 `lsm=` 同时给定 → `lsm=` 覆盖 `security=` 并打 warning，
   后者被清空。
4. 模块 init() 失败只打一条 WARN，内核继续启动 —— dmesg 里的
   `LSM: <name> failed to initialize` 是**安全能力降级**信号，
   不是可忽略噪声（与 bootdiag 的 LSM_INIT_FAIL 规则联动）。
5. `permissive=1` 是陷阱：含义是"本应拒绝但被放行"，访问**已经发生**。

用法：
    python3 -m core.lsmcheck            # 在目标系统上自检
    python3 -m core.lsmcheck /proc/cmdline
    python3 -m core.lsmcheck /proc/cmdline --sysfs /sys/kernel/security/lsm
    python3 -m core.lsmcheck <cmdline_file> --shell   # 输出 KEY=VALUE 契约

退出码：0 = 无告警；1 = 有可执行的告警；2 = 输入不可读 / 无法解析。
"""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import asdict, dataclass, field

# ---------------------------------------------------------------------------
# 模块能力表 —— 全部取自 v6.12 源码事实
# ---------------------------------------------------------------------------
# EXCLUSIVE：带互斥标志的 major LSM。同时启用两个 → 后一个静默禁用。
# 注意 TOMOYO 只有 LEGACY_MAJOR，**没有** EXCLUSIVE，所以它不与 selinux 互斥。
EXCLUSIVE: frozenset = frozenset({"selinux", "apparmor", "smack"})

# NON_MUTABLE：写进 `lsm=` 白名单是无效 no-op 的模块。
#   capability  → FIRST（总是排在最前，不受白名单约束）
#   ima / evm   → LAST（总是排在最后，不受白名单约束）
NON_MUTABLE: frozenset = frozenset({"capability", "ima", "evm"})

# MUTABLE：真正能被 `lsm=` 白名单收编、被启停的模块集合。
# v6.12 默认串（SELinux 分支）：
#   landlock,lockdown,yama,loadpin,safesetid,selinux,smack,tomoyo,apparmor,ipe,bpf
MUTABLE: frozenset = frozenset({
    "landlock", "lockdown", "yama", "loadpin", "safesetid",
    "selinux", "smack", "tomoyo", "apparmor", "ipe", "bpf",
})

# 已知的全部模块名（用于校验白名单拼写 —— 拼错的模块名也会被静默丢弃）
KNOWN_MODULES: frozenset = EXCLUSIVE | NON_MUTABLE | MUTABLE


@dataclass
class LsmCheckReport:
    """LSM 配置检查报告。"""
    cmdline: str = ""
    active: str = ""                    # /sys/kernel/security/lsm 的 active 列表
    active_parsed: list[str] = field(default_factory=list)
    requested: list[str] = field(default_factory=list)   # lsm= 白名单
    legacy_security: list[str] = field(default_factory=list)  # security= 旧参数
    findings: list[dict] = field(default_factory=list)   # 逐条告警（含 severity）
    ok: bool = True

    @property
    def severities(self) -> list[str]:
        """所有 findings 的严重级别列表（high / warning / info），顺序与 findings 一致。"""
        return [f["severity"] for f in self.findings]

    def to_dict(self) -> dict:
        return asdict(self)


# ---------------------------------------------------------------------------
# 解析
# ---------------------------------------------------------------------------
def parse_cmdline(cmdline: str) -> dict:
    """把 /proc/cmdline 解析成参数 dict（保留同名参数的所有值）。"""
    params: dict = {}
    for token in cmdline.split():
        if "=" in token:
            key, val = token.split("=", 1)
        else:
            key, val = token, ""
        params.setdefault(key, []).append(val)
    return params


def read_active_sysfs(sysfs_path: str = "/sys/kernel/security/lsm") -> str:
    """读 /sys/kernel/security/lsm 的 active 列表（逗号分隔）。"""
    try:
        with open(sysfs_path) as fh:
            return fh.read().strip()
    except OSError:
        return ""


# ---------------------------------------------------------------------------
# 检查
# ---------------------------------------------------------------------------
def check(cmdline: str, active: str = "") -> LsmCheckReport:
    """对给定 cmdline 文本做静态检查。

    cmdline : /proc/cmdline 全文（或任意等价文本）
    active  : 可选，/sys/kernel/security/lsm 的 active 列表（用于交叉核对）
    """
    rep = LsmCheckReport(cmdline=cmdline)
    params = parse_cmdline(cmdline)

    rep.requested = _split_list(params.get("lsm", []))
    rep.legacy_security = _split_list(params.get("security", []))

    if active:
        rep.active = active
        rep.active_parsed = [a.strip() for a in active.split(",") if a.strip()]

    # 去重但保留顺序
    requested = _dedup(rep.requested)
    active_set = set(rep.active_parsed)

    # 1) lsm= 与 security= 同时给定 → lsm= 覆盖 security=（旧参数被清空）
    if requested and rep.legacy_security:
        _finding(rep, "override", "warning",
                 "lsm= 与 security= 同时给定",
                 f"lsm={','.join(requested)} 覆盖了旧 security={','.join(rep.legacy_security)}；"
                 "旧参数已被内核清空并打 warning。请只保留 lsm=。")

    # 2) 白名单里混入 NON_MUTABLE 模块 → 无效 no-op
    for name in requested:
        if name in NON_MUTABLE:
            _finding(rep, "non_mutable", "warning",
                    f"lsm= 白名单里的 {name} 是 no-op",
                    f"{name} 属于 FIRST/LAST 固定槽位，写进 lsm= 不会改变它的启用状态"
                    f"（capability 恒在首位、ima/evm 恒在末位）。请从白名单里移除，避免误导。")

    # 3) 白名单里拼错的模块名（既不在 KNOWN_MODULES 也不在 MUTABLE）
    for name in requested:
        if name not in KNOWN_MODULES:
            _finding(rep, "unknown_name", "warning",
                    f"lsm= 白名单里的 {name} 不是已知模块",
                    "该名字会被静默丢弃（白名单是完整白名单，没列出的 MUTABLE 模块会被禁用）。"
                    "请核对拼写或确认目标内核是否编译了该模块。")

    # 4) EXCLUSIVE 互斥：白名单里同时写了两个以上 EXCLUSIVE → 只有第一个生效
    excl = [n for n in requested if n in EXCLUSIVE]
    if len(excl) > 1:
        _finding(rep, "exclusive_conflict", "high",
                 f"lsm= 同时启用了多个互斥模块：{', '.join(excl)}",
                 "只有列表里的第一个会被启用，其余被**静默禁用**（不报错）。"
                 "若你想用其中的某一个，请只保留它；其余会从 active 列表里消失。")

    # 5) 交叉核对：白名单要求的 EXCLUSIVE 模块没出现在 active → 被互斥静默禁用
    if active_set:
        for name in requested:
            if name in EXCLUSIVE and name not in active_set:
                _finding(rep, "silently_disabled", "high",
                         f"白名单要求的 {name} 不在 active 列表",
                         f"active 实际为：{','.join(rep.active_parsed)}。"
                         f"{name} 很可能被列表中靠前的另一个 EXCLUSIVE 模块静默禁用。"
                         "这是最容易被误判成「配置没问题」的坑。")
        # active 里出现白名单没列的 EXCLUSIVE → 默认配置残留
        for name in active_set:
            if name in EXCLUSIVE and name not in requested:
                _finding(rep, "active_not_requested", "info",
                         f"active 里有 {name}，但 lsm= 白名单没列它",
                         "若你显式给了 lsm=，未列出的 MUTABLE 模块本应被禁用；"
                         "active 里仍出现说明白名单未生效或 active 是默认配置残留，请复查。")

    # 6) permissive=1 陷阱
    permissive_vals = params.get("permissive", [])
    for v in permissive_vals:
        if v in ("1", "true", "yes", "on"):
            _finding(rep, "permissive_trap", "high",
                     "permissive=1 —— 安全保护实际已失效",
                     "permissive=1 表示「本应拒绝但被放行」：访问**已经发生**，"
                     "只是没拦截。很多人看到 denial 日志就以为被拦下了，其实没有。"
                     "用它验证因果后必须恢复 enforcing，否则保护持续失效且日志持续增长。")

    rep.ok = not any(s in ("high", "warning") for s in rep.severities)
    return rep


def _split_list(values: list) -> list[str]:
    """内核 lsm= / security= 的值是逗号分隔串，按逗号拆成模块名列表。"""
    out: list[str] = []
    for v in values:
        for part in v.split(","):
            part = part.strip()
            if part:
                out.append(part)
    return out


def _dedup(seq: list[str]) -> list[str]:
    """去重并保留首次出现顺序，同时 strip 空白、丢弃空串。"""
    seen: set = set()
    out: list[str] = []
    for x in seq:
        x = x.strip()
        if x and x not in seen:
            seen.add(x)
            out.append(x)
    return out


def _finding(rep: LsmCheckReport, kind: str, severity: str,
             summary: str, detail: str = "") -> None:
    """向报告追加一条告警；severity 为 high/warning 时把 rep.ok 置 False。"""
    rep.findings.append({
        "kind": kind,
        "severity": severity,   # high / warning / info
        "summary": summary,
        "detail": detail,
    })
    if severity in ("high", "warning"):
        rep.ok = False


# ---------------------------------------------------------------------------
# 报告 / CLI
# ---------------------------------------------------------------------------
def format_report(rep: LsmCheckReport) -> str:
    """Format LsmCheckReport as human-readable security config report.    """
    lines = [
        "== LSM 安全配置检查（lsmcheck）==",
        f"  cmdline : {rep.cmdline or '<未提供>'}",
        f"  active  : {rep.active or '<未读 /sys/kernel/security/lsm>'}",
        f"  判定    : {'OK ✓ 无告警' if rep.ok else '有告警（见下）'}",
    ]
    if rep.requested:
        lines.append(f"  lsm= 白名单: {','.join(rep.requested)}")
    if rep.legacy_security:
        lines.append(f"  security= 旧参数: {','.join(rep.legacy_security)}")
    if rep.findings:
        lines.append("  逐条告警：")
        for f in rep.findings:
            lines.append(f"    [{f['severity']}] {f['summary']}")
            if f.get("detail"):
                lines.append(f"           {f['detail']}")
    else:
        lines.append("  无告警。")
    return "\n".join(lines)


def _shell_contract(rep: LsmCheckReport) -> None:
    """以 KEY=VALUE 形式打印报告契约，供 CI / 脚本消费。"""
    print(f"CMDLINE={rep.cmdline}")
    print(f"ACTIVE={rep.active or '-'}")
    print(f"OK={1 if rep.ok else 0}")
    print(f"REQUESTED={','.join(rep.requested) or '-'}")
    sev = ",".join(sorted(set(rep.severities))) or "-"
    print(f"SEVERITIES={sev}")
    kinds = ",".join(f["kind"] for f in rep.findings) or "-"
    print(f"FINDINGS={kinds}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="LSM 安全配置静态检查（lsm= 白名单 / EXCLUSIVE 互斥 / permissive 陷阱）")
    ap.add_argument("cmdline", nargs="?", default="",
                    help="/proc/cmdline 全文或等价文本")
    ap.add_argument("--sysfs", default="/sys/kernel/security/lsm",
                    help="active 列表的 sysfs 路径（合成测试可指向别处）")
    ap.add_argument("--shell", action="store_true", help="输出 KEY=VALUE 契约")
    args = ap.parse_args(argv)

    cmdline = args.cmdline
    if not cmdline and os.path.isfile("/proc/cmdline"):
        try:
            with open("/proc/cmdline") as fh:
                cmdline = fh.read().strip()
        except OSError:
            pass
    if not cmdline:
        print("用法：提供 cmdline 文本（或系统里有 /proc/cmdline）",
              file=sys.stderr)
        return 2

    active = read_active_sysfs(args.sysfs)
    rep = check(cmdline, active)
    if args.shell:
        _shell_contract(rep)
    else:
        print(format_report(rep))
    return 0 if rep.ok else 1


if __name__ == "__main__":
    sys.exit(main())
