# Shirudo 能否进 YuchenOS —— 可行性评估

> 来源：<https://github.com/shirudo-dev/shirudo>（Cisco + OpenAI 开源 eBPF 安全平台，BSD-2，pre-release）
> 结论日期：2026-11-30

## 一、它到底是什么

**Shirudo 不是"一个能塞进安装器的库"，而是一个 eBPF 运行时安全平台。**
它的价值链条横跨三端：

```
operator 主机（签 upatch、推 OCI registry）
        │
        ▼
  target 内核（打了 shirudo 的 kernel patches + signed-loader ABI）
        │  boot-time 从 initrd attach guards
        ▼
  TPM 2.0（度量 upatch 状态、attest 证据）
```

它提供的是：**签名/sealed 的 BPF upatch 在指定内核 hook 上拦截漏洞路径**
+ **运行时观测**（进程执行 / 网络 / 提权）+ **TPM 度量证据**。

## 二、决定性事实：四条硬依赖

| 依赖 | 含义 | YuchenOS 安装介质现状 |
|---|---|---|
| **打补丁的内核** | 需要 shirudo 的 kernel patches + signed-loader ABI，**非 mainline** | 用的是 stock 发行版内核，未打补丁 |
| **TPM 2.0 硬件** | boot-time 度量、`shirudo attest` 离线验证 | VM / live ISO 场景**通常没有** TPM 2.0 |
| **签名密钥链** | operator 签 upatch，target 验 sealed `.bpf` keyring | 安装器扮演"装系统"角色，不是 operator 角色，无密钥 |
| **initrd 挂 guard** | `shirudo init` 在 initrd 阶段 attach | 需改写 initrd 构建链 |

**关键推论**：shirudo 的"保护能力"来自上表**四者齐备**。缺一个就降级
为不可用。而通用安装器的产物（rootfs + 引导）不承诺目标机满足这四条。

## 三、结论（直说）

1. **"装完即受 shirudo 保护" —— 做不到，不应承诺。**
   对无补丁内核 / 无 TPM 的目标机，捆进去的 shirudo 工具**装了也跑不起来**，
   只多占空间、多一个 pre-release 攻击面。这是与 ABI/Wayland 预检同类的
   "装完才炸 / 装了没用" 陷阱。

2. **能落到工程动作上的，是"如实告知能否启用"**，不是"帮你装出一个受保护系统"。
   这与本项目一贯纪律一致：`wayland` 只判"能不能进图形会话"，`libcabi` 只判
   "二进制地板够不够" —— 谁都不假装能替用户造出他其实造不出的东西。

## 四、三种落地形态权衡

| 形态 | 成本 | 产出 | 判定 |
|---|---|---|---|
| **A. 就绪度检查器** | 低（零依赖，读 sysfs/proc） | 回答"这台能否跑 shirudo + 缺哪条 + 怎么补" | ✅ **推荐，最有价值** |
| B. 捆绑进 rootfs | 高（改 initrd 构建、带 pre-release 二进制） | 目标机满足前置时才真能用；否则是死重 | ⚠️ 不作为默认动作 |
| C. 纯文档/参考卡 | 极低 | 讲清如何叠加、与 LSM 的分工 | ✅ 与 A 搭配 |

**A 具体探测什么**（全零依赖，`/sys` + `/proc` + 目标 rootfs）：
- TPM 版本：`/sys/class/tpm/tpm0/tpm_version` 或 `/sys/firmware/tpm0`
- 内核 eBPF 能力：`CONFIG_BPF` / BPF-LSM（`/sys/kernel/security/lsm` 含 `bpf`）
- shirudo 工具是否入 rootfs（`/usr/bin/shirudo` 或打包路径）
- initrd 是否挂 guard（`shirudo init` 相关钩子）
- 输出五档：`READY / PARTIAL / NO_TPM / NO_PATCHED_KERNEL / NOT_SHIPPED`

## 五、与 YuchenOS 现有能力正交分工

```
启动期：bootdiag（阶段诊断） + lsmcheck（LSM 静态）
运行时：shirudo（eBPF 漏洞缓解 + TPM 度量）  ← 加固手段
安装介质职责：只"如实告知能否启用 shirudo"，不假装造出受保护系统
```

## 六、给 YuchenOS 的落地建议

- **现在做形态 A**（就绪度检查器 `core/shirudo.py`），把"这台能否启用
  shirudo 防护"变成安装完成页 / CI 的一个可判定项。可验证、不夸大。
- **形态 B 暂缓**：等 shirudo 出 1.0 + 有现成 patched kernel 包，再评估
  "目标机已满足前置条件时的可选捆绑"。
- 本轮已先把同源的 **agedu 风格 rootfs 冷数据探测**（`core/colddata.py`）落地，
  因为那是用户点名要、且零依赖、安装介质上真能用的能力。
