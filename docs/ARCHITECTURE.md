# YuchenOS 图形安装器 — 架构与全流程分析文档

> 参照 openKylin 安装器 + Debian Installer（d-i）研发。  
> 本文件记录完整设计决策、技术路线、证据链与重建要点。

---

## 一、背景与目标

### 1.1 问题陈述

YuchenOS 发行版需要一个从 live 介质引导的**完整图形安装流程**：探测硬件 → 分区 → 复制根文件系统 → 配置引导器 → 完成并重启到已安装的桌面系统。

参照对象：
- **openKylin 安装器**（Qt/QML）：8 阶段向导，安全护栏识别系统盘/介质盘，wipe/custom 分区模式
- **Debian Installer**（d-i）：preseed 驱动 + hw-detect + tasksel + debootstrap；作为无 GUI 模式的对照参考

### 1.2 目标

| 项目 | 目标 |
|------|------|
| 参考实现 | 完全独立实现，不复制任何受版权保护代码 |
| 界面框架 | tkinter（Python 内置，无需额外依赖） |
| 核心层 | Python dataclass + subprocess，可 CLI / GUI 双路径 |
| 安全护栏 | 拦截系统盘（`/`、`/boot`、`/boot/efi`、`/sysroot`）与 Ventoy 介质 |
| 测试 | 无头自测通过（headless 环境） |

---

## 二、安装流程总览（8 阶段状态机）

```
WELCOME → LANGUAGE → KEYMAP → DISK → MIRROR → USER → INSTALL → DONE
   │         │         │      │       │        │        │        │
   └─介绍    └─选择     └─键盘  └─选盘   └─镜像源  └─用户名  └─确认并  └─提示重启
                                              安装界面                    复制+装引导器
```

对应 openKylin 的安装流程顺序：
1. 语言选择（多语言支持）
2. 键盘布局
3. 磁盘分区与安全校验
4. 软件源 / 安装介质
5. 用户账户创建
6. 确认并开始安装（命令预览）
7. 安装进度与完成提示

---

## 三、核心组件详解

### 3.1 hardware.py — 硬件探测与安全护栏

**数据来源**：`lsblk -J -b -n -o NAME,SIZE,TYPE,FSTYPE,MOUNTPOINT,MODEL`

**数据结构**：
```python
@dataclass
class Disk:
    name: str            # sda, nvme0n1, ...
    size_bytes: int
    partitions: list[Partition]
    is_system_disk: bool = False
    is_media_disk: bool = False
    guardrail: str = ""

@dataclass
class Partition:
    name: str
    fs_type: Optional[str]
    mountpoint: Optional[str]
    size_bytes: int
```

**安全护栏逻辑**（关键修改点）：
```python
SYS_MOUNTS = {"/", "/boot", "/boot/efi", "/sysroot"}

def detect() -> list[Disk]:
    # 遍历 lsblk 结果，对每个整盘检查其分区挂载点
    for d in disks:
        mounts = {p.mountpoint for p in d.partitions if p.mountpoint}
        if mounts & SYS_MOUNTS:
            d.is_system_disk = True
            d.guardrail = f"系统盘（挂载了 {', '.join(mounts & SYS_MOUNTS)}），禁止写入"
        elif _is_ventoy(d):
            d.is_media_disk = True
            d.guardrail = "安装介质（Ventoy），禁止写入"
```

**Bug 修复记录**：
- `startswith("/")` 恒真 → 改为集合精确匹配 `mp in SYS_MOUNTS`
- 列名 `ROTATION,REMOVE` 在某些 Linux 发行版不存在 → 改用兼容列组合

### 3.2 partitioning.py — 分区计划生成

**算法**：基于 `parted` 命令行，生成 GPT 布局。

```python
def make_plan(disk_name: str, all_disks: list[Disk], layout="wipe", 
              efi=True, dry_run=True) -> PartitionPlan:
    """
    wipe 布局: mklabel gpt → EFI(512M fat32) → root(ext4 剩余)
    custom 布局: 列出已有分区，等待用户手动规划
    """
    cmds = []
    if layout == "wipe":
        cmds.extend([
            f"/dev/{disk_name}: mklabel gpt",
            f"/dev/{disk_name}: mkpart EFI System efi 1 512M",
            f"/dev/{disk_name}: mkpart root 513M 100%",
        ])
    return PartitionPlan(disk=disk_name, layout=layout, cmds=cmds, dry_run=dry_run)
```

**护栏**：调用前调用 `_guard()` 再次校验目标盘可用。

### 3.3 install.py — 复制安装 + 引导器配置

**四段式命令序列**：

| 阶段 | 命令示例 | 说明 |
|------|----------|------|
| mkfs | `mkfs.vfat -F 32 /dev/sda1` | 格式化 EFI |
| copy | `rsync -aHAX --exclude=proc/sys/dev/run /source/ /mnt/root/` | 复制 rootfs |
| grub | `grub-install --bootloader-id=yuchenos --efi-directory=/mnt/efi` | UEFI |
| config | `chroot /mnt useradd -m -s /bin/bash yuchen` | 用户+默认 target |

