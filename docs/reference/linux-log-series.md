# 「Linux日志」专辑知识归类（灵枢运维）

> 来源：微信专辑「Linux日志」（灵枢运维，5 篇）+ 腾讯云开发者社区 + jb51.net + 百度百家号
> 提取日期：2026-12-03
> 归类原则：只保存与 YuchenOS 安装器/诊断模块直接相关的知识点

---

## 总目录（按主题聚类，9 节）

### A. 日志体系与排障（1、2、3）

| 节 | 主题 |
|----|------|
| 一 | 内核日志持久化：dmesg 内存环形缓冲区、rsyslog 落盘 |
| 二 | Linux 排障 8 文件速查：messages/syslog/dmesg/审计等 |
| 三 | 日志过滤方法论：rsyslog 规则 + 反向过滤脚本 |

### B. 系统故障诊断（4、5、6）

| 节 | 主题 |
|----|------|
| 四 | 锁死三型分型：CPU 占用型/内存抖动型/IO 等待型（已融入 bootdiag） |
| 五 | 幽灵文件：已删但仍打开的句柄，lsof 与 /proc 排查（已融入 auto_update） |
| 六 | 开源系统修复经验：VM 宿主机超卖（st > 40% 非 guest 问题） |

### C. 内存管理体系（7、8、9）

| 节 | 主题 |
|----|------|
| 七 | Linux 内存管理详解：虚拟地址、ZONE、Buddy、Slab（腾讯云万字长文） |
| 八 | Swap 机制：swappiness、THP、zram、与 soft lockup 关联 |
| 九 | Swap 与 PageCache 生产级优化：dirty_ratio 四参数、完整调优清单 |

### 配对阅读指引

| 配对 | 关系 |
|------|------|
| 1 ↔ 3 | 日志写入端（rsyslog 持久化）↔ 日志消费端（过滤方法论）——日志链路两端 |
| 4 ↔ 5 | 锁死分型 ↔ 幽灵文件——两类「看起来正常其实异常」的隐蔽故障 |
| 7 ↔ 8 ↔ 9 | 内存三部曲：管理机制 ↔ Swap ↔ 生产级调优（全景递进） |
| 4 ↔ 7 | 锁死成因④「内存回收抖动」的理论根基在第七节内存管理 |

---

## 一、内核日志持久化（第 1 篇）

**核心知识点：dmesg 读的是内存环形缓冲区，重启即清空。**

### 原理

| 概念 | 说明 |
|------|------|
| ring buffer | 内核日志驻留在内存的固定大小区域，新消息覆盖旧消息 |
| `dmesg -T` | 把原始时间戳（开机秒数）转成可读日期时间 |
| `kern.*` | rsyslog 设施选择器：内核来源的所有级别消息 |
| `/var/log/kern.log` | rsyslog 落盘目标 |

### 一行配置

```bash
# /etc/rsyslog.conf 或 /etc/rsyslog.d/ 下
kern.*   /var/log/kern.log
```

### 按级别拆分（进阶）

| 配置行 | 记录内容 | 适用场景 |
|--------|---------|---------|
| `kern.err /var/log/kern-error.log` | 错误级别及以上 | 只想看错误 |
| `kern.warn /var/log/kern-warn.log` | 警告级别及以上 | 预警 + 错误 |
| `kern.*;kern.=info /var/log/kern-noinfo.log` | 所有，排除 info | 去掉常规提示 |

> 小提示：rsyslog 选择器里 `kern.err` 表示 err 及更高级别（更紧急），`=` 表示精确匹配某一级别，分号连接多个选择器时后者覆盖前者。

### 幂等批量部署脚本

```bash
#!/bin/bash
config_line="kern.* /var/log/kern.log"
if grep -Fxq "$config_line" /etc/rsyslog.conf; then
    echo "配置已存在，无需修改。"
else
    echo "$config_line" >> /etc/rsyslog.conf
    echo "已添加配置行到 /etc/rsyslog.conf。"
    systemctl restart rsyslog
    systemctl status rsyslog
fi
```

要点：`grep -Fxq` 精确匹配整行（-F 固定字符串、-x 整行匹配、-q 静默），重复执行不会产生重复配置；只有真正新增了配置行才重启服务。

### 验证方法

```bash
# 模拟一条内核事件（清除页缓存）
echo 1 > /proc/sys/vm/drop_caches
# 看内核日志有没有落盘
tail -f /var/log/kern.log
```

### 对项目的价值

- bootdiag 读的是串口日志（已落盘），不受此问题影响
- 但安装介质上的 dmesg 排查需注意：重启后缓冲区清空
- 批量部署脚本的幂等写法值得借鉴

---

## 二、Linux 排障 8 文件速查（第 2 篇）

