# 交付说明：启动阶段诊断器 —— 把「回归红了」升级成「红在第 N 阶段」

> 完成时间：2026-11-30 17:40
> 仓库：<https://github.com/yljlpc/YuchenOS>（公开仓，`main` 分支）
> 远端 HEAD：`0bbd037`　本地与远端 0 落后 / 0 领先
> CI：<https://github.com/yljlpc/YuchenOS/actions/runs/46391698601> → **success（17 步全绿）**

---

## 一句话总结

ISO 回归原本只能告诉你「红」，现在能告诉你「红在第 N 阶段、属于哪类失败、该查什么」——
途中挖出**一个会把坏 ISO 判成 PASS 的回归判定漏洞**，实测定位到根因是
**产物打包缺陷**（rootfs.img 声明长度超出介质容量 88.3 MiB），而非环境问题。

---

## 一、核心发现：引导完成 ≠ 系统健康

这是本轮最重要、也最有价值的结论。

### 实测案例

`YuchenOS-7.4.0-rc4-desktop-amd64` 的真实串口日志（`docs/reports/qemu-boot.serial.log`，1426 行）里：

- systemd **确实**走到了 `Reached target multi-user.target`
- 但 rootfs 所在介质容量对不上：

```
[    4.446394] kworker/u8:0: attempt to access beyond end of device
[    4.446394] sr0: rw=8912896, sector=3559948, nr_sectors = 8 limit=3379200
[    4.454495] I/O error, dev loop0, sector 3518336 op 0x0:(READ)
[    4.462303] Buffer I/O error on dev loop0, logical block 439792
```

- 随后 EXT4 I/O error 从 4.45s 一直刷到 **940s**，十几个 systemd unit 启动失败

### 旧逻辑会误判为 PASS

`regress_iso.sh` 原判定①：

```bash
grep -qE "Reached target (graphical|multi-user)\.target" "$SERIAL_LOG" && PASS
```

实测对照：

| 判定方式 | 结论 |
|---|---|
| 旧（裸 grep） | `PASS-STAGE60` ← **假阳性** |
| 新（健康度复核） | `FAIL(degraded: MEDIA_OVERRUN,IO_ERROR,GEN_FAILURE)` |

### 为什么裸 grep 连"都匹配不到"

systemd 的彩色输出用 ANSI 转义序列**插断了字符串**：

```
[\x1b[0;32m  OK  \x1b[0m] Reached target \x1b[0;1;39mmulti-user.target\x1b[0m - Multi-User System.
```

`grep "Reached target multi-user.target"` 匹配不到（中间隔着 `\e[0;1;39m`）。
实际是靠判定③ `switch_root` 放行的 —— 一个 88 MiB 缺口的坏 ISO 照样过。

---

## 二、交付清单

| # | 交付物 | 类型 | 说明 |
|---|--------|------|------|
| 1 | `core/bootdiag.py` | 新增 | 零依赖启动阶段诊断器（阶段时间线 + 失败分类 + 健康度） |
| 2 | `tests/test_bootdiag.py` | 新增 | 11 项合成串口日志驱动自测 + 实测日志端到端回归 |
| 3 | `scripts/regress_iso.sh` | **修复** | PASS 判定从「裸 grep 找关键字」换成「诊断器给健康度」 |
| 4 | `.github/workflows/yuchenos-iso-regress.yml` | 增强 | 新增诊断自测 step + 引导诊断 step + Job Summary 健康度 |
| 5 | `docs/启动阶段诊断指南.md` | 新增 | 用法 / 健康度语义 / 阶段规则表 / 扩展方式 / 精度坑对照表 |
| 6 | `docs/workflows/yuchenos-iso-regress.yml` | 同步 | 副本与主文件 sha256 一致 |

---

## 三、诊断器能力

### 健康度五档

| 健康度 | 含义 | 回归处置 |
|--------|------|----------|
| `HEALTHY` | 健康 | PASS |
| `DEGRADED` | **引导完成但系统不健康** | **FAIL**（专治"看起来绿了其实烂着"） |
| `BROKEN` | 引导中断 | FAIL |
| `UNHEALTHY` | 未就绪，有非致命失败 | FAIL |
| `UNKNOWN` | 判不出来 | 放行但告警 |

### 失败分类按性质区分

| 性质 | 含义 | 排查方向 |
|------|------|----------|
| `hard` | 硬失败（产物/环境） | 重新打包 / 换介质 / 改内核参数 |
| `starvation` | **抢不到 CPU** | 必须在实验机内采 ftrace `sched_wakeup→sched_switch` 配对 |
| `waiting` | **等条件** | 查设备在不在、驱动装没装、设备名对不对 |
| `unknown` | 判不出来 | 需要更深的追踪手段 |