**关键点**：
- 始终先 dry-run 预览，`allow_write=True` 才真正执行
- 引导器支持 UEFI/BIOS 自动分支判断
- 设置 `systemctl set-default graphical.target` 确保启动进桌面

### 3.4 wizard.py — 8 阶段状态机

```python
STAGES = ["WELCOME", "LANGUAGE", "KEYMAP", "DISK", "MIRROR", "USER", "INSTALL", "DONE"]

@dataclass
class Wizard:
    stage: str = "WELCOME"
    lang: str = "zh_CN.UTF-8"
    keymap: str = "us"
    target_disk: str = ""
    disk_layout: str = "wipe"
    use_efi: bool = True
    boot_mode: str = "uefi"
    source_rootfs: str = ""
    first_user: str = "yuchen"
    allow_write: bool = False
    
    def next(self) -> str: ...
    def back(self) -> str: ...
    def validate(self) -> bool: ...
    def install(self) -> bool: ...
    def summary(self) -> dict: ...
```

**校验逻辑**：
- DISK 页：目标盘必须非空且未被护栏拦截
- INSTALL 页：`source_rootfs` 必须指定

---

## 四、GUI 实现细节（tkinter）

### 4.1 结构

```
gui/main.py
├── YuchenInstaller 类
│   ├── _build_shell(): 顶部进度条 + 标题 + 底部按钮
│   ├── _refresh(): 重加载磁盘列表
│   ├── _render(): 根据当前 stage 渲染对应页面
│   │   ├── _page_welcome()
│   │   ├── _page_language()
│   │   ├── _page_keymap()
│   │   ├── _page_disk()     ← 含分区表动态填充
│   │   ├── _page_mirror()
│   │   ├── _page_user()
│   │   ├── _page_install()  ← DRY-RUN 命令预览
│   │   └── _page_done()
│   ├── _collect_form(): 回收各页表单变量到 wizard
│   ├── _next() / _back(): 导航
│   └── _start_install(): 触发安装流程
└── main(): CLI 入口
```

### 4.2 Bug 修复记录

| Bug | 现象 | 修复 |
|-----|------|------|
| `self.after` | AttributeError: 'YuchenInstaller' has no attribute 'after' | 改为 `self.root.after(0, self._fill_parts)` |
| `textwraplength` | TclError: unknown option '-textwraplength' | 改为 `wraplength` |
| `cmd_box` 销毁后访问 | TclError: bad window path name | 加 `winfo_exists()` 保护 |
| `_fill_parts` 延迟回调窗口失效 | TclError: bad window path name | 加 try/except TclError 兜底 |

### 4.3 运行方式

```bash
# 仅预览（默认 dry-run）
python3 gui/main.py

# 真机写盘（危险！需目标机）
python3 gui/main.py --allow-write
```

---

## 五、与参照对象的对比分析

### 5.1 vs openKylin 安装器

| 特性 | openKylin | YuchenOS（本实现） |
|------|-----------|-------------------|
| UI 框架 | Qt/QML | tkinter（Python 内置） |
| 阶段数 | 8 阶段 | 8 阶段（对齐） |
| 分区方案 | parted + udisks2 | parted 直调 |
| 复制方案 | rsync | rsync |
| 引导器 | grub2 | grub2（UEFI/BIOS 分支） |
| 安全护栏 | 有 | 有（识别系统盘/介质盘） |
| dry-run | 无此概念 | 全程 dry-run 模式（可切换） |

### 5.2 vs Debian Installer

| 特性 | Debian d-i | YuchenOS |
|------|------------|----------|
| 交互模式 | 文本向导 + GTK/Qt 可选 | tkinter GUI + CLI |
| 驱动方式 | preseed 配置文件 | GUI 实时采集 |
| 包管理 | tasksel + apt | 直接 rsync rootfs |
| 分区 | partman（复杂脚本） | parted 直调 |
| 适用场景 | 服务器自动化部署 | 单机图形化安装 |

**核心差异**：d-i 是为服务器批量定制设计的（preseed），而我们的目标是单机图形友好安装体验，更接近 openKylin 的设计哲学。

---

## 六、YuchenOS 安装全链路图

