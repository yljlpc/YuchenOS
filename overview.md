# 交付说明：外设兼容性体检 + 护栏漏洞修复 + CI 闭环

> 完成时间：2026-11-30 16:42
> 仓库：<https://github.com/yljlpc/YuchenOS>（公开仓，`main` 分支）
> 远端 HEAD：`d5a0fa4`　本地与远端 0 落后 / 0 领先
> CI：<https://github.com/yljlpc/YuchenOS/actions/runs/46383773780> → **success（14 步全绿）**

---

## 一句话总结

给 YuchenOS 安装器加了「装之前就告诉你外设在 Linux 下能不能用、装完该做什么」的能力，
途中挖出**一个能写错盘的真实安全漏洞**和一个**只在无 USB 设备机器上出现的缓存缺陷**，
并把 GitHub Actions 从「配好了没验证过」推进到「push 即自动回归、全绿」。

---

## 一、交付清单

| # | 交付物 | 类型 | 说明 |
|---|--------|------|------|
| 1 | `core/peripheral_db.py` | 新增 | 内置外设协议设备库 93 条精选记录 |
| 2 | `core/peripheral.py` | 新增 | 零依赖 USB 探测 + 四级风险分级 + 可执行建议 |
| 3 | `core/wizard.py` | 增强 | 新增 PERIPHERAL 阶段；修 `scan_peripherals()` 缓存缺陷 |
| 4 | `core/partitioning.py` | **修复** | `_guard()` 补上漏掉的 `is_in_use` 判断（安全漏洞） |
| 5 | `gui/main.py` | 增强 | 「设备体检」页 + 安装完成页的待处理设备清单 |
| 6 | `installer.py` | 增强 | `--peripherals` CLI（文本/JSON，有 high 风险返回非 0） |
| 7 | `tests/test_peripheral.py` | 新增 | 合成 sysfs 树驱动，不依赖真实硬件 |
| 8 | `tests/test_headless.py` | 增强 | 护栏测试改为环境无关（合成盘覆盖三类拦截） |
| 9 | `docs/外设协议逆向指南.md` | 新增 | 完整 SOP：查表 → 抓包 → 推断 → 生成驱动 |
| 10 | `.github/workflows/…yml` | 增强 | 自测接入 CI；拆 step；环境诊断 step |

---

## 二、核心：外设兼容性体检

### 为什么要做

水冷副屏 / RGB 控制器 / 客制化键盘鼠标，厂商往往只给 Windows 客户端。
用户在 live 环境装完系统才发现设备不亮、DPI 改不了——**但那时已经晚了**。
而且用户真正需要的是「怎么办」，不是「这个设备不支持」。

### 三个设计约束

1. **零依赖**：只读 `/sys/bus/usb/devices`，不调 `lsusb`、不 import `pyusb`。
   安装介质常年缺包，不能因为体检功能把安装器搞挂。
2. **不误判**：VID:PID 命中 ≠ 协议相同。通用芯片 ID（Winbond / WCH / Linux gadget）
   必须标注「需核对序列号」，不能直接说"支持"。
3. **证据可回溯**：库里没有的设备不静默跳过，而是按接口类给风险分级，
   并写明判断依据（接口类是什么、为什么据此判风险）。

### 风险分级

| 级别 | 判定依据 | 含义 | 建议动作 |
|------|----------|------|----------|
| `ok` | 库中命中且未标 broken | 装上现成驱动即可 | `apt install liquidctl` 等可直接执行 |
| `low` | 全部接口类属内核原生类（HID/存储/Hub/CDC） | 大概率无需处理 | 一般无需处理 |
| `medium` | 未收录且含厂商自定义接口类 | 需查证或逆向 | `usb-rea lookup <VID:PID>` |
| `high` | 未收录且全部接口类为 `0xff` | 多半是纯 Win-only | 查库 → 抓包逆向 |

### 集成位置

