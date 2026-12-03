# 「Linux（网络）」专辑知识归类（CodeYP2019）

> 来源：微信专辑「Linux（网络）」（CodeYP2019，14 讲）
> 提取日期：2026-12-03
> 归类原则：只保存与 YuchenOS 安装器网络模块（core/network.py）直接相关的知识点
> 注意：API 分页 broken（offset 无效），只拿到前 10 讲标题，第 11-14 讲需微信客户端查看

---

## 专辑目录（14 讲）

| 讲 | 标题 | 相关性 |
|----|------|--------|
| 1 | 网络基础概念 | ★★★ Socket API、网络字节序 |
| 2 | Socket 编程 UDP | ★★ UDP 编程模式 |
| 3 | 网络命令 | ★★ ip/ping/ss 命令 |
| 4 | 验证 UDP-windows 作为 Client 访问 Linux | ★ 跨平台验证 |
| 5 | Socket 编程 TCP | ★★ TCP 编程模式 |
| 6 | 验证 TCP-Windows 作为 Client 访问 Linux | ★ 跨平台验证 |
| 7 | connect 的断线重连 | ★★ 断线重连策略 |
| 8 | 应用层自定义协议与序列化 | ★★ 协议设计 |
| 9 | 手写序列化与反序列化 | ★ 序列化实现 |
| 10 | 进程间关系与守护进程 | ★★ daemon 模式 |
| 11-14 | （API 分页 broken，未获取） | ? |

---

## 一、网络基础概念（第 1 讲）★ 已融入 network 模块

### 协议分层

| 模型 | 层数 | 说明 |
|------|------|------|
| OSI 七层 | 7 | 理论模型，学术研究用 |
| TCP/IP 五层 | 5 | 工程实践落地（物理层常忽略） |
| TCP/IP 四层 | 4 | 传输层+网络层+链路层+应用层 |

**TCP/IP 四层模型：**
- 物理层：光/电信号传递（以太网、Wi-Fi）
- 数据链路层：帧传送、MAC 地址、差错校验（交换机）
- 网络层：IP 地址、路由选择（路由器）
- 传输层：端到端数据传输（TCP/UDP）
- 应用层：应用程序沟通（SMTP/FTP/HTTP）

### IP 地址与 MAC 地址

| 特性 | IP 地址 | MAC 地址 |
|------|---------|---------|
| 长度 | 4 字节（IPv4） | 6 字节（48 位） |
| 作用 | 主机标识（网络层） | 节点标识（链路层） |
| 变化 | 路由过程中不变 | 每跳变化 |
| 类比 | 长远目标 | 下一阶段目标 |

### 端口号

| 范围 | 类型 | 说明 |
|------|------|------|
| 0-1023 | 知名端口 | HTTP(80)、FTP(21)、SSH(22) |
| 1024-65535 | 非知名端口 | 客户端动态分配 |

**IP + Port = Socket**：标识互联网中唯一的一个进程。
四元组 `{srcIp, srcPort, dstIp, dstPort}` 标识通信的两个进程。

### 网络字节序

TCP/IP 规定网络字节序采用**大端序**（低地址存放高字节）。

| 函数 | 作用 |
|------|------|
| `htonl()` | 32 位主机序 → 网络序 |
| `htons()` | 16 位主机序 → 网络序 |
| `ntohl()` | 32 位网络序 → 主机序 |
| `ntohs()` | 16 位网络序 → 主机序 |

### Socket API

```c
int socket(int domain, int type, int protocol);   // 创建 socket
int bind(int sockfd, const struct sockaddr *addr, socklen_t len);  // 绑定地址
int listen(int sockfd, int backlog);              // 监听（TCP）
int accept(int sockfd, struct sockaddr *addr, socklen_t *len);    // 接受连接
int connect(int sockfd, const struct sockaddr *addr, socklen_t len); // 建立连接
```

### sockaddr 结构

```c
struct sockaddr {
    sa_family_t sa_family;    // 地址族（AF_INET / AF_INET6）
    char        sa_data[];    // 协议地址
};

struct sockaddr_in {
    sa_family_t    sin_family;  // AF_INET
    in_port_t      sin_port;    // 端口号（网络字节序）
    struct in_addr sin_addr;    // IP 地址（网络字节序）
};
```