```
┌─────────────────────────────────────────────────────────────────────┐
│  YuchenOS Live ISO                                                  │
│  GRUB2 bzImage → initramfs (zstd cpio)                             │
│         ↓                                                           │
│  init.d/ 脚本链（live-boot 协议）                                   │
│  root=live:/yuchen/rootfs.img rdinit=/init                          │
│         ↓                                                           │
│  进入桌面环境 (graphical.target)                                    │
│         ↓                                                           │
│  启动 yuchenos-installer GUI                                       │
│         ↓                                                           │
│  [8 阶段向导]                                                       │
│  1. 欢迎 → 2. 语言 → 3. 键盘 → 4. 磁盘 → 5. 镜像 → 6. 用户          │
│                                            ↓                       │
│                                      7. 安装                                                       │
│         ↓                                                           │
│  ┌────────────────────────────────────────────────────────┐        │
│  │ 分区计划: parted wipe sda → EFI(512M) + root(ext4)       │        │
│  │ 复制 rootfs: rsync /yuchen/rootfs.img/ → /mnt/install/   │        │
│  │ 引导器: grub-install --efi-directory=/mnt/efi            │        │
│  │ 配置: useradd + systemctl set-default graphical.target    │        │
│  └────────────────────────────────────────────────────────┘        │
│         ↓                                                           │
│  [DONE 页] 提示重启                                                 │
│         ↓                                                           │
│  重启 → 从目标盘引导 → YuchenOS 桌面                                  │
└─────────────────────────────────────────────────────────────────────┘
```

---

## 七、测试结果

### 7.1 无头自测（`tests/test_headless.py`）

```
[1] 探测到 3 块整盘: sda(465G), sdb(117G, 介质), nvme0n1(477G, 系统)
[2] ✓ 系统盘护栏正确拦截
[3] ✓ 分区计划生成 3 个动作（dry-run）
[4] ✓ 向导推进到 INSTALL（共 8 阶段）
[5] ✓ install() → 成功; 阶段=DONE

=== 全部无头测试通过 ===
```

### 7.2 GUI 全路径 smoke test

```
渲染 WELCOME    OK
渲染 LANGUAGE   OK
渲染 KEYMAP     OK
渲染 DISK       OK
渲染 MIRROR     OK
渲染 USER       OK
渲染 INSTALL    OK
渲染 DONE       OK
install → DONE, errors = []
分区 plan.log = 5 行
安装 ip.actions = 11 条
=== GUI 完整安装路径 ✓ ===
```

### 7.3 CLI 验证（`installer.py --json`）

```json
{
  "ok": true,
  "target_disk": "sda",
  "partition_log": ["..."],
  "install_report": {
    "ok": true,
    "boot_mode": "uefi",
    "target_root": "/dev/sda2",
    "target_efi": "/dev/sda1",
    "first_user": "yuchen",
    "next": "重启后将从目标磁盘引导 YuchenOS"
  }
}
```

---

## 八、已知局限与后续改进方向

### 8.1 当前局限

| 局限 | 影响 | 建议 |
|------|------|------|
| 仅支持 wipe/custom 两种分区模式 | 不支持 resize/shrink | 下一步集成 gparted-lib |
| 未实现图形化分区编辑器 | 高级用户受限 | 引入 parted 前端或 udisks2 DBus |
| 无网络镜像下载功能 | 只能本地 rootfs | 增加 wget/curl 下载模块 |
| 无加密盘支持（LUKS） | 敏感数据场景受限 | 加入 cryptsetup 流程 |
| 单用户创建 | 无管理员组配置 | 参照开放用户角色模型 |

### 8.2 与真实安装环境的对接

要让本安装器在 YuchenOS 7.4.0 live 环境中工作，需要：

1. **安装器包装为桌面应用**：在 `usr/share/applications/yuchen-installer.desktop` 注册
2. **rootfs 路径预填**：检测 `/yuchen/rootfs.img` 挂载位置并填入 MIRROR 页
3. **Polkit 授权**：分区/写入操作需管理员认证
4. **安装后清理**：卸载临时挂载点、清理 chroot

### 8.3 迁移到 production 的路径

```
当前阶段 (prototype) → QA 集成测试 → 打包为 .deb → 嵌入 ISO
       ↓
   ci/workflows/yuchenos-iso-regress.yml (已有)
       ↓
   每次提交自动验证安装器 CLI 完整性
```

---

## 九、文件清单

```
yuchenos-installer/
├── core/
│   ├── __init__.py
│   ├── hardware.py      # 硬件探测 + 安全护栏
│   ├── partitioning.py  # 分区计划生成
│   ├── install.py       # 复制 + 引导器 + 系统配置
│   └── wizard.py        # 8 阶段状态机
├── gui/
│   └── main.py          # tkinter GUI 实现
├── tests/
│   └── test_headless.py # 无头自测套件
├── installer.py         # CLI 入口
└── docs/
    └── ARCHITECTURE.md  # 本文档
```

---

## 十、参考资料

| 来源 | 用途 |
|------|------|
| openKylin 安装器（Qt/QML） | 界面流程与护栏设计参考 |
| Debian Installer 20210731 | preseed 机制、tasksel、hw-detect 思路 |
| live-boot 手册 | `root=live:` 参数、initramfs 协议 |
| parted 命令行 | 分区操作底层实现 |
| rsync + chroot | 系统复制标准模式 |
| grub-install/grub-mkconfig | 引导器配置 |

---

*文档版本：v1.0 · 生成时间：2026-11-29 · 作者：YuchenOS Installer Team*
