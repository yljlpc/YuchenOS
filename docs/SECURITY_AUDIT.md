# Security Audit Module Architecture

## 概述

`core/security_audit.py` 是 YuchenOS 安装器的**第四阶段（Phase 4）**安全审计模块，提供安装后/安装前的系统安全态势评估能力。该模块采用**零依赖设计**（仅使用 Python 标准库），与 `bootdiag`、`lsmcheck`、`shirudo` 等诊断工具保持一致的风格。

---

## 设计目标

| 目标 | 说明 |
|------|------|
| **零外部依赖** | 不引入任何第三方库（如 psutil、pydantic），仅用 stdlib `os`/`stat`/`pathlib` |
| **可注入合成数据** | 所有公开 API 支持传入合成输入，无需真实文件系统即可在 CI 中运行 |
| **结构化报告** | 返回 dataclass 对象，便于程序化处理（CLI `--shell` KEY=VALUE 格式） |
| **清晰严重度分级** | 四级严重度：`clean` → `low` → `medium` → `high` |

---

## 核心功能

### 1. SUID/SGID 二进制扫描（`scan_suid`）

扫描根文件系统中所有带 SUID/SGID 位的可执行文件，并与白名单比对。

**判定逻辑：**
```
whitelist 命中 → severity = "ok"
未知路径在 bin/sbin/usr/bin/usr/sbin → severity = "high"
其他位置 → severity = "medium"
```

**内置白名单（`SUID_WHITELIST`）：**
- `/usr/bin/passwd`, `/bin/su`, `/usr/bin/mount` 等常见特权命令
- `/usr/lib/dbus-1/dbus-daemon-launch-helper`（D-Bus 启动助手）

**扩展点：** 可通过 `whitelist` 参数动态追加允许列表。

---

### 2. 挂载点权限检查（`check_mount_perms`）

验证关键挂载点的挂载选项是否符合安全基线。

**关键挂载点清单（`critical_paths`）：**
| 挂载点 | 必需选项 | 缺失时严重度 |
|--------|----------|-------------|
| `/boot`, `/boot/efi` | `noexec,nosuid,nodev` | `high` |
| `/tmp`, `/var/tmp` | `noexec,nosuid,nodev` | `medium` |
| `/home` | `noexec,nosuid,nodev` | `medium` |

**数据来源优先级：**
1. `proc_mounts` 参数（测试注入）
2. `/proc/mounts`（运行时）
3. `/etc/fstab`（备选）

---

### 3. 文件完整性基线（`file_integrity_baseline`）

检查关键系统文件的权限是否符合安全预期。

**受保护文件清单（`CRITICAL_FILES`）：**
| 文件 | 期望权限 |
|------|---------|
| `/etc/passwd` | `0o644` |
| `/etc/shadow` | `0o640` |
| `/etc/group` | `0o644` |
| `/etc/gshadow` | `0o640` |
| `/etc/ssh/sshd_config` | `0o600` |
| `/boot/grub/grub.cfg` | `0o644` |

**检测逻辑：**
- 实际权限 ≠ 预期权限 → `ok=False`，记录详细错误信息
- 文件不存在 → `ok=False`，标记为 "file not found"

---

### 4. 综合评估（`assess`）

合并三类检查结果，计算整体安全等级。

**严重度提升规则：**
```python
sev_rank = {"clean": 0, "low": 1, "medium": 2, "high": 3}
# 取三者中的最高值作为 overall_severity
```

**返回值：** `SecurityReport` dataclass，含：
- `suid_findings`: SUID/SGID 异常列表
- `mount_findings`: 挂载点问题列表
- `integrity_entries`: 文件完整性检查条目
- `overall_severity`: 汇总严重度
- `ok`: 布尔标志（是否为 clean）

---

## 数据模型

### `SuidFinding`
```python
@dataclass
class SuidFinding:
    path: str          # 完整路径
    mode: int          # 八进制权限模式
    kind: str          # "suid" | "sgid" | "both"
    severity: str      # "high" | "medium" | "low" | "ok"
    reason: str        # 人类可读描述
```

### `MountFinding`
```python
@dataclass
class MountFinding:
    device: str
    mountpoint: str
    fstype: str
    missing_opts: List[str]  # 如 ["noexec", "nosuid"]
    severity: str            # "high" | "medium"
```

### `IntegrityEntry`
```python
@dataclass
class IntegrityEntry:
    path: str
    expected_mode: int
    actual_mode: int
    ok: bool
    note: str              # "expected 0o640, got 0o755" 或 "file not found"
```

### `SecurityReport`
```python
@dataclass
class SecurityReport:
    rootfs: str
    suid_findings: List[SuidFinding]
    mount_findings: List[MountFinding]
    integrity_entries: List[IntegrityEntry]
    overall_severity: str      # "clean" | "low" | "medium" | "high"
    ok: bool
```

---

## CLI 接口

```bash
# 基本用法（扫描当前根文件系统）
python3 -m core.security_audit

# 指定根文件系统路径
python3 -m core.security_audit --rootfs /mnt/target

# 跳过某些检查
python3 -m core.security_audit --skip-suid --skip-integrity

# 追加白名单路径
python3 -m core.security_audit --whitelist /custom/bin/admin_tool

# 使用合成 /proc/mounts（测试专用）
python3 -m core.security_audit --mounts-file /tmp/test_mounts

# KEY=VALUE shell contract（CI 集成）
python3 -m core.security_audit --shell > /tmp/security_report.env
```