**核心知识点：日志分两套体系，journald 管「收」，rsyslog 管「存」。**

### 两套体系

| 引擎 | 角色 | 存储 | 查看方式 |
|------|------|------|---------|
| systemd-journald | 统一收集内核与全部应用日志 | /run/log/journal（二进制、易失） | journalctl |
| rsyslog | 按类型与优先级排序，写入持久文本文件 | /var/log/（文本文件） | tail / grep |

关系：journald 收集并转发 → rsyslog 分类落盘，一个管「收」、一个管「存」。

### /var/log 目录地图

| 文件 | 记录什么 | 常用命令 |
|------|---------|---------|
| `/var/log/messages` | 系统与服务错误、信息（首选） | `tail -f` |
| `/var/log/secure` | 登录认证、安全事件 | `tail -f` |
| `/var/log/boot.log` | 开机引导过程 | `cat` |
| `/var/log/cron` | 计划任务执行 | `tail -f` |
| `/var/log/dmesg` | 内核缓冲（开机硬件） | `dmesg \| tail` |
| `/var/log/lastlog` | 最近一次成功登录 | `lastlog` |
| `/var/log/btmp` | 登录失败记录 | `lastb` |
| `/var/log/wtmp` | 登录/注销、启停永久记录 | `last` |

> 三个文件最易混：lastlog 成功、btmp 失败、wtmp 全程。

### journalctl 高频命令

```bash
journalctl                        # 全部日志
journalctl -n 10                  # 最近 10 条
journalctl -f                     # 实时跟踪（类似 tail -f）
journalctl -u nginx.service       # 某服务日志
journalctl _PID=1234              # 按进程 PID 过滤
journalctl _UID=0                 # 按用户 UID 过滤（0=root）
journalctl /usr/bin/bash          # 按可执行程序过滤
journalctl --since today          # 今天以来的日志
journalctl -k                     # 只看内核日志
journalctl -p err                 # 只看错误级别
```

### 优先级记忆

```
emerg → alert → crit → err → warning → notice → info → debug
越往上越严重、越少见；越往下越频繁、越啰嗦
```

### 排查口诀

```
先 --since 圈时间窗 → 再 -u 锁服务 → 最后 grep error/fail
```

### 对项目的价值

- bootdiag 的阶段规则表与这套文件地图互补：串口日志映射到 boot.log 的角色
- 排查口诀「先时间窗 → 再服务 → 后安全」可融入 bootdiag 的 advice 文案

---

## 三、日志过滤方法论（第 3 篇）

**核心知识点：先定「要看的」（白名单），再排「不要看的」（黑名单）。**

### 两种思路

| 思路 | 方向 | 适用场景 |
|------|------|---------|
| 白名单 | 命中即保留 | 已知问题关键字，精准定位 |
| 黑名单 | 命中即排除 | 去掉高频干扰，浮现线索 |

两者不是二选一，而是可以组合使用的两把刀：白名单负责「圈定目标」，黑名单负责「清除噪音」。

### 主机层面过滤（rsyslog）

```bash
# /etc/rsyslog.conf
if $msg contains 'session' or $msg contains 'TTY=unknown' or $msg contains 'zabbix' or $msg contains 'IPVS' or $msg contains 'veth' or $msg contains 'titanagent' or $msg contains 'k8s' or $msg contains 'br-' or $msg contains 'IPv6' or $msg contains 'qemu-ga' or $msg contains 'yrfs-' then ~
```

含义：消息包含任一关键字时，直接丢弃（`~` 是 discard 动作）。

### 四个坑

1. **`~` 是全局丢弃**，不是「只不发平台」——被匹配的日志本机日志文件也不会记录
2. **`contains` 大小写敏感**，关键字不能太短太通用（`session` 会命中 sshd 登录会话）
3. **改了不重载等于没改**——`systemctl reload rsyslog`（改动较大时 restart）
4. **顺序：先白名单确认问题关键字，再补黑名单**——反过来大概率会把故障现场一起清掉

### 本地过滤脚本

