# 驱动自动加载、LSM 安全配置与冷数据探测 —— 萃取融合报告

> 来源：`linux_kernel` 微信合集（10 篇驱动/内核机制专题）+ LSM 静态调用重构拆解
> 本地：`core/modaliascheck.py`、`core/lsmcheck.py`、`core/bootdiag.py`（OOM/fork 软告警）
> 提交：`feat(diag): 驱动自动加载链路 + LSM 安全配置静态检查`

---

## 一、本轮萃取范围

`linux_kernel` 合集共 10 篇，标题清单（按合集顺序）：

| # | 标题 | 融合判定 |
|---|---|---|
| 1 | Linux 内核 MODULE_DEVICE_TABLE 工作原理及其在 modprobe/udev 中的应用 | ✅ **已落地** → `modaliascheck.py` |
| 2 | Linux completion 机制：原理与工程应用 | 📚 知识储备（内核同步原语，与安装器无直接工程接口） |
| 3 | Linux kselftest：架构、原理与 amdgpu DRM 实践 | 📚 参考（测试架构，安装器已有 headless 自测体系） |
| 4 | Kernel Workqueue 设计架构、软件实现及其在 GPU Scheduler 中的应用 | 📚 参考（GPU 调度内部机制） |
| 5 | 中断架构与 Linux 中断系统概论 | ✅ **已落地** → `irqdiag.py`（不依赖该文正文，基于公开 /proc/interrupts 契约） |
| 6 | dma_fence 信号临界区的死锁防护机制与原理 | 📚 参考 |
| 7 | GPU/PCIe RAS 架构及软件实现 | 📚 参考 |
| 8 | 内核 uevent 机制及其与 Mesa、ROCm 的交互技术研究 | ✅ 已并入 modaliascheck 的 udev 链路段 |
| 9 | 内核 FPU 工作机制与 GPU 浮点处理架构的对比研究 | 📚 参考 |
| 10 | 内核 DMA 映射锁（DMA Map Lock）工作原理及软件应用研究 | 📚 参考 |

**抓取现状**：第 1、2、8 篇拿到全文；第 5 篇（中断）正文被微信反爬挡死
（18KB 占位页），但落地方案**不依赖该文内容**，仅基于 Linux 跨版本稳定的
`/proc/interrupts` + `/proc/irq/*/affinity` 公开契约，可自测可复现；
其余 5 篇（第 3、4、6、7、9、10 篇）长链被反爬挡死，只取到标题，已如实标注。

## 二、核心可落地价值：驱动自动加载链路（第 1 + 8 篇）

现有 `core/peripheral.py` 只回答**「协议内核认不认得」**（VID/PID 四级风险分级），
没回答另一半——**「认得之后，驱动模块到底能不能被 udev 自动加载起来」**。

这正是 MODULE_DEVICE_TABLE + uevent + modprobe 三段链路要补的缺口。
沿链路逐段验证（文章第 8 节结论原文）：

```
ID 表 → alias → modules.alias → MODALIAS → udev rule → kmod
```

`modaliascheck.py` 把这条链做成零依赖检查器，输出结构化判定：

| verdict | 含义 | 处置 |
|---|---|---|
| `OK` | alias 命中且 .ko 在、udev 规则在位 | 可自动加载 |
| `BUILTIN_OK` | 走 modules.builtin.alias（编进内核） | 正常，非缺陷 |
| `MODULE_MISSING` | alias 命中但 .ko 缺失 | **装完设备起不来** |
| `BLACKLISTED` | 命中模块被 modprobe.d 拉黑 | 热插拔不自动拉 |
| `NO_ALIAS_MATCH` | 设备 MODALIAS 无任何通配命中 | 驱动没声明 ID 表 / depmod 未跑 |

**关键工程事实**（全部来自文章，非口号）：
- 匹配用 `fnmatch` 风格通配；blacklist **只拦 alias 触发的自动加载**，
  直接 `modprobe <模块名>` 不受影响——所以「被 blacklist」≠「驱动没了」。
- 驱动 built-in 时 udev 走 `modules.builtin.alias`，不再加载 .ko，属正常。
- `80-drivers.rules` 的 `RUN+="kmod load $env{MODALIAS}"` 是自动加载触发点，
  规则缺失 = MODALIAS 生成了但没人消费。

### 融合点
`installer.py --peripherals --driver-check`：对每个探测到的 USB 设备
用 `usb_modalias(vid, pid, ic)` 构造 MODALIAS，跑链路判定，
有 `MODULE_MISSING / NO_ALIAS_MATCH / BLACKLISTED` 时返回非 0，
CI 可直接发现「装完系统后某 USB 设备驱动拉不起来」。

## 三、LSM 安全配置静态检查（LSM 静态调用重构拆解）