区分「等条件」与「抢不到 CPU」有实际意义：前者的修复动作是"检查设备"，
后者的修复动作是"配对分析调度"，方向完全相反，混淆会浪费大量时间。

### 阶段规则表可插拔

- `STAGE_RULES["x86"]`：`BIOS → BOOTLOADER → KERNEL → KERNEL-INIT → PID1 → SWITCH-ROOT → SYSTEMD → TARGET-SYSINIT → TARGET-USER → USERSPACE`（当前实测基线）
- `STAGE_RULES["l4t"]`：`BOOTROM → MB1 → MB2 → TEE → UEFI → L4T-LAUNCHER → KERNEL → SYSTEMD → TARGET`（Jetson/aarch64 变体）

新增平台变体只需追加规则表，不改诊断逻辑。

---

## 四、精度上踩过的坑（都有回归断言）

| # | 坑 | 现象 | 修法 |
|---|---|---|---|
| 1 | **ANSI 插断** | 裸 grep 匹配不到 `multi-user.target` | 先归一化再匹配（附带反证：裸 grep 必须匹配不到） |
| 2 | **sector/limit 跨行** | 容量越界量化永远为空 | 内核拆两行打印，向后找 3 行 |
| 3 | **时间戳优先** | 同阶段打两次，无时间戳的在前 → 时间线全是「——」 | 同阶段候选优先取带内核时间戳的 |
| 4 | **switch_root 假阳性** | 报"60-switch-root 卡住"，其实它成功了 | 成功后 init 就 exec 了，不会再打 ok |
| 5 | **「Expecting device」误判** | 串口等自己的 ttyS0 被当成失败 | 只认「超时/失败」，不认「正在等」 |
| 6 | **TARGET 合并** | `paths.target` 被当成"达到系统目标" | 拆成 sysinit / user 两级 |
| 7 | **UNKNOWN ≠ UNHEALTHY** | "判不出来"被降级成"明确不健康" | `nature == "unknown"` 不触发 UNHEALTHY |

坑 6 尤其隐蔽：systemd 极早期就会打到 `paths.target`，若不拆分，
"连 basic.target 都没到"这个关键事实会被完全掩盖。

---

## 五、实测结论与处置建议

诊断器给出的根因：

```
✗ MEDIA_OVERRUN  [硬失败]  载荷超出介质容量（产物打包缺陷）
    量化: 目标扇区 3559948 > 介质上限 3379200，超出 180748 扇区 ≈ 88.3 MiB
```

**处置方向**：这是**产物打包缺陷**，不是环境问题，也不是安装器 bug。
重新用 xorriso 以正确的 `-size` 参数重制 ISO，让 rootfs.img 的声明长度
不超过介质容量；或用 `scripts/regress_iso.sh` 的静态校验确认
「载荷声明大小 == 实际可读大小」。

---

## 六、验证结果

**本地**

- `tests/test_bootdiag.py` → 11 项全绿
- `tests/test_headless.py` / `tests/test_peripheral.py` → 全绿（无回归）
- 端到端：`bash scripts/regress_iso.sh <自检ISO>` 真跑 QEMU TCG 引导，
  诊断段正确插入并输出阶段时间线 + 卡点 + ftrace 指引
- 静态路径（CI 实际走的 `--no-qemu`）→ PASS，无回归

**远端**

- run `46391698601` → **success**，17 步全绿
  - Step 10「Self-test: boot stage diagnoser」✓
  - Step 14「Diagnose boot stages」✓
  - Step 5/6/17 正确跳过（push 事件不跑 QEMU 链路；回归 PASS 不触发失败判定）
- 远端 workflow sha256 与本地完全一致
- 本地 0 落后 / 0 领先，工作区干净

---

## 七、遗留与下一步

- **真实 ISO 跑一次「真实模式」回归**（填 `iso_url` + `iso_sha256` 手动触发），
  验证诊断器在 KVM 环境下的表现
- **修 `7.4.0-rc4` 的打包缺陷**：让 rootfs.img 声明长度不超过 ISO 介质容量
- `docs/Actions启用指南.md` 仍过时（workflow 早已启用），可归档重写
- `ci` 分支的 CI 工程与 `main` 的 workflow 职责重叠，可考虑收敛
- 未来加 aarch64/L4T 变体时，在 `STAGE_RULES["l4t"]` 基础上补实测标记即可