```bash
#!/bin/bash
# 日志过滤脚本：自动选择 messages/syslog，过滤噪音，输出最后 N 行
export LC_ALL=C

MAX_FILES=10
LOG_PRIMARY="messages*"
LOG_FALLBACK="syslog*"
MAX_SIZE="100M"
MAX_AGE_DAYS=14
TAIL_LINES=200

filter_pattern="Session|session|sshd|titan|root|time|dbus|python|auditd|open|qemu-ga|Starting|Started|Cleanup|salt-minion|gse|GSE|crond|chronyd|rsyslogd|abrt-server|kubelet|containerd|yrfs|ignored|spins up|kubernetes|sftp-server|INFO|info|java|no destination available|successfully|execute\.log|online|Invalid argument|messages from|sae-harbor|callbacks suppressed|IPv6|image-cri-shim|container|spool|euid|paas|Cleaning error|ounting|clean|atop|Atop|dnf|monitor|Subscription|agent|snap|received.*signal: Hangup|systemd: Reloading\.|Unknown lvalue '.*' in section 'Service'|ceph-crash|unable to find a keyring|no keyring found|disabling cephx|error connecting to the cluster|AuthRegistry.*no keyring"

# 查找日志文件
tmp=$(find /var/log -maxdepth 1 -type f -name "$LOG_PRIMARY" -size -"$MAX_SIZE" -mtime -"$MAX_AGE_DAYS" -printf '%T@ %p\n' 2>/dev/null | sort -n | cut -d' ' -f2-)
[ -z "$tmp" ] && tmp=$(find /var/log -maxdepth 1 -type f -name "$LOG_FALLBACK" -size -"$MAX_SIZE" -mtime -"$MAX_AGE_DAYS" -printf '%T@ %p\n' 2>/dev/null | sort -n | cut -d' ' -f2-)

[ -z "$tmp" ] && echo "没有符合条件的日志文件" && exit 1

# 反向过滤并输出最后 N 行
zgrep -v -E -h -- "$filter_pattern" $tmp 2>/dev/null | tail -n "$TAIL_LINES"
```

### 对项目的价值

- bootdiag 的失败规则表本质是白名单思路（命中即分类）
- 可参考其「主机层减量 + 平台层检索」两层设计思想

---

## 四、锁死三型分型（第 4 篇）★ 已融入 bootdiag

**核心知识点：soft lockup / hard lockup / hung task 三类必须分型。**

### 三型对比

| 类型 | 检测对象 | 典型日志 | 本质 | 表现 |
|------|---------|---------|------|------|
| soft lockup | CPU 核 | `BUG: soft lockup - CPU#N stuck for Xs! [线程:pid]` | 核被占住，中断仍开启 | 卡顿、超时，通常还能 SSH |
| hard lockup | CPU 核 | `hard LOCKUP` | 中断关闭，NMI 唤不醒 | 机器可能完全无响应 |
| hung task | 进程 | `INFO: task xxx blocked for more than 120s` | 进程睡死等锁/等 IO | 不是 CPU 问题 |

### soft lockup 六类常见成因

| # | 成因 | 判定线索 | 排查手段 |
|---|------|---------|---------|
| ① | 内核态死循环 / 驱动 bug | Call Trace 指向驱动函数 | 看 Call Trace → 升级驱动/内核 |
| ② | 临界区过大持自旋锁做重活 | 持锁期间做内存拷贝/等 IO | 代码审查：自旋锁临界区是否含耗时操作 |
| ③ | 软中断 / 收包风暴 | NET_RX 软中断集中在单核暴涨 | `cat /proc/softirqs` 看 NET_RX 计数 |
| ④ | 内存回收抖动 | kswapd/kcompactd 高压占核 | 内存吃紧时回收/规整页反复执行 |
| ⑤ | 网卡 / 光模块硬件异常 | 链路反复 up/down + 海量 RX dropped | `dmesg` 找 Link down/up；`ethtool -S` 看丢包 |
| ⑥ | 虚拟化 steal time 高 | vCPU 被宿主机长时间调度走 | **先看 `mpstat` 的 %steal** |

### 排查顺序

```
Call Trace → CPU/steal 分布 → /proc/softirqs → ethtool 丢包计数 → 同集群正常机对照
```

**关键原则：** 量级差异比绝对值更有效（同集群正常机的 drop 计数作对照）。

**禁忌：** 调大 `kernel.watchdog_thresh` 或设 `softlockup_panic=1` 只是调节报警行为，不是修复手段。

### 已落地

bootdiag.py 的 STARVATION 规则拆为三条：
- `SOFT_LOCKUP`（nature=starvation）：六类成因 + 排查顺序 + Call Trace 提取 + 线程名自动推断
- `HARD_LOCKUP`（nature=hard）：kdump 抓取现场
- `HUNG_TASK`（nature=waiting）：IO await vs 等锁排查

`_quantify_lockup()` 自动解析 CPU 编号/卡住时长/线程名/PID，提取 Call Trace 栈帧，按线程名推断六类成因（kswapd→④, migration→①/⑥, msgr→⑤, kworker→①）。

---

## 五、已删但仍打开的幽灵文件（第 5 篇）★ 已融入 auto_update

**核心知识点：rm 删的是目录项（文件名），不是数据块。进程持有 fd 时空间不释放。**

### 根因