`lsmcheck.py` 把 v6.12 static-calls LSM 重构里的**排障契约**落成零依赖检查器。
核心语义（全部源码事实）：

1. `lsm=` 是**完整白名单**（非追加）；写进 NON_MUTABLE 模块
   （capability/ima/evm）是无效 no-op。
2. EXCLUSIVE 模块（selinux/apparmor/smack）同时启用 → **只有第一个生效，
   其余静默禁用**（不报错）。
3. `lsm=` 与 `security=` 同时给定 → `lsm=` 覆盖并清空后者。
4. 模块 init() 失败只打一条 WARN、内核继续启动 —— dmesg 里
   `LSM: <name> failed to initialize` 是**安全能力降级**信号，不是噪声。
5. `permissive=1` 是陷阱：含义是「本应拒绝但被放行」，访问**已经发生**。

### 融合点
- `install.py` 写盘前预检挂 `lsm_preflight()`：解析 rootfs 的
  `/etc/default/grub` 启动 cmdline，做 LSM 静态检查。
  与 ABI/Wayland 同级处置——**不阻断安装**（安全降级不该卡住安装本身），
  但真写时记入 log 明确告知「装好的系统安全边界比预期窄」。
- `bootdiag.py` 已有 `LSM_INIT_FAIL` 软告警规则（模块 init 失败），
  与 lsmcheck 形成「写盘前静态查 + 引导后日志查」的闭环。

## 四、bootdiag 补内存/进程管理软告警

「引导完成 ≠ 系统健康」同一条纪律，向内存管理（OOM）与进程状态（fork 失败）
补两条软告警规则（soft 级，不中断启动但已降级）：

- `OOM_KILL`：`Out of memory: Killed process` / `oom-kill:constraint=` /
  `Memory cgroup out of memory` —— 内核 OOM killer 已杀一个进程。
  启动阶段就 OOM 优先怀疑 rootfs 塞了过多/过重常驻服务，或 swap 太小。
- `FORK_FAIL`：`fork: Can't allocate task` / `fork: retry: Resource temporarily
  unavailable` / `Cannot allocate memory` —— 进程创建失败，通常是 OOM 下游
  或 PID/zombie 堆积。zombie 在串口日志里通常不直接告警，需 `ps` 观测 `Z` 状态。

**反误判**：服务层的「Memory cgroup limit reached」措辞不会触发内核 OOM 规则
（自测 `test_no_false_positive_on_oom_wording` 锁定）。

## 五、rootfs 冷数据探测（agedu 风格）

`colddata.py` 把《Linux 运维神器 agedu》的核心纪律落成零依赖检查器：
**清理逻辑是「又大 + 很久没人碰」，不是「大就删」。**

- 双条件判冷：总大小 ≥ 门槛 **且** 最后活跃 > N 天。最后活跃取
  `max(atime, mtime)`（较新者），最保守 —— 不漏判仍在被读的文件。
- atime 可靠性探测：读 `/proc/self/mountinfo` 判挂载 `noatime`，
  不可靠就退化为 mtime 并在报告里**明确标注**（不假装 atime 可信）。
- 受保护系统目录（`/boot`、`/etc`、`/lib/modules`、`/lib/firmware`）
  命中时标红为「禁止清理」，只提示不推荐删，不计入可回收量。
- 只读不删：全程 `os.stat` 不改任何文件，删不删由用户拍板
  （先归档观察，再决定）。

**融合入口**：`installer.py --cold-data`（与 `--peripherals` 同级的独立
体检模式），`--cold-root` 指定要扫的 rootfs。冷数据体检是「只读建议」，
不因有候选而返回非 0 —— 不阻断安装。

（7 项合成自测：双条件判冷 / 热大文件排除 / 受保护目录标红 /
atime 较新不漏判 / noatime 退化标注 / 空目录降级 / CLI JSON 契约，全过。）

## 六、中断系统诊断器（合集第 5 篇主题，零依赖落地）

`irqdiag.py` 把「这台机器的中断分布健不健康」做成零依赖诊断器。
合集第 5 篇《中断架构与 Linux 中断系统概论》正文被微信反爬挡死，
**本模块不依赖该文任何正文**，只依赖 Linux 跨版本稳定的公开契约：
`/proc/interrupts`（每中断源每 CPU 的单调计数 + 类型 + 设备）与
`/proc/irq/*/affinity`（亲和性）。因此可自测、可复现、可在安装介质上直接跑。

核心语义（全部来自公开契约，非文章口号）：
- `/proc/interrupts` 第一行是表头（CPU0 CPU1 ...），后续每行：
  `<name>:  <count0> <count1> ...  [pin-sense] <type> <device>`。