- **阶段 7「设备体检」**（高级选项之后、确认安装之前）：Treeview 列表 + 选中看详情
- **安装完成页**：列出需处理设备与具体命令
- **CLI**：`python3 installer.py --peripherals`

### 实测

本机 3 个 USB 设备（罗技鼠标 / ULT-Best U 盘 / 厂商 HID），全部判为
「内核已支持」；`1d6b` gadget 被正确过滤。

---

## 三、两个真实 bug（都是 CI 逼出来的）

### Bug ①：`_guard()` 漏掉 `is_in_use` —— 能写错盘

`hardware.detect()` 把「非系统盘、非介质盘、但挂着活动挂载点」的盘标记
`is_in_use=True`，`Disk.usable()` 也正确排除；但 **`partitioning._guard()`
只消费了 `is_system_disk` / `is_media_disk` 两个标记**。

结果：一块「有活动挂载点的非系统盘」能通过分区护栏，被纳入写盘计划。
hardware 层打了标记，执行层却没读——护栏形同虚设。
（`real_install.py` 的护栏是完整的，只有 partitioning 这一处漏了。）

**修复**：`_guard()` 补第三个判断，三类拦截原因缺一不可。

### Bug ②：空结果被当成「未扫描」

```python
if force or not self.peripherals:   # 空列表 falsy → 每次都重扫
```

空列表恰恰是**合法结果**——无 USB 设备的环境（虚拟机 CI runner）扫描结果就是空。
于是每次调用都重扫并返回**新对象**，缓存断言在无设备机器上必然失败。
本机有 3 个 USB 设备，所以本地测不出来，一到 CI 就挂。

**修复**：改用独立标志位 `_peripherals_scanned`，不再拿「结果是否为空」
当「是否已扫描」的代理信号。

---

## 四、CI：连续三次红之后转绿

### 真正的红因（前两次都猜错了方向）

`actions/checkout` 用了 `path: repo`，代码被 checkout 到 workspace 的
**`repo/` 子目录**，而自测步骤在 **workspace 根目录**执行：

```yaml
run: python3 tests/test_headless.py    # → No such file or directory
```

已用 CI 目录布局本地复现并验证：

```
workspace 根执行   → can't open file '.../tests/test_headless.py'
cd repo 后执行     → 两个测试全过
```

### 排查方法论上的教训

Actions 的 job log 需要 **admin 权限**才能读（`/actions/jobs/{id}/logs` 403、
check-run 的 output 为空、artifact 下载也要认证）。所以前两次我只能靠猜。

**唯一高效的自诊断：本地按 CI 的目录布局复现。**
CI 报错「找不到文件」时，先怀疑路径，而不是环境差异。

### 顺带的 CI 改进

- 自测拆成**两个独立 step**，各自 `continue-on-error: true`，最后加统一 verdict step
  —— 之前第一个失败就中断，后面的测试根本没执行，一次 push 只能看到一个失败点
- verdict 用 `steps.x.outcome` 而非 `conclusion`（continue-on-error 下 conclusion 是 success）
- 新增 `always()` 的 runner 环境诊断 step：lsblk 摘要、关键挂载点、USB 设备数

---

## 五、附带核实的三篇技术资料

| 资料 | 核实结论 |
|------|----------|
| **usb-rea** | 真实，MIT，v0.7.14。实测跑通 demo：协议结构/握手 token/CRC16/lookup 全推断正确，24/24 自校验匹配；MCP 10 工具可用。**文章需校正**：校验和实为 11 种；漏了 `dissector`/`hid` 子命令；**漏了最要命的边界——必须在官方 Win 软件还能跑时抓包**。 |
| **ftrace/trace-cmd** | 仓库真实（30 章实验工程，固定 Linux 6.12.114）。本机容器内无法实测：tracefs 是 `nobody:nogroup` + `no new privileges` 封死 sudo——**恰好印证文章那句"容器里的跟踪接口属于主机，实验虚拟机事件应在 QEMU 内部采集"**。 |
| **Jetson 启动链路** | 整体准确（BR-BCT / MB1@BPMP / AOTZRAM / MB2@CCPLEX / MB2 Applet / R36.x 用 UEFI）。**漏了两级**：PSCROM（安全验签解密）与 BL31/OP-TEE（可信执行环境）——当排查清单用会漏掉两个真实故障点。**另需区分**：该链路对应 YuchenOS 的 aarch64/L4T 变体；本项目当前被测 ISO 是 `YuchenOS-7.4.0-rc4-desktop-amd64_VTGRUB2`（amd64+GRUB2），不能硬套。 |