`unlink` 只减链接计数，只要还有进程 open 着，inode 和数据块就保留。
`du` 看不见它（目录项没了），`df` 仍算已用。

### 定位

```bash
# 方法 1：lsof（推荐）
lsof +L1                    # 链接数 < 1 但仍打开的文件
lsof | grep deleted         # 通用排查

# 方法 2：直接翻 /proc（无需 lsof）
ls -l /proc/*/fd/ | grep deleted
```

输出里关注：PID（持有进程号）、FD（文件描述符编号）、SIZE/OFF（占用大小）、NAME（末尾带 `(deleted)`）。

### 热释放（不重启进程）

```bash
# 截断已删句柄，空间立即释放，进程无感
: > /proc/<PID>/fd/<N>
# 等价写法
truncate -s 0 /proc/<PID>/fd/<N>
echo > /proc/<PID>/fd/<N>
```

进程手里的 fd 仍指向同一个 inode，后续写入照常进行，不会因文件「没了」而报错。

### 日常正确姿势

```bash
# 清空内容而不是删文件
truncate -s 0 app.log
: > app.log
# 不要 rm 正在写的日志
```

### logrotate 注意

| 模式 | 做法 | 适用场景 |
|------|------|---------|
| create | 先改名旧日志，再让程序重开新文件 | 程序支持重开 |
| copytruncate | 先复制再截断原文件 | 不能重启、不重读配置的程序 |

> copytruncate 有一个很短的丢日志窗口（复制与截断之间）。

### 已落地

