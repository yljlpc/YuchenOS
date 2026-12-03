# 「Linux（网络）」专辑知识归类（CodeYP2019 + 一口吃懂硬件）

> 来源：微信专辑「Linux（网络）」（CodeYP2019，14 讲）+ 微信公众号「一口吃懂硬件」
> 提取日期：2026-12-03
> 归类原则：只保存与 YuchenOS 安装器/诊断模块直接相关的知识点
> 注意：CodeYP2019 专辑 API 分页 broken（offset 无效），只拿到前 10 讲标题，第 11-14 讲需微信客户端查看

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

---

## 九、设备自恢复机制怎么设计（一口吃懂硬件）

> 来源：微信公众号「一口吃懂硬件」(https://mp.weixin.qq.com/s?__biz=MzcwOTI4Nzc4Ng==&mid=2247486554&idx=1&sn=50289a74072ba2ba2c1528d2ff494278)
> 提取日期：2026-12-03
> 关联：bootdiag DEGRADED 健康度 + auto_update 自动恢复链路

### 恢复策略分级（从小到大，影响范围递增）

| 等级 | 触发条件 | 恢复动作 | 影响范围 | 恢复时间 |
|------|---------|---------|---------|---------|
| 应用级重启 | 单进程崩溃/业务异常 | 终止进程，守护进程重启 | 单个应用 | 秒级 |
| 子系统复位 | 驱动失效/外设通信失败 | 复位硬件模块+重启驱动 | 局部功能 | 数百毫秒~秒级 |
| 暖启动 | 内核服务挂起/多应用关联故障 | 有序关闭应用+重新初始化 | 所有应用 | 数秒 |
| 冷启动 | 硬件看门狗超时/严重硬件异常 | 完整硬件复位+Bootloader | 整个系统 | 数十秒+ |

**设计要点：** 优先尝试影响范围小、恢复速度快的策略。连续失败 N 次再升级。

### 分级降级状态机（S0→S4）

| 状态 | 触发条件 | 恢复动作 |
|------|---------|---------|
| S0 正常 | 一切正常 | 正常运行 |
| S1 警戒 | free_kb<200 或 frame_ms>3000 | 跳帧保流程，维持心跳 |
| S2 熔断 | free_kb<120 或连续 3 帧超时 | 结束会话，释放大对象，回待机 |
| S3 软复位 | S2 自救 60s 无效 | powerRestart()，清状态重建线程 |
| S4 硬件复位 | S3 后仍恶化 | WDT 硬件复位 |

**关键细节：** S2 的恢复必须是「资源真的回来了」——只改状态位而内存没释放，下次立刻再熔断，形成状态抖动。回升条件要同时带「队列清空 + free 回升到阈值以上」。

### 看门狗的两个陷阱

| 陷阱 | 说明 | 解法 |
|------|------|------|
| 主循环喂狗 ≠ 系统健康 | 网络线程死锁时主循环照常喂狗，设备永久卡「在线但不应答」 | 每个线程独立喂狗，全员健康才喂 |
| 一个线程喂狗 = 替所有线程担保 | 采集/网络线程卡死，只要主循环还在跑就发现不了 | 多线程投票制，全员健康才清零 |

### 黑匣子：故障现场留存

| 记录类别 | 内容 | 用途 |
|---------|------|------|
| 复位与异常事件 | 复位原因寄存器、时间戳、降级等级 | 追溯根因 |
| 状态跳转 | 来源等级→目标等级、触发原因、健康计数 | 分析降级链路 |
| 运行统计 | 心跳丢失次数、外设连续失败计数、喂狗最大间隔 | 发现慢性故障 |

实现：环形缓冲区 + RAM 保留最近记录 + 定期批量写非易失存储 + 异常时立即写入。每条记录带 CRC，掉电只丢最后一条。

### 自动恢复与人工介入的边界

| 边界 | 规则 | 说明 |
|------|------|------|
| 确认期 | 连续 N 秒自检通过才允许回升 | 通信类可短，电源类必须长 |
| 恢复次数限制 | 短时间反复降级又恢复 = 周期性故障源 | 停止无限重试，交人工 |
| 安全输出 | 涉及安全输出的场景必须先确认 | 电机/加热/门锁不可自动恢复 |

### 与 bootdiag / auto_update 的关联

| 自恢复知识点 | 项目融入 | 说明 |
|------------|---------|------|
| 恢复分级（应用→子系统→暖→冷） | auto_update.sh | 重启触发自动更新的分级策略 |
| 分级降级 S0→S4 | bootdiag DEGRADED | 健康度五档与降级状态机同构 |
| 看门狗双陷阱 | bootdiag SOFT_LOCKUP | 主循环喂狗掩盖线程死锁 |
| 黑匣子留存 | bootdiag 日志留存 | 串口日志 = Linux 版黑匣子 |
| 恢复次数限制 | auto_update 清理策略 | 短时间反复重启不无限重试 |
| 安全输出确认期 | bootdiag advise | 涉及安全输出的恢复需确认期 |

---

## 十、加句打印故障就消失——日志改变时序，掩盖竞态与内存问题（一口吃懂硬件）

> 来源：微信公众号「一口吃懂硬件」(https://mp.weixin.qq.com/s?__biz=MzcwOTI4Nzc4Ng==&mid=2247486795&idx=1&sn=7b5ca732b942448ce8c3884377c9a939)
> 提取日期：2026-12-03
> 关联：bootdiag 诊断方法论——Heisenbug 现象与 bootdiag 的非侵入式诊断原则

### Heisenbug 本质

加 printf 后故障消失，**极少是 bug 被修好了**——是观察动作改变了被观察系统的状态。

### printf 的四条影响通道

| 通道 | 影响 | 典型表现 |
|------|------|---------|
| A 执行时间 | 串口打印毫秒级，窗口拉长 | 竞态窗口错开，故障不复现 |
| B 调度与打断 | printf 内含锁/信号量/忙等 | 任务被切走，中断延迟改变 |
| C 内存与优化 | 压栈几百字节~几KB，编译器优化边界 | 栈布局重排，变量缓存策略变化 |
| D 副作用 | printf 内部锁/malloc/缓冲区状态 | 恰好拉平某个缓冲区的时序 |

### 控制变量实验法（E1→E5）

| 实验 | 改动 | 验证目标 |
|------|------|---------|
| E1→E2 | printf 换成 `for(volatile i=0;i<100000;i++)` 延时 | 确认是「时间」而非「打印内容」起效 |
| E2→E3 | 延时换成 GPIO 翻转（几十纳秒） | 确认低扰动观察手段是否干净 |
| E3→E4 | GPIO 换成 DWT 周期计数器存全局变量 | 定性变定量，测出关键区间耗时 |
| E4→E5 | 串口打印换成 RAM 环形缓冲区记录 | 不改变时序的日志，稳定复现 |

### 调试手段侵入性对比

| 手段 | 侵入性 | 对时序影响 | 核心风险 |
|------|--------|----------|---------|
| printf | 极高 | 巨大 | Heisenbug / 阻塞 I/O |
| fprintf(stderr) | 高 | 较大 | 缓冲机制差异导致输出丢失 |
| GDB dprintf | 低 | 中 | 调试器挂载性能开销 |
| Ring Buffer | 极低 | 几乎为零 | 内存溢出风险 |
| kprobes/eBPF | 极低 | 微乎其微 | 竞态与复杂状态追踪 |

### 中断上下文调用 printf = 自杀

中断处理程序要求极高实时性，printf 涉及文件描述符锁和缓冲区同步，极易导致系统死锁或崩溃。

### 与 bootdiag 的关联

| Heisenbug 知识点 | bootdiag 融入 | 说明 |
|----------------|-------------|------|
| 四条影响通道 | advise 注意事项 | 诊断时避免加打印改变时序 |
| 控制变量实验法 | advise 排查路径 | 一次只改一个变量，结论才可信 |
| Ring Buffer 替代 printf | bootdiag 串口日志 | 串口日志本身就是非侵入式记录 |
| 中断上下文禁 printf | advise 注意事项 | 内核态诊断不用 printk 改时序 |
| kprobes/eBPF | qemugdb 模块 | 动态插桩替代 printk 的内核诊断 |

---

## 十一、内存还有剩余为何申请失败（一口吃懂硬件）

> 来源：微信公众号「一口吃懂硬件」(https://mp.weixin.qq.com/s?__biz=MzcwOTI4Nzc4Ng==&mid=2247486826&idx=1&sn=b5c9e1c022e56749208c270ed9ee9450)
> 提取日期：2026-12-03
> 关联：soft lockup 成因④——内存回收抖动的底层机制

### 核心问题

总空闲量 ≠ 一次能申请的大小。malloc 需要**连续**地址，三块分散的 8KB 不能拼成 12KB。

### 10 个常见疑问

| # | 疑问 | 根因 |
|---|------|------|
| 01 | 总空闲量不等于一次能申请的大小 | malloc 要连续地址，最大连续块才是关键 |
| 02 | 碎片怎样把大块空闲切成小块 | 长寿命对象与短寿命对象交错 → 外部碎片 |
| 03 | 申请大小还要加上对齐与管理开销 | 块管理头+地址对齐+最小块尺寸+调试保护区 |
| 04 | 剩余内存可能属于另一块内存池 | DMA 缓冲区/普通堆/专用池各自独立 |
| 05 | 失败时刻的峰值比平时余量更关键 | 图片切换/TLS 握手/OTA 有短时峰值 |
| 06 | 泄漏与碎片需要不同证据 | 总空闲降=泄漏；最大块降=碎片；可同时发生 |
| 07 | 越界写入会让空闲统计失去可信度 | 堆损坏破坏分配器元数据，统计值不可信 |
| 08 | 失败日志必须对准实际申请路径 | 请求字节数+接口+区域能力+调用模块+时间 |
| 09 | 整改要对应已经查明的原因 | 碎片→预分配池；峰值→复用工作区；泄漏→修所有权 |
| 10 | 验收要看长期运行与失败后行为 | 峰值工况+失败注入+降级路径验证 |

### 碎片 vs 泄漏的证据区分

| 证据 | 碎片 | 泄漏 |
|------|------|------|
| 总空闲量 | 大致稳定 | 持续降低 |
| 最大连续块 | 逐步缩小 | 同步缩小 |
| 循环执行后 | 总空闲恢复 | 总空闲不恢复 |
| 重启后 | 恢复 | 恢复（不能区分） |

### 失败日志必备字段

```
请求字节数 | 接口/内存池 | 能力要求 | 对齐要求 | 调用模块 | 时间
总空闲量 | 最大连续块 | 历史最小余量
```

### 平台接口

| 平台 | 获取总空闲 | 获取最大块 | 获取历史最小 |
|------|----------|----------|------------|
| FreeRTOS heap_4 | `xPortGetFreeHeapSize()` | `vPortGetHeapStats()` | `xPortGetMinimumEverFreeHeapSize()` |
| ESP-IDF | `heap_caps_get_free_size(caps)` | `heap_caps_get_largest_free_block(caps)` | — |

### 与 bootdiag 的关联

| 内存申请失败知识点 | bootdiag 融入 | 说明 |
|----------------|-------------|------|
| 总空闲 ≠ 最大连续块 | SOFT_LOCKUP 成因④ | buddy system 的 free_area 链表碎片化 |
| 碎片 vs 泄漏证据 | advise 排查路径 | `cat /proc/buddyinfo` 看碎片化程度 |
| 峰值比平时余量关键 | advise 注意事项 | 内存压力峰值时刻才是诊断窗口 |
| 越界写入破坏统计 | OOPS/PANIC 规则 | 堆损坏导致统计值不可信 |
| 失败日志对准申请路径 | advise 排查路径 | 日志必须含请求大小+区域+模块 |

---

## 十二、断网重连，为何越连越乱（一口吃懂硬件）

> 来源：微信公众号「一口吃懂硬件」(https://mp.weixin.qq.com/s?__biz=MzcwOTI4Nzc4Ng==&mid=2247487270&idx=1&sn=20d650a3c673d38f95fb3215ae652fa4)
> 提取日期：2026-12-03
> 关联：network.py 下载重试逻辑——curl --retry 的退避策略设计

### 固定间隔重试的两个极端

| 极端 | 表现 | 后果 |
|------|------|------|
| 弱网闪断 | 3 秒太慢 | 用户看到长时间"离线" |
| 长时间断网 | 3 秒太密 | 日志刷几十兆、电量掉一半、broker 连接数打满 |

### 指数退避 + 抖动（防惊群）

```
delay = min(base × 2^attempt, maxDelay) + random_jitter
```

| 参数 | 推荐值 | 说明 |
|------|-------|------|
| base | 1~2 秒 | 前几次快速恢复 |
| maxDelay | 30~60 秒 | 长时间断网不烧资源 |
| jitter | ±1 秒 | 打散批量设备的重连节奏 |

**惊群效应：** 500 台设备同时掉线，退避序列完全一致 → 每轮都是 500 台同时打过来 → broker 抖动 → 二次掉线。

### 四件事缺一不可

| 要素 | 作用 | 缺失后果 |
|------|------|---------|
| 退避策略 | 指数+抖动+上限 | 重连风暴/日志爆炸 |
| 会话策略 | cleanSession 与丢失的订阅 | 重连后订阅丢了 |
| 离线队列 | 上限与丢弃策略 | 离线期间指令全丢 |
| 幂等处理 | QoS1 必然重复 | 消息重复处理 |

### 心跳保活：TCP 存在 ≠ 可用

| 层级 | 机制 | 局限 |
|------|------|------|
| 应用层心跳 | 自定义心跳帧+回执 | 毫秒级感知，携带 seq/ts/状态 |
| TCP keepalive | 内核协议栈 | 默认 2h 才发现断线 |

**判定链路真实失效：** 连续 N 次心跳无应答 → 主动关闭僵死套接字 → 触发重连。

### 常见坑

| 坑 | 表现 | 后果 |
|----|------|------|
| 只靠 TCP keepalive | 断线 2h 才发现 | 大量数据缺口 |
| 心跳周期 > NAT 超时 | 连接被单向回收 | 平台"假在线" |
| 重连无退避 | 平台重启即雪崩 | 连不上、CPU 打满 |
| 重连无抖动 | 周期性尖峰 | 采集时延抖动 |
| 判定死后不关 socket | fd 泄漏 | 新设备连不上 |
| 无 seq 断号检测 | 丢包不可见 | 数据完整性无法证明 |

### 与 network.py 的关联

| 重连知识点 | network.py 融入 | 说明 |
|----------|---------------|------|
| 指数退避+抖动 | `curl --retry 3 --retry-delay 5` | 下载重试的退避策略 |
| 心跳保活 | 下载完整性校验 | TCP 连接存在≠数据完整 |
| 会话策略 | chunk 下载断点续传 | 网络中断后从中断处继续 |
| 幂等处理 | SHA256 校验 | 重试后验证数据完整性 |

---

## 13. SPI 子系统架构（来源：一口吃懂硬件）

### SPI 三层架构

| 层 | 角色 | 说明 |
|----|------|------|
| SPI 核心 | 抽象层 | 管理控制器注册、设备匹配、消息队列 |
| SPI 控制器驱动 | 主控端 | 实现硬件寄存器操作，管理 CS/时钟/DMA |
| SPI 设备驱动 | 从设备端 | 匹配 compatible，probe 时初始化外设 |

### 五个核心结构体

| 结构体 | 角色 | 关键成员 |
|--------|------|---------|
| `struct spi_controller` | 一个 SPI 主控 | `bus_num`、`num_chipselect`、`mode_bits`、`bits_per_word_mask`、`min/max_speed_hz`、回调 `setup`/`transfer_one`/`transfer_one_message` |
| `struct spi_driver` | 从设备驱动 | `id_table`（匹配表）、`probe`、`remove`、`shutdown` |
| `struct spi_device` | 一个 SPI 从设备 | `max_speed_hz`、`chip_select`、`bits_per_word`、`mode`（CPOL/CPHA/CS_HIGH/LSB_FIRST/3WIRE/LOOP） |
| `struct spi_message` | 一次完整传输 | `transfers` 链表、`complete` 回调、`status`、`actual_length` |
| `struct spi_transfer` | 最小传输单元 | `tx_buf`/`rx_buf`、`len`、`speed_hz`、`bits_per_word`、`cs_change`、`delay_usecs` |

### SPI 模式常量

```
SPI_MODE_0  (CPOL=0, CPHA=0)  // 原始 MicroWire
SPI_MODE_1  (CPOL=0, CPHA=1)
SPI_MODE_2  (CPOL=1, CPHA=0)
SPI_MODE_3  (CPOL=1, CPHA=1)
```

其他模式位：`SPI_CS_HIGH`（片选高有效）、`SPI_LSB_FIRST`（先传低位）、`SPI_3WIRE`（单线双向）、`SPI_LOOP`（回环测试）、`SPI_NO_CS`（无片选）、`SPI_TX_DUAL/QUAD`/`SPI_RX_DUAL/QUAD`（双/四线模式）。

### API 函数

| 函数 | 作用 |
|------|------|
| `spi_alloc_master()` / `devm_spi_alloc_master()` | 分配控制器 |
| `spi_register_controller()` / `devm_spi_register_controller()` | 注册控制器 |
| `spi_register_driver()` / `spi_unregister_driver()` | 注册/注销驱动 |
| `spi_message_init()` | 初始化消息 |
| `spi_message_add_tail()` | 向消息添加传输 |
| `spi_sync()` | 同步传输 |
| `spi_async()` | 异步传输 |
| `spi_write()` / `spi_read()` | 同步写/读（封装 spi_sync） |
| `spi_write_then_read()` | 先写后读 |
| `spi_setup()` | 设置控制器参数（时钟/极性/片选） |

### 设备树配置

控制器节点属性：

| 属性 | 说明 |
|------|------|
| `#address-cells = <1>` | 子节点 reg 长度为 1（片选号） |
| `#size-cells = <0>` | SPI 寻址不需要长度 |
| `cs-gpios` | GPIO 模拟片选列表（硬件 CS 用 0 占位） |
| `num-cs` | 最大片选数量 |

外设节点属性：

| 属性 | 说明 |
|------|------|
| `reg` | 片选编号（对应 cs-gpios 索引） |
| `spi-max-frequency` | 最大 SCLK 频率（Hz） |
| `spi-cpol` | 时钟空闲高电平 |
| `spi-cpha` | 第二跳变沿采样 |
| `spi-cs-high` | 片选高电平有效 |
| `spi-lsb-first` | 先传低位 |
| `spi-tx-bus-width` / `spi-rx-bus-width` | 双/四线模式数据线宽度 |

### 设备树示例

```
&spi0 {
    status = "okay";
    cs-gpios = <0>, <0>,
               <&gpio1 10 GPIO_ACTIVE_LOW>,
               <&gpio1 11 GPIO_ACTIVE_LOW>;
    num-cs = <4>;

    device@0 {
        compatible = "rohm,dh2228fv";
        reg = <0>;                  // 硬件 CS0
        spi-max-frequency = <10000000>;
    };
    device@2 {
        compatible = "rohm,dh2228fv";
        reg = <2>;                  // GPIO 模拟片选
        spi-max-frequency = <10000000>;
    };
};
```

### 与 YuchenOS 的关联

| SPI 知识点 | 项目融入 | 说明 |
|-----------|---------|------|
| 控制器/设备分离模型 | `core/hardware.py` 磁盘探测 | 同样的「控制器→设备」分层抽象 |
| spi_setup 配置校验 | `core/install.py` build_plan | 安装前校验硬件参数（类似 SPI mode/频率校验） |
| 设备树 reg 匹配 | `core/peripheral.py` VID:PID 匹配 | 设备树 reg ↔ USB VID:PID 的匹配逻辑类比 |
| spi_message 队列 | `core/bootdiag.py` 启动诊断链 | 消息链表 ↔ 诊断步骤链表的结构类比 |
| cs_change 片选切换 | `core/partitioning.py` 分区操作切换 | 多步骤操作中的状态切换控制 |

---

## 14. Runtime PM 运行时电源管理（来源：一口吃懂硬件）

### 核心机制：引用计数

Runtime PM 的基本逻辑是：当设备不再使用时，自动关掉它的电源或时钟；当有请求到来时，再即时唤醒。

内核为每个设备维护一个**引用计数（Usage Count）**：

| 计数 | 状态 | 行为 |
|------|------|------|
| > 0 | Active（活跃） | 不能休眠 |
| = 0 | Idle（空闲） | 可以尝试进入低功耗模式 |

### 四种设备状态

| 状态 | 含义 |
|------|------|
| `RPM_ACTIVE` | 设备正常工作 |
| `RPM_SUSPENDING` | 正在进入低功耗 |
| `RPM_SUSPENDED` | 已关闭/低功耗 |
| `RPM_RESUMING` | 正在恢复到活跃 |

### 层级依赖（级联效应）

- **唤醒**：子设备（如 USB 鼠标）被唤醒 → 内核自动唤醒父设备（如 USB 控制器）
- **休眠**：所有子设备都进入 SUSPENDED → 父设备才被允许休眠

### dev_pm_ops 结构体

```c
struct dev_pm_ops {
    // 系统级休眠/恢复
    int (*suspend)(struct device *dev);
    int (*resume)(struct device *dev);
    // 冻结/解冻（用于 suspend-to-idle）
    int (*freeze)(struct device *dev);
    int (*thaw)(struct device *dev);
    // 运行时电源管理（重点）
    int (*runtime_suspend)(struct device *dev);  // 设备空闲并满足延迟条件
    int (*runtime_resume)(struct device *dev);   // 设备被重新访问
    int (*runtime_idle)(struct device *dev);     // 引用计数归零时询问驱动
    // ... suspend_late/resume_early/suspend_noirq 等细粒度回调
};
```

运行时电源管理主要关注三个回调：`runtime_suspend`、`runtime_resume`、`runtime_idle`。

### API 函数

| 函数 | 作用 |
|------|------|
| `pm_runtime_enable()` / `pm_runtime_disable()` | 使能/禁止 Runtime PM |
| `pm_runtime_set_active()` / `pm_runtime_set_suspended()` | 设置初始状态 |
| `pm_runtime_get_sync()` | 递增计数 + **同步**唤醒（阻塞直到 resume 完成） |
| `pm_runtime_resume_and_get()` | 安全包装版，唤醒失败自动处理计数平衡 |
| `pm_runtime_get()` | 递增计数 + **异步**唤醒（立即返回） |
| `pm_runtime_put()` | 计数减1，计数归零时异步触发 suspend |
| `pm_runtime_put_sync()` | 计数减1，同步等待 suspend 完成 |
| `pm_runtime_put_autosuspend()` | 减1后延迟休眠（配合 autosuspend 延迟） |
| `pm_runtime_use_autosuspend()` | 告知内核支持延迟自动休眠 |
| `pm_runtime_set_autosuspend_delay()` | 设置延迟时间（毫秒） |
| `pm_runtime_mark_last_busy()` | 更新"最后忙碌"时间戳 |
| `pm_runtime_active()` / `pm_runtime_suspended()` | 查询当前状态 |
| `pm_runtime_put_noidle()` | 仅减1，不触发 idle 检查 |

### 驱动 Demo

```c
/* 运行时休眠回调：关闭时钟/电源 */
static int my_runtime_suspend(struct device *dev) {
    pr_info("Runtime PM: entering low power\n");
    // clk_disable_unprepare(my_clk);
    // regulator_disable(my_reg);
    return 0;
}

/* 运行时唤醒回调：开启时钟/电源 */
static int my_runtime_resume(struct device *dev) {
    pr_info("Runtime PM: waking up\n");
    // clk_prepare_enable(my_clk);
    // regulator_enable(my_reg);
    return 0;
}

/* 电源管理操作集 */
static const struct dev_pm_ops my_pm_ops = {
    SET_RUNTIME_PM_OPS(my_runtime_suspend, my_runtime_resume, NULL)
};

/* Probe：初始化 autosuspend */
static int my_probe(struct platform_device *pdev) {
    struct device *dev = &pdev->dev;
    pm_runtime_set_autosuspend_delay(dev, 2000);  // 2 秒延迟
    pm_runtime_use_autosuspend(dev);
    pm_runtime_set_active(dev);
    pm_runtime_enable(dev);
    return 0;
}

/* Read 操作：唤醒→工作→释放 */
static ssize_t my_read(struct file *filp, char __user *buf,
                       size_t count, loff_t *pos) {
    struct device *dev = filp->private_data;
    int ret = pm_runtime_resume_and_get(dev);  // 同步唤醒
    if (ret < 0) return ret;
    do_hardware_work(dev);
    pm_runtime_put_autosuspend(dev);  // 延迟休眠
    return 0;
}
```

### 关键设计模式

| 模式 | 说明 | 注意事项 |
|------|------|---------|
| `get_sync` vs `get` | 同步阻塞唤醒 vs 异步立即返回 | 同步适合必须等就绪的场景；异步适合不阻塞调用方 |
| `put_autosuspend` | 延迟休眠而非立即休眠 | 避免频繁唤醒/休眠抖动（短间隔访问） |
| `resume_and_get` | 安全包装 | 唤醒失败自动回滚计数，无需手动清理 |
| `runtime_idle` 回调 | 驱动自行决定是否休眠 | 可在此处检查更多条件（如 DMA 传输未完成） |

### 常见坑

| 坑 | 表现 | 后果 |
|----|------|------|
| 忘记 `pm_runtime_enable` | 调用 get/put 无效 | Runtime PM 不工作，设备常开 |
| probe 中不设 autosuspend 延迟 | 设备立即休眠 | 首次访问延迟高 |
| 用 `get` 但不 `put` | 引用计数泄漏 | 设备永不休眠 |
| 中断上下文调用 `get_sync` | 阻塞睡眠 | 中断中睡眠 → panic |
| 忽略层级依赖 | 父设备先休眠 | 子设备访问失败 |

### 与 YuchenOS 的关联

| Runtime PM 知识点 | 项目融入 | 说明 |
|-----------------|---------|------|
| 引用计数模式 | `core/shirudo.py` 就绪度检查 | 类似「就绪度五档」的状态机管理 |
| 延迟休眠（autosuspend） | `core/auto_update.py` 清理策略 | 类似「延迟清理」而非立即清理 |
| get_sync/put 配对 | `core/install.py` lsm_preflight | 资源获取/释放必须配对，类似锁的获取/释放 |
| 层级依赖（父等待子） | `core/bootdiag.py` 启动诊断链 | 父阶段等待所有子阶段完成，级联效应相同 |
| runtime_idle 回调决策 | `core/irqdiag.py` 快照 delta | 条件判断后决定是否执行，类似中断诊断的两次快照判定 |
| autosuspend 延迟防抖 | `core/software_sync.py` 冲突检测 | 避免频繁触发，延迟窗口内合并操作 |

---

## 15. CMA 连续内存分配器（来源：一口吃懂硬件）

### 为什么需要 CMA

许多硬件设备（摄像头、GPU、视频解码器）没有 IOMMU，要求**物理地址连续**的大块内存来存放图像/视频流。

| 方案 | 问题 |
|------|------|
| 启动时预留固定内存 | 设备不工作时内存浪费 |
| 运行后动态申请 | 内存碎片化 → 大块连续内存申请不到 |

**CMA 的核心思想：平时借给系统用，关键时刻归还给硬件。**

### 核心原理

提前划出一块可供连续分配的物理内存区域：
- **平时**：允许内核将空闲页用于可迁移的普通内存分配
- **关键时刻**：迁移这些页面，腾出连续空间给硬件

### 三种配置方式

#### 1. 内核启动参数

```
cma=256M              # 默认 CMA 区域 256MB
cma=256M@0x40000000   # 指定起始地址（受物理布局限制）
```

#### 2. 设备树配置（ARM SoC 常见）

```
/ {
    reserved-memory {
        #address-cells = <2>;
        #size-cells = <2>;
        ranges;
        linux_cma: linux-cma {
            compatible = "shared-dma-pool";   // 共享保留内存池
            reusable;                          // 允许重复利用
            size = <0x00x10000000>;           // 256 MiB
            alignment = <0x00x2000>;
            linux,cma-default;                // 指定为默认 CMA 区域
        };
    };
};
```

#### 3. 内核配置

```bash
grep -E 'CONFIG_CMA=|CONFIG_DMA_CMA=|CONFIG_CMA_SIZE' /boot/config-$(uname -r)
```

| 选项 | 作用 |
|------|------|
| `CONFIG_CMA` | 启用 CMA 基础支持 |
| `CONFIG_DMA_CMA` | 启用 DMA 连续内存分配 |
| `CONFIG_CMA_SIZE_MBYTES` | 默认 CMA 区域大小 |

### 驱动 Demo

设备树：64MB CMA 区域

```
/ {
    reserved-memory {
        #address-cells = <2>;
        #size-cells = <2>;
        ranges;
        demo_cma: cma-demo {
            compatible = "shared-dma-pool";
            reusable;
            size = <0x00x04000000>;       // 64 MB
            alignment = <0x00x00400000>;  // 4 MB 对齐
        };
    };
    cma_demo {
        compatible = "demo,cma-test";
        memory-region = <&demo_cma>;     // 关联 CMA 区域
        dma-coherent;
        status = "okay";
    };
};
```

驱动核心流程：

```c
/* 1. 设置 DMA 寻址能力 */
dma_set_mask_and_coherent(dev, DMA_BIT_MASK(32));

/* 2. 关联设备树中的 reserved-memory */
of_reserved_mem_device_init(dev);

/* 3. 申请 4MB DMA 一致性内存 */
cpu_addr = dma_alloc_coherent(dev, size, &dma_handle, GFP_KERNEL);

/* 4. CPU 写入测试数据 */
buffer = cpu_addr;
for (i = 0; i < 16; i++)
    buffer[i] = 0x12340000 + i;

/* 5. 验证 + 释放 */
dma_free_coherent(dev, size, cpu_addr, dma_handle);
of_reserved_mem_device_release(dev);
```

### 关键 API

| 函数 | 作用 |
|------|------|
| `dma_alloc_coherent()` | 分配 DMA 一致性内存（CPU 虚拟地址 + DMA 物理地址） |
| `dma_free_coherent()` | 释放 DMA 一致性内存 |
| `dma_set_mask_and_coherent()` | 设置设备 DMA 寻址位宽 |
| `of_reserved_mem_device_init()` | 关联设备树 reserved-memory 节点 |
| `of_reserved_mem_device_release()` | 解除关联 |

### 常见坑

| 坑 | 表现 | 后果 |
|----|------|------|
| CMA 区域太小 | 大块 DMA 分配失败 | 摄像头/GPU 无法工作 |
| 设备树缺 `memory-region` | 驱动走不到 CMA | 回退到 Buddy 分配，大块申请失败 |
| 忘记 `dma_free_coherent` | 内存泄漏 | CMA 区域耗尽 |
| `dma_set_mask` 与硬件不匹配 | 地址截断 | DMA 传输数据损坏 |
| CMA 区域碎片化严重 | 分配延迟高 | 实时性差的设备卡顿 |

### 与 YuchenOS 的关联

| CMA 知识点 | 项目融入 | 说明 |
|-----------|---------|------|
| 连续内存需求 vs 碎片化 | `core/bootdiag.py` 健康度判定 | 类似「系统引导需要连续资源但碎片化」的诊断逻辑 |
| 预留 vs 动态分配权衡 | `core/auto_update.py` 清理策略 | 类似「预留固定空间 vs 动态回收」的资源管理 |
| dma_alloc_coherent 配对释放 | `core/install.py` lsm_preflight | 资源获取/释放必须配对，与锁的获取/释放同理 |
| CMA 区域大小配置 | `core/software_sync.py` 关键包识别 | 类似「关键包预留 vs 普通包动态」的资源分级 |
| 设备树 memory-region 关联 | `core/peripheral.py` VID:PID 匹配 | 设备树属性绑定 ↔ USB 设备匹配的逻辑类比 |