---

## 六、验证结果

### 本地

```
$ python3 tests/test_headless.py
[2] ✓ 护栏拦截 sdg（系统盘（合成））/ sdh（安装介质）/ sdi（使用中的盘）
[2a] ✓ 分区护栏拦截真实系统盘 nvme0n1
[3a] ✓ dry-run 预览未被护栏提前阻断
[3b] ✓ 真写模式仍被护栏硬拦截
=== 全部无头测试通过 ✓ ===

$ python3 tests/test_peripheral.py
[1] ✓ 设备库 93 条，generic=8 broken=4 unsafe=2
[3] ✓ 判级规则全部正确：['high', 'medium', 'ok', 'ok', 'low']
[5a] ✓ 空结果同样被缓存（无 USB 设备环境不回归）
=== 外设体检全部自测通过 ✓ ===
```

GUI 冒烟（DISPLAY=:0）：体检页渲染 3 行、选中回调正常、DONE 页正常。

### 远端

```
run 46383773780  event=push  branch=main  → success
  ✓ 7.  Diagnose runner environment
  ✓ 8.  Self-test: installer headless
  ✓ 9.  Self-test: peripheral compatibility
  ✓ 10. Self-test: verdict
  ✓ 11. Prepare ISO (download or selftest build)
  ✓ 12. Run regression test
  ✓ 13. Upload regression logs
  ✓ 14. Generate job summary
```

---

## 七、后续可做

- [ ] 设备库持续扩充：从 usb-rea / OpenRGB / liquidctl 同步新条目（当前 93 条精选）
- [ ] 真实 YuchenOS ISO 产物出来后跑一次「真实模式」回归（含 QEMU 实测引导）
- [ ] **启动阶段诊断器**：按「最后成功阶段」定位引导失败（当前 `regress_iso.sh`
      只做字符串匹配，只能告诉你「失败」不能告诉你「卡在哪」）。
      Jetson 那篇给了阶段划分，ftrace 那篇给了进程内定位——是现成的设计输入。
- [ ] 安装器 GUI 未做真机 GUI 冒烟（目前只有 headless + 本机 X11 冒烟）
- [ ] `docs/Actions启用指南.md` 已过时（workflow 早已启用），可归档

---

## 八、复现命令

```bash
cd /home/YCSM/WorkBuddy/2026-11-28-21-57-53/yuchenos-installer

# 外设体检（CLI）
python3 installer.py --peripherals
python3 installer.py --peripherals --json

# 全量自测
python3 tests/test_headless.py
python3 tests/test_peripheral.py

# 生成自检 ISO + 静态回归
bash scripts/make-selftest-iso.sh build/selftest
bash scripts/regress_iso.sh build/selftest/yuchenos-selftest.iso --no-qemu

# 推送（自动触发 CI；本机 ssh_config 权限异常，必须绕开）
export GIT_SSH_COMMAND="ssh -F /dev/null -o StrictHostKeyChecking=accept-new \
  -o IdentitiesOnly=yes -i ~/.ssh/id_ed25519 -o ConnectTimeout=20"
git push origin main

# 查最近一次 CI 结论
curl -s https://api.github.com/repos/yljlpc/YuchenOS/actions/runs \
  | python3 -c "import sys,json;r=json.load(sys.stdin)['workflow_runs'][0];print(r['status'],r['conclusion'],r['html_url'])"
```