auto_update.py 新增：
- `find_deleted_open_files()`：扫 /proc/*/fd 找 `(deleted)` 后缀
- `release_deleted_open_file()`：热截断已删句柄
- run_cleanup 报告输出可复制的截断命令

---

## 六、开源系统修复经验补充（联网搜索）

> 来源：devopsaitoolkit.com / php.cn / fudengji.cn / CSDN / 腾讯云
> 融入日期：2026-12-03

### Call Trace 栈帧模式（比线程名更直接的根因信号）

| 栈帧函数 | 推断成因 | 说明 |
|---------|---------|------|
| `native_queued_spin_lock_slowpath` | ② spinlock contention | 多核抢一把自旋锁，常见于网络/conntrack 子系统 |
| `_raw_spin_lock` | ② 同上 | 自旋锁底层函数 |
| `stop_machine` | ④ cgroup 内存超限 | migration/X 线程被钉住，stop_machine 死锁 |
| `__schedule` / `schedule` | ① 调度器异常 | 调度器自身问题 |

### Tainted 标志

`Tainted: G O` 表示加载了 out-of-tree/proprietary 模块——这些模块是 soft lockup 的高频来源。

### 三大误区（来自实战排查经验）

| 误区 | 为什么错 | 正确做法 |
|------|---------|---------|
| 调参消音（调 watchdog_thresh / hung_task_timeout） | 两套参数管两套机制，互不影响；调参只是让日志消失不是修复 | 找根因 |
| kill D 状态进程 | TASK_UNINTERRUPTIBLE 语义就是不可中断，信号送不进去 | 等条件消失或重启 |
| hung_task_panic=1 一开了之 | 一次 NFS 半分钟抖动可能把自愈机器变成重启事故 | 仅在"偶发+日志不足+kdump兜底"场景用 |

### 排查路径（系统化）

```
ping/SysRq 判断系统是否还活着
  → 还活着：排除 hard lockup，按 soft lockup / hung task 分流
  → soft lockup 集中单核：按 CPU 锁死处理
  → hung task 成片带栈：按 IO 或锁等待处理
  → 抓现场：softlockup_panic + kdump → crash 分析 vmcore
  → 沿等待链找根因：IO 挂起查存储链路，锁依赖查持锁者，虚拟化先看宿主机超卖
```

### VM 环境优先检查项

```bash
vmstat 1 5          # 看 st（steal）列
mpstat -P ALL 1 5   # 逐核 %steal
# st 超过 40% → 宿主机超卖，不是 guest 内核问题
```

### 硬件/固件层排查

- BIOS 关闭 Intel C-State（尤其 C6/C7）和 Spread Spectrum——超频/供电不稳服务器极易诱发 CPU 计时器漂移
- NVMe 固件 bug 是软锁死高频原因——`lspci -vv` 确认 SATA/NVMe 控制器中断计数
- 内核升级到 LTS 版本（6.6.x / 6.11.x）避开已知 softlockup 补丁缺陷

---

## 七、Linux 内存管理详解（腾讯云万字长文）

> 来源：腾讯云开发者社区「万字长文，别再说你不懂Linux内存管理了」(https://cloud.tencent.com/developer/article/1775509)
> 融入日期：2026-12-03
> 关联：soft lockup 成因④「内存回收抖动」——理解 kswapd/kcompactd 高压行为前必须理解 buddy system 与 slab allocator

### 7.1 虚拟地址空间

每个进程拥有独立的 4GB（32位）虚拟地址空间（64位实际更大），分两部分：

| 区域 | 地址范围 | 归属 | 说明 |
|------|---------|------|------|
| 用户空间 | 0 ~ 3GB | 进程私有 | 代码段、数据段、BSS、堆、栈、mmap |
| 内核空间 | 3GB ~ 4GB | 所有进程共享 | 页表、slab、buddy、驱动缓冲 |

> 进程切换时页表基址寄存器（CR3）切换，用户态访问内核空间地址会触发 #PF（缺页异常）。

### 7.2 物理内存分区（ZONE）

内核将物理内存按可达性分为三个 zone：

| Zone | 范围 | 用途 | 限制原因 |
|------|------|------|---------|
| ZONE_DMA | 0 ~ 16MB | 老旧设备 DMA | ISA DMA 只能访问 16MB 以下 |
| ZONE_NORMAL | 16MB ~ 896MB | 普通分配 | 直接映射区（direct mapping） |
| ZONE_HIGHMEM | 896MB ~ 顶 | 大内存映射 | 需 kmap 临时映射才能访问 |

64位系统基本不需要 ZONE_HIGHMEM（直接映射区可覆盖全部物理内存），但 32位系统 HIGHMEM 是瓶颈。

### 7.3 进程内存区域

```
高地址 ┌──────────────┐
       │   栈 (stack)  │ ← 向低地址增长
       ├──────────────┤
       │   mmap 区     │ ← 共享库、大文件映射
       ├──────────────┤
       │   堆 (heap)   │ ← 向高地址增长（brk/sbrk）
       ├──────────────┤
       │   BSS 段      │ ← 未初始化全局变量
       ├──────────────┤
       │   数据段       │ ← 已初始化全局变量
       ├──────────────┤
       │   代码段       │ ← 可执行代码（只读+可执行）
低地址 └──────────────┘
```

| 段 | 内容 | 权限 | 来源 |
|----|------|------|------|
| 代码段 (.text) | 可执行指令 | R-X | ELF 文件 |
| 数据段 (.data) | 已初始化全局/静态变量 | RW- | ELF 文件 |
| BSS 段 (.bss) | 未初始化全局/静态变量 | RW- | 不占文件空间（运行时清零） |
| 堆 | malloc/new 分配 | RW- | brk/sbrk/mmap |
| 栈 | 函数调用栈帧 | RW- | 自动增长，默认 8MB |
| mmap | 共享库、大文件 | RW- (共享) / RW- (私有) | mmap 系统调用 |

### 7.4 内核空间内存区域

```
高地址 ┌──────────────────┐
       │  fixmap          │ ← 编译期固定虚拟地址映射（APIC 等）
       ├──────────────────┤
       │  persistent kmap │ ← 长期映射 HIGHMEM 页（kmap()）
       ├──────────────────┤
       │  vmalloc 区      │ ← 非连续物理内存的连续虚拟地址
       ├──────────────────┤
       │  direct mapping  │ ← 物理内存直接映射（线性映射区）
低地址 └──────────────────┘
```

| 区域 | 用途 | 特点 |
|------|------|------|
| direct mapping | 物理页帧 → 虚拟地址 1:1 映射 | 最快访问，覆盖 ZONE_NORMAL |
| vmalloc | 非连续物理 → 连续虚拟 | 用于大块非连续分配（模块、vmap） |
| persistent kmap | 长期映射 HIGHMEM 页 | kmap() / kunmap() |
| fixmap | 编译期固定地址 | APIC、早期启动 |

### 7.5 Buddy System（伙伴系统）★ 核心

内核用伙伴系统管理物理页帧（order-0 = 4KB 粒度）。

#### 核心思想

- 物理内存按 2^n 大小分块（order 0~10，对应 4KB~4MB）
- 每个 order 维护一个 free_area 链表（11 条链表）
- 分配时从对应 order 的链表取；不够则向高 order「分裂」（split）
- 释放时检查 buddy 是否也在链表上，是则合并（coalesce）

```
order 10 (4MB)  ──split──>  order 9 (2MB) × 2
order 9  (2MB)  ──split──>  order 8 (1MB) × 2
...
order 1  (8KB)  ──split──>  order 0 (4KB) × 2
```

#### 分裂与合并

```
分配 order=2 (16KB)：
  order 2 链表空 → 从 order 3 取一块 → 分裂为两块 order 2
  → 一块入 order 2 链表，一块继续分裂
  → 直到 order 2 有可用块

释放 order=2 块：
  检查 buddy（地址 XOR order 位）是否在 order 2 链表
  → 在：合并成 order 3 块，检查 buddy 是否在 order 3 链表
  → 不在：块入 order 2 链表
```

#### 关联 soft lockup 成因④

kswapd 线程在 buddy system 上执行内存回收时：
- 高 memory pressure → kswapd 反复扫描各 zone 的 free_area 链表
- 分裂/合并操作持 zone->lock（自旋锁）
- 大量 split/coalesce 操作集中在单核 → **spinlock contention → soft lockup 成因②**
- kcompactd 规整内存（迁移碎片页）时也持 zone->lock → 同上

**排查命令：**
```bash
# 看各 zone 空闲情况
cat /proc/meminfo
# 看 buddy 链表状态
cat /proc/buddyinfo
# 看 kswapd/kcompactd 活动
vmstat 1 5   # si/so 列 > 0 表示活跃换页
```

### 7.6 Slab Allocator（slab 分配器）

Buddy 以 4KB 为最小粒度，但内核频繁分配小对象（task_struct、inode、dentry 等）， slab 层负责小对象分配。

#### 三层结构

```
slab（一个或多个连续的 page，由 buddy 分配）
  └── kmem_cache（同类对象的 slab 池，如 task_struct_cachep）
        └── object（单个对象，如一个 task_struct）
```

#### 三种状态链表

| 链表 | 含义 | 操作 |
|------|------|------|
| slabs_full | slab 内所有 object 都在用 | 分配时跳过 |
| slabs_partial | slab 内部分 object 在用 | 分配优先从这里取 |
| slabs_empty | slab 内无 object 在用 | 释放 object 后先入这里 |

#### 分配流程

```
kmalloc(size) → 选 kmem_cache（按 size 对齐）
  → slabs_partial 取 object（有空闲但未全空）
  → slabs_partial 空 → 从 slabs_empty 取 object
  → slabs_empty 空 → 向 buddy 申请新 slab（order 按 object_size 对齐）
  → 新 slab 拆出 object， slabs_full/partial/empty 重新分类
```

#### 关联 soft lockup 成因④

- kmem_cache 分配持 kmem_cache->lock（自旋锁）
- 高并发小对象分配（如大量 inode/dentry 创建）→ spinlock contention
- slab 收缩（slabs_empty 回收到 buddy）也持锁 → 回收抖动

### 7.7 kmalloc vs vmalloc

| 特性 | kmalloc | vmalloc |
|------|---------|--------|
| 物理内存 | 连续 | 非连续 |
| 虚拟地址 | 连续（direct mapping） | 连续（vmalloc 区） |
| 大小限制 | 受 buddy 最大 order 限制（32位 ~4MB） | 受虚拟地址空间限制 |
| 速度 | 快（direct mapping 直接访问） | 慢（需页表遍历） |
| 用途 | 小型内核缓冲、skb、bio | 大块非连续分配、模块代码 |

### 7.8 对 bootdiag 的价值

| 知识点 | 融入位置 | 说明 |
|--------|---------|------|
| buddy 分裂持 zone->lock | SOFT_LOCKUP 成因② | `native_queued_spin_lock_slowpath` 栈帧可能来自 buddy 分裂 |
| kswapd/kcompactd 高压 | SOFT_LOCKUP 成因④ | 线程名 kswapd/kcompactd → ④内存回收抖动 |
| slab 分配持锁 | SOFT_LOCKUP 成因② | 高频小对象分配触发 spinlock contention |
| `cat /proc/buddyinfo` | advise 排查路径 | 直接查看 buddy 链表碎片化程度 |
| `vmstat si/so` | advise 排查路径 | 判断换页活动是否活跃 |

---

## 八、Swap 机制与减少 Swap 使用（jb51.net）

> 来源：jb51.net「Linux 内存管理与减少 Swap 使用」(https://www.jb51.net/server/362859mhh.htm)
> 融入日期：2026-12-03
> 关联：soft lockup 成因④「内存回收抖动」——Swap 频繁触发是内存回收抖动的直接表现

### 8.1 Swap 本质

Swap 是硬盘上的预留区域，内存不足时作为「安全网」存放被换出的内存页。

| 操作 | 含义 | 触发条件 |
|------|------|---------|
| swap out | 内核将「不活跃」页移至 Swap | LRU 算法判定非活跃 |
| swap in | 访问时从 Swap 移回内存 | 进程访问被换出的页 |

**代价：** 磁盘 I/O 比 RAM 慢几个数量级 → 延迟飙升、I/O 瓶颈、Java Full GC 的 STW 时间延长、系统卡顿。

### 8.2 swappiness 机制

`vm.swappiness`（0~100，默认 60）控制内核使用 Swap 的积极性。

| 值 | 含义 | 适用场景 |
|----|------|---------|
| 0 | 仅在「绝对必要时」才换出匿名页 | 数据库/交易核心服务 |
| 1~10 | Java/数据库服务器推荐值 | 低延迟业务 |
| 60 | 默认平衡值 | 通用场景 |
| 100 | 积极使用 Swap | 极少使用 |

> **澄清：** swappiness=0 并非完全禁用 Swap，OOM 风险反而增加。极端内存溢出场景下仍可通过 Swap 兜底。

### 8.3 页面回收路径

```
内存压力 → 回收缓存（Page Cache）失败 → Swap 或 OOM
```

优化目标：阻止流程走到 Swap / OOM。

### 8.4 THP（透明大页）对 Java 的影响

THP 减少页表项、提升 TLB 命中率，但对 Java（G1/ZGC）存在负面影响：
- 内存分配延迟和碎片可能影响 GC 行为
- Java 场景应设为 `madvise` 或 `never`

### 8.5 zram 替代磁盘 Swap

zram 在内存中创建压缩块设备作为 Swap，速度远超磁盘 Swap，适合小内存 + 强 CPU 设备。

### 8.6 排查命令

```bash
free -h                                    # 内存和 Swap 使用概况
vmstat 1                                   # 实时监控 si/so 列
cat /proc/meminfo                          # 详细内存统计
cat /proc/sys/vm/swappiness                # 当前 swappiness
cat /sys/kernel/mm/transparent_hugepage/enabled  # THP 状态

# 各进程 Swap 占用 Top10
for file in /proc/*/status; do
  awk '/VmSwap|Name/{printf $2 " " $3}END{ print ""}' $file