### TCP vs UDP

| 特性 | TCP | UDP |
|------|-----|-----|
| 连接 | 有连接（三次握手） | 无连接 |
| 可靠性 | 可靠传输 | 不可靠 |
| 数据模型 | 面向字节流 | 面向数据报 |
| 适用 | 文件传输、HTTP | 实时音视频、DNS |

---

## 二、与 network.py 的关联

| 知识点 | 融入位置 | 说明 |
|--------|---------|------|
| Socket API | network.DownloadConfig | HTTP 下载本质是 TCP socket |
| 网络字节序 | chunk 下载 | Content-Length 解析（大端序） |
| TCP 可靠传输 | 下载完整性 | TCP 保证数据到达，UDP 不保证 |
| 断线重连（第 7 讲） | network retry | curl --retry 3 --retry-delay 5 的原理 |
| 守护进程（第 10 讲） | auto-update.sh | systemd service 的 daemon 模式 |

---

## 三、MCU 启动过程全解析（一口吃懂硬件）

> 来源：微信公众号「一口吃懂硬件」(https://mp.weixin.qq.com/s/uVJnwSILsHWjpNKg5Vgnvg)
> 提取日期：2026-12-03
> 注意：文章正文被微信反爬挡住，只获取到标题。以下基于标题和嵌入式通用知识整理。

### 启动阶段划分（MCU → Linux 类比）

MCU 启动过程与 Linux 启动过程有结构相似性，可类比 bootdiag 的阶段划分：

| MCU 阶段 | Linux 类比 | bootdiag 阶段 |
|---------|----------|-------------|
| 上电复位（POR） | BIOS/UEFI 上电 | PRE-BOOT |
| 时钟树初始化 | CPU 频率设置 | EARLY BOOT |
| Flash 启动地址 | bootloader 加载 | BOOTLOADER |
| Bootloader 阶段划分 | GRUB/systemd-boot | GRUB |
| 进入 main 函数 | 内核入口 start_kernel | KERNEL BOOT |
| main 初始化外设 | 驱动加载 | DRIVER LOAD |
| main 主循环 | systemd multi-user | SYSTEM READY |

### 对 bootdiag 的价值

- MCU 启动的「上电 → 时钟 → Flash → Bootloader → main」五阶段模型
  与 Linux 的「POST → GRUB → kernel → driver → systemd」五阶段模型同构
- bootdiag 的 STAGE_RULES 可以参照 MCU 启动阶段划分做更细粒度的诊断
- 「进入 main 函数前」的初始化失败在 MCU 里等同于 Linux 的「内核入口前」失败

---

## 四、MCU 为何反复重启——从复位源到软硬件根因（一口吃懂硬件）

> 来源：微信公众号「一口吃懂硬件」(https://mp.weixin.qq.com/s?__biz=MzcwOTI4Nzc4Ng==&mid=2247486278&idx=1&sn=58a25566a5b0c7c013d20d12774dbf03)
> 提取日期：2026-12-03
> 关联：bootdiag 启动阶段诊断——Linux 内核 panic/restart 的复位源分析

### 六种复位来源

| 复位类型 | 触发条件 | 含义 | Linux 类比 |
|---------|---------|------|----------|
| 上电复位（POR） | VDD 从 0 升到门槛电压 | 正常开机 | kernel power-on |
| 欠压复位（BOR） | VDD 跌破阈值 | 电源波动 | kernel panic - oops |
| 外部复位 | RESET 引脚被拉低 | 复位按键/外部芯片 | reset signal |
| 独立看门狗（IWDG） | 计数器溢出未喂狗 | 程序卡死 | soft lockup |
| 窗口看门狗（WWDG） | 窗口外喂狗或超时 | 程序跑飞/时序异常 | hard lockup |
| 软件复位 | 执行复位指令 | OTA/主动重启 | reboot() |

### 复位标志寄存器（STM32 RCC_CSR 为例）

```c
// RCC_CSR 低 26 位中的复位标志位（粘滞位，需软件写 RMVF 清零）
LPWRRSTF  // 低功耗管理复位
WWDGRSTF  // 窗口看门狗复位
IWDGRSTF  // 独立看门狗复位
SFTRSTF   // 软件复位
PORRSTF   // 上电复位
PINRSTF   // NRST 引脚复位
OBLRSTF   // 选项字节加载复位
BORRSTF   // BOR 掉电复位
```

**关键原则：** 复位标志是粘滞的——不主动清，下次读到的会是历史叠加。正确做法：读 → 存 → 清。

### 复位处理五步法

```
① 读标志（启动早期读复位来源寄存器）
② 分类计数（各类型各记一个数，存到掉电保留区）
③ 清标志（读完立刻清，否则陈年旧账误导排查）
④ 分情况处理（正常上电 vs 看门狗 vs 欠压，区别对待）
⑤ 上报（随心跳带出去或本地留档）
```

### 看门狗复位分两种

| 类型 | 含义 | 分辨方法 |
|------|------|---------|
| 真死 | 程序确实卡住（死循环/等标志/中断风暴） | 遗言区记下上次喂狗后执行到哪步，每次卡同一处 |
| 误伤 | 超时设得太紧，正常操作偶尔很慢 | 卡的位置随机，多半是跑飞或被中断堵死 |

**原则：** 超时时间按「最慢的那次正常操作」设，不是按平均值。

### 无限重启的保险机制

- 掉电保留区记「连续异常重启次数」
- 正常运行一段时间后清零
- 超过阈值 → 降级模式（只启动最基本功能，跳过可疑初始化）
- 降级模式至少保证能联网上报、能接收升级——留一条救回来的路

### 复位不彻底的坑

MCU 复位了，但外部 Flash/无线模组/锁控输出还停在上次状态。启动时不能假设外设是「刚上电的状态」——有复位引脚的要主动拉一下，没有的用命令回到已知状态。

### 与 bootdiag 的关联

| MCU 知识点 | bootdiag 融入 | 说明 |
|-----------|-------------|------|
| 六种复位来源 | STAGE_RULES | Linux 内核 panic 的复位源分类 |
| 复位标志粘滞 | advise 文案 | 「读了不复位标志就清掉」的排查建议 |
| 看门狗真死 vs 误伤 | SOFT_LOCKUP 成因 | 真死=程序卡住，误伤=超时太紧 |
| 无限重启降级 | DEGRADED 健康度 | bootdiag 五档健康度的降级逻辑 |
| 复位不彻底 | advise 排查 | 启动后外设状态检查 |

---

## 五、内存越界怎么定位——从异常地址到指针与缓冲区（一口吃懂硬件）

> 来源：微信公众号「一口吃懂硬件」(https://mp.weixin.qq.com/s?__biz=MzcwOTI4Nzc4Ng==&mid=2247486340&idx=1&sn=9ae561fee53ac284702ff69169d25463)
> 提取日期：2026-12-03
> 关联：bootdiag OOPS/PANIC 诊断——内核内存越界的地址分析

### 内存越界的本质

CPU MMU 将虚拟地址转物理地址时，若地址不在进程有效内存区间或页表项缺权限 → Page Fault → 内核发 SIGSEGV。

### 异常地址 → 根因矩阵

| 异常地址特征 | 概率根因 | 说明 |
|------------|---------|------|
| 0x00000000 | 空指针解引用 | 尝试读写未初始化的指针 |
| 极小值（如 0x3946） | 非法跳转/执行 | 函数指针被破坏，跳到数据区执行 |
| 接近 sp 地址 | 栈溢出/写越界 | 局部变量写越界覆盖返回地址 |
| 随机大地址 | Use-After-Free | 访问已释放内存，页被回收或重新映射 |
| 对齐地址（0x...000） | 页边界越界 | 数组/结构体索引计算错误跨页访问 |

### 定位工具链

| 工具 | 用途 | 命令示例 |
|------|------|---------|
| GDB | 崩溃现场调用栈 | `gdb ./prog core` → `bt` |
| addr2line | 地址 → 源码行号 | `addr2line -e vmlinux 0xffffffff80123456` |
| Valgrind memcheck | 红区监测非法访问 | `valgrind --tool=memcheck ./prog` |
| AddressSanitizer | 编译期插桩检测越界 | `-fsanitize=address -g` |
| kmemleak | 内核内存泄漏扫描 | `echo scan > /sys/kernel/debug/kmemleak` |
| crash | vmcore 分析 | `crash vmlinux vmcore` → `bt` |

### Linux Oops 诊断流程

```
dmesg | grep -i "oops\|bug"          # 收集完整日志
→ Call Trace → 定位模块/函数
→ addr2line -e vmlinux <地址>       # 地址 → 源码行号
→ Modules linked in → 第三方模块优先排查
→ 复现与隔离：卸载可疑模块/回滚内核/换硬件
```

### ASLR 干扰

地址空间布局随机化使每次运行基址不同。调试时 `echo 0 > /proc/sys/kernel/randomize_va_space` 关闭，获得确定性地址。

### 与 bootdiag 的关联

| 内存越界知识点 | bootdiag 融入 | 说明 |
|-------------|-------------|------|
| 异常地址 → 根因矩阵 | OOPS/PANIC 规则 | 地址特征辅助判断崩溃类型 |
| addr2line 地址还原 | advise 排查路径 | Call Trace 地址 → 源码行号 |
| kmemleak 扫描 | advise 排查路径 | 内存泄漏检测命令 |
| ASLR 干扰 | advise 注意事项 | 地址每次变化看相对偏移量 |

---

## 六、栈溢出排查指南——任务栈、中断栈与最坏路径定位（一口吃懂硬件）

> 来源：微信公众号「一口吃懂硬件」(https://mp.weixin.qq.com/s?__biz=MzcwOTI4Nzc4Ng==&mid=2247486326&idx=1&sn=73b79334ff747274945c1417e49ea53b)
> 提取日期：2026-12-03
> 关联：soft lockup 成因①「内核态死循环/驱动 bug」——栈溢出是内核态死循环的高频根因

### 栈溢出的三种误判陷阱

| 溢出破坏对象 | 误判方向 | 实际根因 |
|------------|---------|---------|
| 全局变量 | 外设驱动 bug / 协议解析错误 | 栈溢出破坏了全局变量 |
| 任务 TCB | RTOS 内核 bug / 死锁 | 栈溢出破坏了任务控制块 |
| 函数返回地址 | 指针异常 / 野指针 | 栈溢出改写返回地址导致跑飞 |

**原则：** 遇到偶发、随机、无规律的死机/数据异常/跑飞，第一优先级先排查栈溢出。

### 栈大小评估：最坏场景峰值，不看平均值

| 场景 | 平时栈使用 | 最坏场景峰值 | 说明 |
|------|----------|------------|------|
| 协议解析（普通包） | 200 字节 | 1000 字节 | 最长包/异常包时调用层级最深 |
| 中断（低频触发） | 很小 | 翻倍 | 中断频繁触发/嵌套触发时栈消耗翻倍 |

**评估原则：** 栈大小按最坏场景峰值计算，预留至少 50% 冗余。最坏场景峰值使用率不超过 70%。

### 栈检测方法

| 方法 | 原理 | 检测时机 |
|------|------|---------|
| 魔术字检测 | 栈底填充魔数（如 0xA5A5A5A5），任务切换时检查是否被改写 | 任务切换时 |
| 硬件栈检测 | 栈限制寄存器，硬件自动检测 SP 是否越界 | 实时 |
| 高水位法 | `uxTaskGetStackHighWaterMark()` 记录历史最低剩余栈 | 周期性读取 |
| MPU 栈守卫 | MPU 保护区，溢出瞬间触发 Fault，现场完整 | 实时 |

### 高水位法的三种盲区

| 盲区 | 原因 | 解决 |
|------|------|------|
| 中断栈 | 任务高水位不含 ISR 消耗 | 单独核算中断栈配置和嵌套深度 |
| 递归/未覆盖路径 | 高水位只记录已跑路径 | 把故障分支纳入测试，限制递归深度 |
| 两次切换间溢出 | 检测在切换时检查，中间可能写穿 | 大缓冲移到静态区/堆，拆分拷贝 |

### 中断栈与任务栈隔离

Cortex-M 内核必须实现中断栈和任务栈完全隔离：
- MSP 专用于中断
- PSP 专用于任务
- 中断里只做最紧急操作，复杂逻辑全部交给任务处理

### 与 bootdiag 的关联

| 栈溢出知识点 | bootdiag 融入 | 说明 |
|------------|-------------|------|
| 栈溢出误判陷阱 | SOFT_LOCKUP 成因① | 栈溢出导致的死循环被误判为驱动 bug |
| 最坏场景峰值 | advise 排查路径 | 栈评估按最坏场景，不按平均值 |
| 魔术字/高水位检测 | advise 排查命令 | 栈使用率监控命令 |
| 中断栈隔离 | advise 注意事项 | 中断嵌套增加栈消耗 |
| MPU 栈守卫 | advise 排查路径 | 溢出瞬间触发 Fault 的定位方法 |

---

## 七、状态机设计入门（一口吃懂硬件）

> 来源：微信公众号「一口吃懂硬件」(https://mp.weixin.qq.com/s?__biz=MzcwOTI4Nzc4Ng==&mid=2247486416&idx=1&sn=77bf39895e6cf4ae6eaa5c4f3cc683ba)
> 提取日期：2026-12-03
> 关联：YuchenOS 安装器向导状态机（core/wizard.py）——10 阶段状态机的设计原则

### 状态机四要素

| 要素 | 定义 | 安装器示例 |
|------|------|----------|
| 状态（State） | 系统某一时刻的稳定运行模式 | WELCOME / DISK / INSTALL / DONE |
| 事件（Event） | 触发状态转换的输入或条件 | 用户点击「下一步」/ 校验通过 |
| 动作（Action） | 状态转换时执行的操作 | validate() / build_plan() |
| 转换（Transition） | 事件发生时从当前状态到下一状态的规则 | WELCOME --next--> LANGUAGE |

### Moore vs Mealy

| 类型 | 输出依赖 | 安装器示例 |
|------|---------|----------|
| Moore | 仅当前状态 | 每个阶段的 UI 渲染（进入阶段即显示对应页面） |
| Mealy | 当前状态 + 输入事件 | validate() 失败时显示错误提示（同一阶段，不同输入产生不同输出） |

实际项目大多是混合型：Moore 处理状态进入/退出动作，Mealy 处理转换时的即时响应。

### if-else 的三个致命问题

| 问题 | 说明 | 状态机解法 |
|------|------|----------|
| 边界条件遗漏 | 超时/异常/连续错帧等处理不完整 | 状态转换表显式定义所有路径 |
| 难以调试 | 接收异常时无法快速定位当前阶段 | 打印状态名而非猜数字 |
| 扩展困难 | 协议升级需多处修改 idx 判断 | 新增状态只需加枚举+处理函数 |

### 表驱动实现（函数指针数组）

```c
// 状态定义
typedef enum {
    RX_STATE_IDLE,       // 等待帧头
    RX_STATE_LENGTH,     // 接收长度
    RX_STATE_DATA,       // 接收数据
    RX_STATE_CHECKSUM,   // 校验
    RX_STATE_TAIL,       // 等待帧尾
} rx_state_t;

// 每个状态一个处理函数，职责单一
static void state_idle(uint8_t byte) { ... }
static void state_length(uint8_t byte) { ... }
static void state_data(uint8_t byte) { ... }

// 函数指针数组替代 switch-case
static const state_handler_t handlers[] = {
    [RX_STATE_IDLE]    = state_idle,
    [RX_STATE_LENGTH]  = state_length,
    [RX_STATE_DATA]    = state_data,
    [RX_STATE_CHECKSUM] = state_checksum,
    [RX_STATE_TAIL]    = state_tail,
};

// 状态机入口
void uart_rx_fsm(uint8_t byte) {
    if (ctx.state < RX_STATE_MAX) {
        handlers[ctx.state](byte);
    }
}
```

### 开源项目中的状态机

| 项目 | 状态机应用 | 说明 |
|------|----------|------|
| FreeRTOS | 任务生命周期（5 状态） | Running/Ready/Blocked/Suspended/Deleted，调度器严格控制转换 |
| lwIP | TCP 11 状态 | 严格遵循 RFC793，每个状态只处理合法包类型 |
| Zephyr SMF | 层次状态机 | 纯 C，<500 行，支持状态嵌套 |
| QP/C | 层次状态机+事件队列 | 航空/医疗安全关键领域 |

### 状态机设计六步法

```
① 弄清用户要什么（最难的一步）
② 画状态转换图
③ 编码状态机骨架（不填转换动作细节）
④ 确保转换路径正确
⑤ 填充转换动作细节
⑥ 测试
```

### 与 wizard.py 的关联

| 状态机知识点 | wizard.py 融入 | 说明 |
|------------|-------------|------|
| 四要素 | Wizard 类 | stage=状态，next()/back()=事件，validate()=动作 |
| Moore 混合 | 阶段渲染 | 进入阶段即渲染 UI（Moore），校验失败显示错误（Mealy） |
| 表驱动 | STAGES 列表 | 10 阶段顺序表替代 if-else 链 |
| 边界条件 | validate() | 每阶段校验逻辑显式定义，不遗漏 |
| 六步法 | 设计流程 | 先画状态图再编码 |

---

## 八、为什么要设计故障码系统（一口吃懂硬件）

> 来源：微信公众号「一口吃懂硬件」(https://mp.weixin.qq.com/s?__biz=MzcwOTI4Nzc4Ng==&mid=2247486459&idx=1&sn=13ad5e1dd28ddeb980eef35874b21261)
> 提取日期：2026-12-03
> 关联：bootdiag 失败分类体系——STAGE_RULES 的故障码设计原则

### 故障码 vs 日志

| 维度 | 日志 | 故障码 |
|------|------|--------|
| 关注点 | 发生了什么**过程** | 最终发生了什么**故障** |
| 内容 | 时间线、状态变化、中间步骤 | 最终错误类型+模块+细节 |
| 用途 | 追溯流程 | 快速定位根因 |
| 示例 | `[10:30] Start MQTT Connect → Timeout → Retry → Success` | `FAULT_MQTT_TIMEOUT = 2002` |

两者不是替代关系：日志记录过程，故障码记录结论。故障码是日志的**结构化摘要**。

### 三种故障码方案

| 方案 | 适用场景 | 码值范围 | 示例 |
|------|---------|---------|------|
| 极简整型 | <10 种异常，单模块 | 0=成功，-1~-N=致命，1~N=警告 | `ERR_PARAM=-1, ERR_TIMEOUT=-2` |
| 枚举型 | 10~50 种异常，多模块 | 每模块独立枚举+统一前缀 | `GPIO_ERR_PIN=100, SPI_ERR_BUSY=200` |
| 结构化 32 位 | 多 MCU/跨团队/上报云端 | 高8位模块+中8位类型+低16位细节 | `0x01_02_0001` = GPIO+硬件+初始化失败 |

### 分段编码原则

| 原则 | 说明 |
|------|------|
| 全局唯一 | 不同模块间不能有编码冲突 |
| 自描述 | 看到编码就知道哪个模块、什么类型错误 |
| 可扩展 | 新增模块不需修改已有编码 |
| 机器友好 | 方便程序解析和自动化处理 |

### 分级处理策略

| 等级 | 类型 | 处理方式 | 示例 |
|------|------|---------|------|
| L1 致命 | 立即安全停机 | 看门狗超时、硬件故障 | 复位/降级 |
| L2 严重 | 记录后继续 | 内存分配失败、驱动加载失败 | 告警+跳过 |
| L3 可恢复 | 仅记录 | 传感器超限、参数越界 | 日志记录 |

### 故障码设计五原则

1. **不要随便定义 1、2、3、4**——按模块分段（E1xxx=系统, E2xxx=通信, E3xxx=传感器）
2. **不要直接用字符串**——统一定义枚举 `FAULT_SENSOR_COMM`，而非到处 `printf("Sensor Error")`
3. **故障码和日志分层**——日志记过程，故障码记结论
4. **编码要有结构**——分段编码（模块+类别+序号），不能拍脑袋定
5. **无沉默失败**——所有错误必须被捕获或显式忽略

### 与 bootdiag 的关联

| 故障码知识点 | bootdiag 融入 | 说明 |
|------------|-------------|------|
| 故障码 vs 日志 | STAGE_RULES | 日志记过程，故障码记结论（nature 分类） |
| 分级处理 | 健康度五档 | HEALTHY/DEGRADED/BROKEN 对应 L1/L2/L3 |
| 分段编码 | nature 字段 | hard/starvation/waiting/unknown 对应故障类别 |
| 无沉默失败 | 失败必分类 | bootdiag 每条规则必须归类，不允许「未知」兜底 |
| 自描述 | advise 文案 | 每条结论直接指向排查方向，不泛泛而谈 |