**Shell Contract 输出格式：**
```
ROOTFS=/
OK=1
SEVERITY=clean
SUID_COUNT=0
MOUNT_COUNT=0
INTEGRITY_VIOLATIONS=0
FINDINGS_SEVERITIES=-
```

---

## 测试策略

### 单元测试覆盖（`tests/test_security_audit.py`）

共 **10 个测试用例**，全部可在无头 CI 环境运行：

| 测试函数 | 验证场景 |
|---------|---------|
| `test_scan_suid_synthetic` | 临时目录内创建假 SUID 文件，验证白名单匹配 |
| `test_check_mount_perms_missing_opts` | 合成 `/proc/mounts`，验证缺失选项检测 |
| `test_file_integrity_baseline_correct` | 正确权限 → `ok=True` |
| `test_file_integrity_baseline_wrong` | 错误权限 → `ok=False` + 详细错误信息 |
| `test_assess_empty_findings` | 空输入 → `severity=clean, ok=True` |
| `test_assess_high_severity` | 高严重度输入 → `ok=False` |
| `test_format_report_clean` | 空报告格式化 |
| `test_format_report_with_failures` | 含失败项的报告格式化 |
| `test_shell_contract` | KEY=VALUE 输出结构验证 |
| `test_severities_property` | severity 聚合属性 |

### 合成数据注入模式

所有公开 API 均支持通过参数注入合成输入，避免对真实文件系统的依赖：

```python
# 测试 mount 检查时注入合成 /proc/mounts
findings = check_mount_perms(proc_mounts="""
/dev/sda1 /boot ext4 ro,noexec,nosuid,nodev 0 0
/dev/sda2 /home ext4 rw 0 0
""")
# /home 缺少 noexec/nosuid/nodev → severity="medium"
```

---

## 集成流程

### Phase 4 完整安装流程演示

`scripts/demo_full_install_flow.py` 展示了从网络镜像下载到安全审计的完整链路：

```
Step 1: Media Detection        → 模拟远程镜像下载
Step 2: Hardware Detection     → 探测块设备（过滤 guarded disk）
Step 3: Partition Plan         → 生成 LUKS/plain 分区方案
Step 4: Security Audit         → 运行完整安全检查
Step 5: Pipeline Summary       → 输出结构化报告
```

**运行方式：**
```bash
# 明文模式（默认）
python3 scripts/demo_full_install_flow.py --plain

# LUKS2 加密模式
python3 scripts/demo_full_install_flow.py --encrypted

# 指定目标盘
python3 scripts/demo_full_install_flow.py --target sdb --plain
```

### CI 集成

已在 `.github/workflows/yuchenos-iso-regress.yml` 中添加两步：

```yaml
- name: "Self-test: Security audit module (Phase 4)"
  id: st_security_audit
  continue-on-error: true
  run: python3 tests/test_security_audit.py

- name: "Self-test: Integration demo script"
  id: st_demo_script
  continue-on-error: true
  run: |
    python3 scripts/demo_full_install_flow.py --plain --dry-run
    python3 scripts/demo_full_install_flow.py --encrypted --dry-run
```

---

## 风险与注意事项

| 风险点 | 缓解措施 |
|-------|---------|
| 白名单不完整导致误报 | 提供 `--whitelist` 参数允许用户追加 |
| 挂载选项过于严格 | 当前仅检查 critical_paths，普通挂载点不受影响 |
| 权限检查依赖 root 用户 | 非 root 运行时部分文件无法读取 → 标记为 "file not found" |
| 大文件系统扫描性能 | 使用 `os.walk` 而非递归子进程调用；生产环境建议配合 `find` 预筛 |

---

## 与其他模块的关系

```
┌─────────────────────────────────────────────────────┐
│                 Phase 4 Security Audit               │
├─────────────────────────────────────────────────────┤
│  scan_suid()    ←→ 依赖 os.stat()                   │
│  check_mount_perms() ←→ 读取 /proc/mounts           │
│  file_integrity_baseline() ←→ 依赖 os.lstat()       │
│  assess()      ←→ 聚合三类结果                       │
└─────────────────────────────────────────────────────┘
                          ↓
            ┌───────────────────────────────┐
            │  scripts/demo_full_install_flow.py  │
            │  (network → partition → encrypt → audit) │
            └───────────────────────────────┘
                          ↓
            .github/workflows/yuchenos-iso-regress.yml
            (st_security_audit step)
```

---

## 扩展方向

1. **PCI/USB 设备白名单**：参考 `peripheral_db.py` 建立设备级准入控制
2. **SELinux/AppArmor 上下文检查**：与 `lsmcheck.py` 联动
3. **增量基线对比**：首次安装后生成基线快照，后续检测变更
4. **离线审计包**：打包成独立工具供 ISO 内的 live 环境使用

---

*最后更新：2026-12-02 | 版本基线：v0.9.0+phase4*