done | sort -k 2 -n -r | head -10
```

### 8.7 与 soft lockup 的关联

| 关联点 | 说明 |
|--------|------|
| 页面回收阻塞 | 内存严重不足时，内核页面回收器长时间处于回收循环，进程进入不可抢占状态 → soft lockup |
| Swap I/O 竞争 | 大量换入换出占用磁盘带宽，其他 I/O 密集型任务被阻塞 → 内核延迟升高 |
| OOM Killer 触发 | swappiness=0 或回收失败时，内核直接杀进程 → `Out of memory: Killed process` |
| 诊断依据 | `vmstat` 的 si/so 列、`/proc/meminfo` 的 swap 统计可作为诊断输入 |

### 8.8 最佳实践

1. `vm.swappiness=1`（Java/数据库服务器）
2. 关闭 THP，设为 `madvise`
3. JVM 堆不超过物理内存 50~70%
4. 显式限制 `MaxMetaspaceSize`、`MaxDirectMemorySize`、线程栈
5. 使用 G1/ZGC 降低内存波动
6. 容器场景使用 cgroups（`--memory` / `--memory-swap`）限制内存
7. 考虑 zram 替代磁盘 Swap
8. 长期 Swap 使用率 >10% 且无法软件优化时，升级硬件

---

## 九、Swap 与磁盘缓存生产级优化（百度百家号）

> 来源：百度百家号「Linux 内存Swap、磁盘缓存优化，减少服务卡顿崩溃」(https://baijiahao.baidu.com/s?id=1875095013800412795)
> 融入日期：2026-12-03
> 关联：soft lockup 成因④——脏页批量刷盘 + 缓存回收抖动是内核延迟的隐性根源

### 9.1 核心风险

| 风险类型 | 根因 | 表现 |
|---------|------|------|
| Swap 致命卡顿 | 内核在物理内存剩余充足时主动置换冷数据 | 毫秒级/秒级阻塞、接口超时、CPU 上下文切换激增 |
| 磁盘缓存崩溃 | 空闲内存过低时内核一次性批量回收大量缓存 | 瞬时 IO 抖动、OOM 误杀正常进程 |

### 9.2 生产级 Swap 优化

**核心原则：杜绝业务进程使用 Swap，仅保留极小阈值兜底。**

| 场景 | swappiness | Swap 分区 | 说明 |
|------|-----------|----------|------|
| 数据库/交易核心 | 0 | 关闭 | 极致稳定 |
| Web/微服务集群 | 10 | 保留 | 平衡内存与 IO |
| 离线计算/日志节点 | 10~30 | 保留 | 高吞吐 |

```bash
# 临时生效
sysctl -w vm.swappiness=10