- 非设备中断行（NMI / LOC=local timer / RES / CAL 等 SMP 内部中断）
  **没有** device 字段，行尾只有计数 —— 解析必须按「数字列数 + 是否
  有 device 尾列」区分，不能假设每行都是设备中断。
- IO-APIC 设备中断行在 type 与 device 之间还有一列 **pin-sense**
  （形如 `2-edge` / `0-fasteoi`），解析时必须跳过它，否则会被误并进 device。
- 中断计数是**单调递增**的绝对值；「饱和」判定需要**两次采样做差**
  （单次快照无法判增速）—— 所以提供 `sample()` + `delta()` 两阶段。

健康度五档（与 bootdiag 同纪律 —— 每条结论指回可观测证据）：

| verdict | 含义 |
|---|---|
| `HEALTHY` | 有正常中断计数，无饱和 / 无异常 |
| `DEGRADED` | 两次采样内某中断源 delta ≥ 阈值（饱和 / 风暴） |
| `BROKEN` | /proc/interrupts 缺失或无法解析（无中断子系统可见性） |
| `UNKNOWN` | 信息不足（空系统 / 容器里没有 /proc 可读性） |

**融合入口**：`installer.py --irq-diag`（与 `--peripherals` / `--cold-data`
同级的独立体检模式），`--irq-path` 指定要读的中断文件（合成测试可指向
别处）。中断体检是「诊断建议」，不因 DEGRADED 而返回非 0 —— 不阻断安装。

（9 项合成自测：设备中断解析 / SMP 内部中断解析 / HEALTHY / BROKEN /
delta 饱和判定 / DEGRADED / CLI --shell 契约 / 空快照不崩溃 / 路径缺失判 BROKEN，
全过。）

## 七、Shirudo（Linux 漏洞防护 eBPF 平台）—— 可行性结论

> 完整评估见 `docs/Shirudo可行性评估.md`。此处给结论。

Shirudo 是 Cisco + OpenAI 开源的 **eBPF 运行时安全平台**（pre-release），
保护能力来自**四条硬依赖齐备**：① shirudo 打补丁的内核（signed-loader ABI，
非 mainline）② TPM 2.0 硬件 ③ 签名密钥链（operator 签 upatch）④ initrd 挂
guard。缺一条就降级为不可用。

**结论：通用安装器不应承诺"装完即受 shirudo 保护"。** 对无补丁内核 /
无 TPM 的目标机，捆进去的 shirudo 工具装了也跑不起来（同 ABI/Wayland
预检那类"装了没用"陷阱）。能落地的工程动作是**就绪度检查器**
（形态 A，零依赖探测 TPM/eBPF 能力/工具是否入 rootfs/initrd 是否挂 guard，
输出五档判定），而非形态 B 的"捆绑进 rootfs"。本轮先落形态 A 的同源能力
`colddata.py`（用户点名要、零依赖、安装介质上真能用）；shirudo 就绪度检查器
列为下一步。

## 八、交付清单

```
✅ core/modaliascheck.py   驱动自动加载链路检查器（7 项自测通过）
✅ core/lsmcheck.py        LSM 安全配置静态检查器（9 项自测通过）
✅ core/colddata.py        rootfs 冷数据探测 / agedu 风格（7 项自测通过）
✅ core/irqdiag.py         中断系统诊断器 / 饱和判定（9 项自测通过）
✅ core/bootdiag.py        OOM_KILL / FORK_FAIL 软告警规则（合成日志 + 反误判锁定）
✅ core/install.py         写盘前 LSM 预检（lsm_preflight + 真写告警段）
✅ installer.py            --peripherals --driver-check / --cold-data / --irq-diag 融合入口
✅ docs/Shirudo可行性评估.md  漏洞防护平台的落地结论
✅ tests/ 四个新自测 + 既有 12 套全过
```

## 九、已知限制 / 下一步

- 合集第 3、4、6、7、9、10 篇（kselftest / workqueue / dma_fence /
  RAS / FPU / DMA-map-lock）正文被微信反爬挡死，本次只取到标题，
  未做内容融合——这些主题偏 GPU/内核内部机制，与图形安装器距离较远。
  若后续某篇有强相关落地点，可单独补抓再融。
  第 5 篇（中断）正文同样被挡死，但已用 `irqdiag.py` 基于公开
  `/proc/interrupts` 契约做了零依赖落地，不依赖该文内容。
- `modaliascheck` 目前只覆盖 USB MODALIAS 构造；PCI/ACPI/Platform 等
  其它总线的 alias 匹配已实现通用 fnmatch 段，构造器可按需扩展。
- 真机集成测试报告见 `docs/reports/`；`--driver-check` 在 live ISO
  上跑需目标系统有 `/lib/modules/$(uname -r)` 与 udev 规则。
