# 「Linux日志」专辑知识归类（灵枢运维）

> 来源：微信专辑「Linux日志」（灵枢运维，5 篇）
> 提取日期：2026-12-03
> 归类原则：只保存与 YuchenOS 安装器/诊断模块直接相关的知识点

---

## 一、内核日志持久化（第 1 篇）

**核心知识点：dmesg 读的是内存环形缓冲区，重启即清空。**

| 概念 | 说明 |
|------|------|
| ring buffer | 内核日志驻留在内存的固定大小区域，新消息覆盖旧消息 |
| `dmesg -T` | 把原始时间戳（开机秒数）转成可读日期时间 |
| `kern.*` | rsyslog 设施选择器：内核来源的所有级别消息 |
| `/var/log/kern.log` | rsyslog 落盘目标，加一行 `kern.* /var/log/kern.log` 即持久化 |

**对项目的价值：**
- bootdiag 读的是串口日志（已落盘），不受此问题影响
- 但安装介质上的 dmesg 排查需注意：重启后缓冲区清空
- 批量部署脚本的幂等写法（`grep -Fxq` 整行匹配 + 仅新增时重启服务）值得借鉴

**一行配置：**
```bash
# /etc/rsyslog.conf 或 /etc/rsyslog.d/ 下
kern.*   /var/log/kern.log
```

---

## 二、Linux 排障 8 文件速查（第 2 篇）

**核心知识点：日志分两套体系，journald 管「收」，rsyslog 管「存」。**

| 文件 | 内容 | 命令 |
|------|------|------|
| `/var/log/messages` | 系统与服务错误（首选） | `tail -f` |
| `/var/log/secure` | 登录认证、安全事件 | `tail -f` |
| `/var/log/boot.log` | 开机引导过程 | `cat` |
| `/var/log/cron` | 计划任务执行 | `tail -f` |
| `/var/log/dmesg` | 内核缓冲（开机硬件） | `dmesg \| tail` |
| `/var/log/lastlog` | 最近一次成功登录 | `lastlog` |
| `/var/log/btmp` | 登录失败记录 | `lastb` |
| `/var/log/wtmp` | 登录/注销、启停永久记录 | `last` |

**journalctl 高频命令：**
```bash
journalctl -n 10          # 最近 10 条
journalctl -f             # 实时跟踪
journalctl -u nginx       # 某服务日志
journalctl _PID=1234      # 按 PID 过滤
journalctl --since today  # 今天以来
journalctl -k             # 只看内核日志
```

**优先级记忆：** emerg → alert → crit → err → warning → notice → info → debug（越往上越严重越少见）

**对项目的价值：**
- bootdiag 的阶段规则表与这套文件地图互补：串口日志映射到 boot.log 的角色
- 排查口诀「先时间窗 → 再服务 → 后安全」可融入 bootdiag 的 advice 文案

---

## 三、日志过滤方法论（第 3 篇）

**核心知识点：先定「要看的」（白名单），再排「不要看的」（黑名单）。**

| 思路 | 方向 | 适用场景 |
|------|------|---------|
| 白名单 | 命中即保留 | 已知问题关键字，精准定位 |
| 黑名单 | 命中即排除 | 去掉高频干扰，浮现线索 |

**四坑：**
1. `then ~` 是全局丢弃（本机也不记录），不是「只不发平台」
2. `contains` 大小写敏感，关键字不能太短太通用
3. 改 rsyslog 配置后必须 `systemctl reload rsyslog`
4. 顺序：先白名单确认问题关键字，再补黑名单——反过来会清掉故障现场

**对项目的价值：**
- bootdiag 的失败规则表本质是白名单思路（命中即分类）
- 可参考其「主机层减量 + 平台层检索」两层设计思想

---

## 四、锁死三型分型（第 4 篇）★ 已融入 bootdiag

**核心知识点：soft lockup / hard lockup / hung task 三类必须分型。**

| 类型 | 检测对象 | 典型日志 | 本质 |
|------|---------|---------|------|
| soft lockup | CPU 核 | `BUG: soft lockup - CPU#N stuck for Xs!` | 核被占住，中断仍开启 |
| hard lockup | CPU 核 | `hard LOCKUP` | 中断关闭，NMI 唤不醒 |
| hung task | 进程 | `INFO: task xxx blocked for more than 120s` | 进程睡死等锁/等 IO |

**六类常见成因（soft lockup）：**
1. 内核态死循环/驱动 bug（Call Trace 指向驱动函数）
2. 临界区过大持自旋锁做重活
3. 软中断/收包风暴（NET_RX 集中单核）
4. 内存回收抖动（kswapd/kcompactd 高压）
5. 网卡/光模块硬件异常（链路反复 up/down + 海量 RX dropped）
6. 虚拟化 steal time 高（先看 mpstat %steal）

**排查顺序：** Call Trace → CPU/steal 分布 → /proc/softirqs → ethtool 丢包 → 正常机对照

**已落地：** bootdiag.py 的 STARVATION 规则拆为 SOFT_LOCKUP / HARD_LOCKUP / HUNG_TASK 三条，nature 分别标 starvation / hard / waiting。

---

## 五、已删但仍打开的幽灵文件（第 5 篇）★ 已融入 auto_update

**核心知识点：rm 删的是目录项（文件名），不是数据块。进程持有 fd 时空间不释放。**

**根因：** `unlink` 只减链接计数，只要还有进程 open 着，inode 和数据块就保留。`du` 看不见（目录项没了），`df` 仍算已用。

**定位：** `lsof +L1`（链接数 < 1 但仍打开）或 `ls -l /proc/*/fd/ | grep deleted`

**热释放（不重启进程）：**
```bash
: > /proc/<PID>/fd/<N>    # 截断已删句柄，空间立即释放
```

**日常正确姿势：** `truncate -s 0 app.log` 或 `: > app.log`，不要 `rm` 正在写的日志。

**已落地：** auto_update.py 新增 `find_deleted_open_files()`，扫 /proc/*/fd 找 ` (deleted)` 后缀，只报告 + 建议截断，不自动动进程句柄。