# 永久生效
echo "vm.swappiness = 10" >> /etc/sysctl.conf
sysctl -p
```

### 9.3 磁盘 PageCache 缓存精细化调优

四大核心参数控制脏页刷盘策略：

| 参数 | 默认值 | 生产最优值 | 作用 |
|------|-------|----------|------|
| `vm.dirty_background_ratio` | 10 | 5 | 后台异步刷盘阈值（%空闲内存） |
| `vm.dirty_ratio` | 20 | 10 | 前台同步刷盘阈值（阻塞所有写入） |
| `vm.dirty_expire_centisecs` | 3000 (30s) | 1000 (10s) | 脏数据过期时间 |
| `vm.dirty_writeback_centisecs` | 500 (5s) | 200 (2s) | 刷盘调度间隔 |

```bash
# 完整生产配置
cat >> /etc/sysctl.conf << 'EOF'
vm.swappiness = 10
vm.dirty_background_ratio = 5
vm.dirty_ratio = 10
vm.dirty_expire_centisecs = 1000
vm.dirty_writeback_centisecs = 200
vm.overcommit_memory = 1
EOF
sysctl -p
```

### 9.4 完整生产参数清单

| 参数 | 值 | 说明 |
|------|----|------|
| `vm.swappiness` | 10 | 核心业务禁止主动 Swap |
| `vm.dirty_background_ratio` | 5 | 分散后台刷盘 IO 压力 |
| `vm.dirty_ratio` | 10 | 杜绝全局写入阻塞 |
| `vm.dirty_expire_centisecs` | 1000 | 缩短脏数据缓存周期 |
| `vm.dirty_writeback_centisecs` | 200 | 高频巡检清理脏缓存 |
| `vm.overcommit_memory` | 1 | 适配业务内存申请机制 |
| `vm.min_free_kbytes` | 按规格自适应 | 预留足够空闲内存 |

### 9.5 巡检指标

| 指标 | 阈值 | 告警条件 |
|------|------|---------|
| Swap 使用率 | 0 | 核心业务节点 >0 即告警 |
| Swap 进出流量 | 0 | 持续非零为高危信号 |
| 物理内存使用率 | 85% | 持续超限触发告警 |
| 脏页缓存占比 | 接近 dirty_ratio | 需微调参数 |

### 9.6 与 bootdiag 的价值

| 知识点 | 融入位置 | 说明 |
|--------|---------|------|
| Swap I/O 竞争 → 内核延迟 | SOFT_LOCKUP 成因④ | si/so 持续非零 → 内存回收抖动 |
| 脏页批量刷盘 → IO 抖动 | SOFT_LOCKUP 成因⑤ | 存储链路异常的表现之一 |
| `vmstat si/so` | advise 排查路径 | 与第八节互补，量化 Swap 活动 |
| `vm.dirty_ratio` 调优 | advise 建议 | 生产环境内存调优参考 |

---

## 知识图谱：主题簇 → 项目模块映射总览

> 9 节内容按 3 个主题簇收敛后，与 YuchenOS 安装器各模块的映射关系一览。
> 诊断/排障遇到问题时，可按「症状 → 主题簇 → 章节」路径反查。

### 按项目模块反查（遇到问题看这里）

| 项目模块 | 常涉主题簇 | 关键章节 |
|---------|-----------|---------|
| `core/bootdiag.py` 启动诊断 | B 故障诊断、C 内存 | 二、四、七、八、九 |
| `core/auto_update.py` 自动更新 | B 故障诊断、C 内存 | 五、九 |
| `core/irqdiag.py` 中断诊断 | B 故障诊断 | 四 |
| `core/software_sync.py` 软件同步 | C 内存 | 八 |
| `core/colddata.py` 冷数据 | C 内存 | 九 |
| `core/install.py` 安装流程 | A 日志、B 故障 | 一、二、六 |
| `core/kernel_sync.py` 内核同步 | C 内存 | 七 |

### 按主题簇正查（想学什么看这里）

| 主题簇 | 核心问题 | 一句话入口 |
|--------|---------|-----------|
| A 日志体系与排障 | 日志在哪、怎么过滤 | 二：排障 8 文件速查 |
| B 系统故障诊断 | 系统锁死怎么分型 | 四：锁死三型分型 |
| C 内存管理体系 | 内存/Swap 怎么调 | 七：内存管理全景 |

### 横切主线

1. **日志链路主线**（一、二、三）：dmesg 内存缓冲 → rsyslog 落盘 → 过滤消费——诊断数据从产生到可用的完整链路，bootdiag 的「结论指回日志行号」依赖这条链路完整
2. **隐蔽故障主线**（四、五、六）：锁死分型、幽灵文件、VM 超卖——共同特征是「表象正常、根因隐蔽」，都要求先分型再深挖，与 bootdiag 的 DEGRADED 档「看起来绿其实烂」设计同源
3. **内存回收主线**（七、八、九）：Buddy/Slab → Swap → PageCache 调优——soft lockup 成因④「内存回收抖动」的理论根基，bootdiag advise 的排查路径直接引用
