# 「Linux（网络）」专辑知识归类（CodeYP2019 + 一口吃懂硬件）

> 来源：微信专辑「Linux（网络）」（CodeYP2019，14 讲）+ 微信公众号「一口吃懂硬件」「杨永达 / 嵌入式软件开发交流」系列文章
> 提取日期：2026-12-03
> 归类原则：只保存与 YuchenOS 安装器/诊断模块直接相关的知识点
> 注意：CodeYP2019 专辑 API 分页 broken（offset 无效），只拿到前 10 讲标题，第 11-14 讲需微信客户端查看

---

## 总目录（按主题聚类，44 节）

### A. 网络基础与重连（1、2、12）

| 节 | 主题 |
|----|------|
| 一 | 网络基础概念：Socket API、字节序、TCP/UDP（CodeYP2019 第 1 讲） |
| 二 | 与 network.py 的关联 |
| 十二 | 断线重连：指数退避+抖动、四支柱、心跳保活 |

### B. 启动与设备可靠性（3、4）

| 节 | 主题 |
|----|------|
| 三 | MCU 启动过程全解析（类比 Linux boot stages） |
| 四 | MCU 反复重启：6 种复位源、看门狗真死 vs 误伤 |

### C. 内存体系（5、6、11、15、22、35）

| 节 | 主题 |
|----|------|
| 五 | 内存越界定位：地址→根因矩阵、addr2line/ASan |
| 六 | 栈溢出排查：最坏峰值、魔术字、高水位 |
| 十一 | 内存剩余却申请失败：碎片 vs 泄漏 |
| 十五 | CMA 连续内存分配器：DMA 连续内存、三种配置 |
| 二十二 | 内核内存分配函数对比：kmalloc/vmalloc/alloc_pages/dma_alloc_coherent |
| 三十五 | /proc/meminfo 分析：MemAvailable、LRU 分级、SwapCached 抖动 |

### D. 状态机与故障工程（7、8、9、10）

| 节 | 主题 |
|----|------|
| 七 | 状态机设计：四要素、Moore/Mealy、表驱动、六步法 |
| 八 | 故障码系统：三种方案、L1/L2/L3 分级、五原则 |
| 九 | 设备自恢复：4 级恢复阶梯、S0→S4 降级、看门狗双陷阱 |
| 十 | Heisenbug：printf 四条影响通道、E1→E5 实验法 |

### E. 通信协议族（13、18、27、41、42、43）

| 节 | 主题 |
|----|------|
| 十三 | SPI 子系统架构（三层、五结构体、API、设备树） |
| 十八 | SPI 总线协议（CPOL/CPHA 四模式、边发边收） |
| 二十七 | I2C 总线协议（开漏、START/STOP、伪写技巧） |
| 四十一 | USB 基础（二）：拓扑、四种传输方式、四层组织 |
| 四十二 | USB 基础（三）：枚举九步、OTG、UTMI/ULPI |
| 四十三 | USB 驱动框架（一）：主机侧/设备侧、描述符结构体 |

### F. 驱动实战（25、26、28、34）

| 节 | 主题 |
|----|------|
| 二十五 | RTC 子系统框架（三层、rtc_class_ops、AIE/UIE/PIE） |
| 二十六 | RTC 驱动实战 PCF8563（probe 五步、BCD 转换、中断闭环） |
| 二十八 | I2C 控制器驱动 RK3399（probe 五步、中断状态机） |
| 三十四 | Camera 驱动 OV13850（I2C+V4L2、config 回调集） |

### G. 寄存器与硬件访问（16、17、20、36）

| 节 | 主题 |
|----|------|
| 十六 | 内核位操作宏：BIT/GENMASK/FIELD_GET/FIELD_PREP |
| 十七 | Regmap 寄存器映射 API（统一总线抽象、缓存、锁） |
| 二十 | Syscon 共享寄存器框架（公共寄存器、regmap_lookup） |
| 三十六 | I/O 内存与 MMIO（统一编址、四步访问、读写屏障） |

### H. 并发与数据结构（21、31、32）

| 节 | 主题 |
|----|------|
| 二十一 | KFIFO 无锁环形缓冲区（单生产者单消费者、2 的幂） |
| 三十一 | 并发与竞争：七种手段、中断上下文只能用自旋锁 |
| 三十二 | 内核链表：双向循环、safe 遍历防野指针 |

### I. 资源管理与电源（14、19、24、33）

| 节 | 主题 |
|----|------|
| 十四 | Runtime PM：引用计数、四状态、层级依赖、autosuspend |
| 十九 | 延迟函数选择：原子上下文忙等待 vs 进程上下文睡眠 |
| 二十四 | platform_set_drvdata：弃全局变量、多实例隔离 |
| 三十三 | devres 设备资源管理：devm_* 家族、消灭 goto 错误链 |

### J. 文件系统与落盘（29、30、37、38）

| 节 | 主题 |
|----|------|
| 二十九 | debugfs 调试文件系统（调试专用、create_u32 绑变量） |
| 三十 | sysfs 设备属性模型（kobject、show/store、DEVICE_ATTR 宏） |
| 三十七 | VFS 四大对象：super_block/inode/dentry/file |
| 三十八 | 文件落盘：sync/fsync/fdatasync、O_SYNC/O_DSYNC |

### K. 定时器（39、40）

| 节 | 主题 |
|----|------|
| 三十九 | 内核定时器：jiffies/timer_list（5ms 精度天花板） |
| 四十 | 高精度定时器 hrtimer（纳秒级、三种时钟源、REL/ABS） |

### 配对阅读指引

| 配对 | 关系 |
|------|------|
| 13 ↔ 18 | SPI 子系统框架 ↔ SPI 协议本身（先协议后框架，或先框架后协议） |
| 25 ↔ 26 | RTC 框架 ↔ RTC 实战（框架讲抽象，26 讲 I2C+RTC 组合落地） |
| 27 ↔ 28 | I2C 协议 ↔ I2C 控制器驱动（协议讲时序，28 讲状态机落地） |
| 39 ↔ 40 | 普通定时器 ↔ 高精度定时器（精度天花板对比） |
| 41 ↔ 42 ↔ 43 | USB 基础三部曲 → 驱动框架（递进） |
| 17 ↔ 20 | Regmap ↔ Syscon（Syscon 内部就是通过 regmap 操作寄存器） |
| 29 ↔ 30 | debugfs ↔ sysfs（调试后门 vs 正式接口，定位互补） |
| 5 ↔ 6 ↔ 11 | 内存三连：越界 → 栈溢出 → 申请失败（内存故障排查三部曲） |
| 22 ↔ 15 ↔ 35 | 内存三连：分配函数 ↔ CMA ↔ meminfo（内存体系全景） |
| 7 ↔ 9 | 状态机设计 ↔ 自恢复 FSM（设计方法论 ↔ 应用实例） |

---

## CodeYP2019 专辑原始清单（溯源用，11-14 讲未获取）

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

---

## 16. 内核位操作宏（来源：一口吃懂硬件）

操作寄存器时不要手写 `1 << n`，内核已提供标准宏（`<linux/bitfield.h>`、`<linux/bitops.h>`）。

### BIT — 单bit置1

```c
#define BIT(nr)  (UL(1) << (nr))
```

| 表达式 | 二进制结果 |
|--------|-----------|
| `BIT(0)` | 0000 0001 |
| `BIT(3)` | 0000 1000 |
| `BIT(7)` | 1000 0000 |

```c
#define CTRL_ENABLE  BIT(0)
#define CTRL_RESET   BIT(1)
#define CTRL_IRQ_EN  BIT(5)

reg |= CTRL_ENABLE;      // 置位
reg &= ~CTRL_RESET;      // 清位

// 判断标志位
if (flags & FLAG_ERROR) { ... }
```

### GENMASK — 连续多位置1

```c
GENMASK(7, 4)   // 位号 76543210 → 11110000 (0xF0)
```

### FIELD_GET — 从寄存器提取字段（自动右移）

```c
// 手写版：val = (reg & MY_FIELD_MASK) >> MY_FIELD_SHIFT;
// 宏版：无需关心 shift
u32 current_speed = FIELD_GET(REG_CONTROL_SPEED_MASK, reg_val);
```

### FIELD_PREP — 向寄存器写入字段（自动左移）

```c
// 手写版：reg |= (val << MY_FIELD_SHIFT) & MY_FIELD_MASK;
// 宏版：自动左移并掩码
reg_val |= FIELD_PREP(REG_CONTROL_SPEED_MASK, new_speed);
```

### 完整示例

```c
#define REG_CONTROL_SPEED_MASK  GENMASK(7, 4)   // 定义位 [7:4]

void update_speed(void __iomem *reg_addr, u32 new_speed) {
    u32 reg_val = readl(reg_addr);
    u32 current_speed = FIELD_GET(REG_CONTROL_SPEED_MASK, reg_val);
    reg_val &= ~REG_CONTROL_SPEED_MASK;                       // 清除旧位
    reg_val |= FIELD_PREP(REG_CONTROL_SPEED_MASK, new_speed); // 填入新位
    writel(reg_val, reg_addr);
}
```

### 与 YuchenOS 的关联

| 位操作知识点 | 项目融入 | 说明 |
|-------------|---------|------|
| 置位/清位标准写法 | `core/bootdiag.py` 日志解析 | 类似从日志行中提取位标志字段的掩码操作 |
| FIELD_GET 自动移位 | `core/payloadcheck.py` superblock 解析 | struct 偏移读取 ↔ 位域提取的「自动定位」思想相同 |
| GENMASK 连续位定义 | `core/vuln_guard.py` 版本判定 | 版本号位段定义 ↔ 连续位段掩码的定义方式 |
| 宏封装避免手算 shift | `core/irqdiag.py` 尾列解析 | 把易错的手工偏移收敛到单一宏，降低出错面 |

---

## 17. Regmap 寄存器映射 API（来源：一口吃懂硬件）

regmap 是 Linux 内核的**寄存器访问通用抽象层**：统一 I2C/SPI/MMIO 等不同总线的寄存器读写，内置缓存与锁。

### 为什么需要 regmap

| 无 regmap | 有 regmap |
|-----------|-----------|
| I2C 驱动调 `i2c_transfer`，SPI 驱动调 `spi_sync`，逻辑重复 | 统一 API `regmap_read/write`，与总线无关 |
| 频繁读硬件寄存器效率低 | 内存缓存副本，读取不走总线 |
| 手动处理并发锁 | 内置互斥锁/自旋锁 |

### 核心 API

| 函数 | 作用 |
|------|------|
| `regmap_read(map, reg, &val)` | 读寄存器 |
| `regmap_write(map, reg, val)` | 写寄存器 |
| `regmap_update_bits(map, reg, mask, val)` | **最常用**：Read-Modify-Write 改特定位 |
| `regmap_bulk_read(map, reg, val, count)` | 批量读 |
| `regcache_cache_bypass(map, enable)` | 绕过缓存直读（audio 等时序敏感场景） |

### struct regmap_config 关键字段

| 字段 | 作用 |
|------|------|
| `reg_bits` / `val_bits` | 寄存器地址位宽 / 值位宽 |
| `reg_stride` | 地址步长（0x0,0x4,0x8... 时为 4） |
| `volatile_reg()` | 值随硬件自动变的寄存器（状态位/FIFO），不缓存 |
| `precious_reg()` | 读取有副作用（读后清零），debugfs 跳过 |
| `cache_type` | `REGCACHE_RBTREE`（红黑树）/ `REGCACHE_FLAT`（数组） |
| `read_flag_mask` / `write_flag_mask` | SPI 设备地址最高位 flag 自动处理 |
| `fast_io` | MMIO 快总线改用自旋锁 |
| `reg_defaults` | 寄存器复位默认值 |
| `disable_locking` | 上层已有锁保护时减少开销 |

### 初始化

```c
data->regmap = devm_regmap_init_i2c(client, &my_regmap_config);  // I2C
data->regmap = devm_regmap_init_spi(dev, &config);               // SPI
data->regmap = devm_regmap_init_mmio(dev, regs, &config);        // MMIO
```

### 驱动 Demo要点

```c
static bool my_sensor_volatile_reg(struct device *dev, unsigned int reg) {
    switch (reg) {
    case MY_SENSOR_REG_ID:      // ID 随硬件变 → volatile 不缓存
    case MY_SENSOR_REG_DATA:    // 数据寄存器 → volatile
        return true;
    default:
        return false;
    }
}

static const struct regmap_config my_regmap_config = {
    .name = "my_sensor_regmap",
    .reg_bits = 8, .val_bits = 8,
    .max_register = 0x02,
    .cache_type = REGCACHE_RBTREE,
    .volatile_reg = my_sensor_volatile_reg,
};

// probe 中
data->regmap = devm_regmap_init_i2c(client, &my_regmap_config);
regmap_read(data->regmap, MY_SENSOR_REG_ID, &val);
regmap_update_bits(data->regmap, MY_SENSOR_REG_CTRL, 0x01, 0x01);  // 只改第0位
```

### 常见坑

| 坑 | 表现 | 后果 |
|----|------|------|
| volatile 寄存器设了缓存 | 读到旧值 | 状态位永远"正常" |
| precious 寄存器没标记 | debugfs 读取触发副作用 | 读后清零的寄存器被读坏 |
| 休眠唤醒后不同步缓存 | regcache_sync 缺失 | 寄存器状态与实际不符 |
| 缓存 bypass 忘恢复 | 后续读都不走缓存 | 性能退化 |

### 与 YuchenOS 的关联

| Regmap 知识点 | 项目融入 | 说明 |
|--------------|---------|------|
| 统一抽象层屏蔽底层差异 | `core/network.py` mirror 探测 | MediaSource 枚举统一不同来源（本地/远程）的访问接口 |
| volatile/precious 分级 | `core/bootdiag.py` 日志行分类 | 「随硬件变」vs「读取有副作用」的字段分级思想相同 |
| 内置锁保证原子性 | `core/partitioning.py` execute 护栏 | 并发访问保护由框架层统一处理 |
| 缓存 + 一键同步恢复 | `core/auto_update.py` 清理后重建状态 | 状态副本 + 恢复同步的模式相同 |
| Read-Modify-Write 改特定位 | `core/shirudo.py` 就绪度位检查 | 掩码修改特定位而不影响其他位 |

---

## 18. SPI 总线协议（来源：一口吃懂硬件）

> 补充第 13 节：13 节讲内核 SPI 子系统框架，本节讲协议本身。

### 四根信号线

| 信号 | 方向 | 说明 |
|------|------|------|
| MOSI | Master → Slave | 主出从入 |
| MISO | Master ← Slave | 主入从出 |
| SCLK | Master 产生 | 时钟 |
| SS/CS | Master 控制 | 片选 |

### CPOL / CPHA 时序

- **CPOL（时钟极性）**：时钟空闲时的电平（0=低，1=高）
- **CPHA（时钟相位）**：在时钟第几个边沿采样（0=第一个边沿，1=第二个边沿）

| 模式 | CPOL | CPHA | 空闲电平 | 采样边沿 |
|------|------|------|---------|---------|
| 模式0 | 0 | 0 | 低 | 第一个边沿（上升沿） |
| 模式1 | 0 | 1 | 低 | 第二个边沿（下降沿） |
| 模式2 | 1 | 0 | 高 | 第一个边沿（下降沿） |
| 模式3 | 1 | 1 | 高 | 第二个边沿（上升沿） |

**注意：** CPHA=0 是"前边沿"、CPHA=1 是"后边沿"，但具体上升/下降沿由 CPOL 决定，不能脱离 CPOL 说"CPHA=0 就是上升沿"。

### 通信机制：边发边收

主机和从机各有一个移位寄存器，每来一个 SCLK：
- 主机发 1 bit（MOSI）
- 从机发 1 bit（MISO）
- 双方同时各收 1 bit

**严格"边发边收"**——从机没准备好时返回的是垃圾数据。读取寄存器的经典时序：

```
MOSI:  [寄存器地址] [dummy]
MISO:  [无效/垃圾]  [数据]
```

第一个字节主机发地址、从机还没准备好返回垃圾；第二个字节主机发 dummy、从机返回寄存器值。

### 与 YuchenOS 的关联

| SPI 协议知识点 | 项目融入 | 说明 |
|--------------|---------|------|
| 从机"未就绪返回垃圾" | `core/payloadcheck.py` 载荷校验 | 首次读取可能是无效数据，需 dummy 周期对齐 |
| 模式由 CPOL+CPHA 共同决定 | `core/bootdiag.py` 健康度判定 | 单一参数不能脱离上下文判定，需组合判定 |
| 移位寄存器逐 bit 同步 | `core/irqdiag.py` 快照 delta | 逐拍推进的采样机制 ↔ 两次快照逐步比对 |
| 片选独占总线 | `core/partitioning.py` 总线锁 | CS 拉低即独占，类似 io_mutex 互斥 |

---

## 19. 延迟函数选择：原子上下文 vs 进程上下文（来源：一口吃懂硬件）

选错延迟函数会导致性能下降甚至崩溃，**最关键的区分点是能否睡眠**。

### 两条铁律

| 上下文 | 能否睡眠 | 必须用 |
|--------|---------|--------|
| **原子上下文**（ISR、自旋锁内、softirq） | 禁止 | 忙等待（Busy-waiting）：`udelay`/`mdelay`/`ndelay`，消耗 CPU 循环计时，不让出 CPU |
| **进程上下文**（内核线程、read/write、无锁） | 允许 | 睡眠延迟：`msleep`/`ssleep`/`usleep_range`，CPU 可去做别的事 |

### usleep_range 的区间设计

```c
usleep_range(unsigned long min, unsigned long max)
```

内核保证至少延迟 min，但可能在 min~max 之间任意时刻唤醒。**区间设计是为了优化 CPU 效率，减少不必要的中断**——硬件等待时间本来就有 ±抖动，与其精确睡眠再被唤醒，不如给一个区间让内核合并中断。

### 选择原则

- 原子上下文：忙等待（短延时，CPU 空转代价可接受）
- 进程上下文：优先睡眠（让出 CPU）
- 硬件手册给的等待时间本身有抖动：`usleep_range(min, max)` 优于精确 `usleep`

### 与 YuchenOS 的关联

| 延迟知识点 | 项目融入 | 说明 |
|-----------|---------|------|
| 原子/进程上下文区分 | `core/bootdiag.py` 诊断规则 | 不同执行上下文的约束不同，诊断规则也要区分 |
| 忙等待 vs 睡眠 | `core/install.py` 执行等待 | 安装流程（进程上下文）可用睡眠等待，UI 线程不可阻塞 |
| 区间睡眠合并中断 | `core/auto_update.py` 清理节奏 | 区间化调度 ↔ 批量合并清理的思想相同 |
| 上下文约束是第一判据 | `core/shirudo.py` 就绪检查 | 执行环境决定可用手段，约束先于实现 |

---

## 20. Syscon 系统控制器共享寄存器（来源：一口吃懂硬件）

### 为什么需要 syscon

SoC 里有一堆"杂碎"寄存器不属于任何特定控制器：
- 引脚复用选择（Muxing）
- 时钟源选择/分频
- 电源域开关
- 某些 IP 核的复位位

**痛点：** 散落在各驱动里会导致 `ioremap` 冲突、代码混乱难维护。

### syscon 的解法

把这些公共寄存器抽象为单一共享对象，**与 Regmap 配合**：
- 设备树定义节点，compatible 带 `"syscon"`
- regmap 负责锁、原子性、缓存，保障多驱动并发安全
- 驱动通过 API 获取 syscon 指针后直接读写

### 设备树定义与引用

```
sysctrl: system-controller@10000000 {
    compatible = "syscon", "simple-mfd";
    reg = <0x10000000 0x1000>;
};

my_device {
    syscon-ctrl = <&sysctrl>;   // 引用 sysctrl 节点
};
```

### API

```c
// 按 phandle 属性获取
struct regmap *map = syscon_regmap_lookup_by_phandle(dev->of_node, "syscon-ctrl");
// 按 compatible 获取
struct regmap *map = syscon_regmap_lookup_by_compatible("rockchip,rk3399-syscon");

regmap_update_bits(map, 0x04, 0x01, 0x01);   // 0x04 偏移处第 0 位置 1
```

### 常见坑

| 坑 | 表现 | 后果 |
|----|------|------|
| 直接 ioremap 公共寄存器 | 多个驱动映射冲突 | 寄存器操作互相踩踏 |
| 驱动忘记引用 syscon 节点 | 拿不到 map | 配置引脚/时钟失败 |
| 多个驱动并发写同一 syscon 寄存器 | 无 regmap 锁保护 | 竞态导致配置错乱 |

### 与 YuchenOS 的关联

| Syscon 知识点 | 项目融入 | 说明 |
|--------------|---------|------|
| 公共资源单一入口 | `core/peripheral_db.py` 内置外设库 | 共享资源统一管理，避免散落重复 |
| 多消费者安全访问 | `core/hardware.py` 磁盘探测 | 多模块访问同一设备表需统一入口 |
| phandle 引用而非硬编码地址 | `core/network.py` mirror 配置 | 引用关系外置（配置），代码不硬编码 |
| regmap 锁保护并发 | `core/partitioning.py` execute 护栏复检 | 并发写共享状态必须框架级保护 |

---

## 21. KFIFO 无锁环形缓冲区（来源：一口吃懂硬件）

kfifo（`<linux/kfifo.h>`）是轻量级 FIFO 环形缓冲区，专为**单生产者-单消费者**场景设计，无锁实现。

### 核心数据结构

```c
struct __kfifo {
    unsigned int in;      // 写入位置索引（累加值）
    unsigned int out;     // 读取位置索引（累加值）
    unsigned int mask;    // size - 1（位与运算取模）
    unsigned int esize;   // 每个元素大小
    void *data;           // 缓冲区指针
};
```

- 已用空间：`in - out`
- 剩余空间：`capacity - (in - out)`
- 写入定位：`in & mask`　读取定位：`out & mask`

### API

| 宏 | 作用 |
|----|------|
| `DEFINE_KFIFO(fifo, type, size)` | 编译时静态定义初始化 |
| `kfifo_init(fifo, buffer, size)` | 用外部 buffer 初始化 |
| `kfifo_alloc(fifo, size, gfp)` | 运行时动态分配 |
| `kfifo_free(fifo)` | 释放动态内存 |
| `kfifo_put(fifo, val)` / `kfifo_in(fifo, buf, n)` | 写入 |
| `kfifo_get(fifo, val)` / `kfifo_out(fifo, buf, n)` | 读取 |
| `kfifo_avail(fifo)` | 剩余空间 |
| `kfifo_is_full` / `kfifo_is_empty` | 满/空判断 |

### 源码要点

- **大小必须是 2 的幂**：`__kfifo_init` 中 `rounddown_pow_of_two` 降级；`__kfifo_alloc` 中 `roundup_pow_of_two` 升级——"索引回绕"技巧只在 2 的幂下成立
- **写入绕回**：先写末尾，不够回到开头（`kfifo_copy_in` 分两段 memcpy）
- **`smp_wmb()` 内存屏障**：递增索引前确保数据写入对消费者可见

### 与 YuchenOS 的关联

| KFIFO 知识点 | 项目融入 | 说明 |
|-------------|---------|------|
| 单生产者单消费者无锁 | `core/bootdiag.py` 诊断队列 | 诊断结果生产者/消费者分离的环形队列 |
| 2 的幂 + 位与取模 | `core/payloadcheck.py` 偏移计算 | 幂对齐的取模优化思想 |
| 环形绕回分段拷贝 | `core/irqdiag.py` 快照拼接 | 跨边界数据的分段处理逻辑 |
| 索引累加 + 掩码定位 | `core/kernel_sync.py` 版本链 | 累加序 + 掩码定位 ↔ 版本列表滚动 |
| 内存屏障保证可见性 | `core/auto_update.py` 清理顺序 | 操作顺序对下游可见性的保证 |

---

## 22. 内核内存分配函数对比（来源：一口吃懂硬件）

| 函数 | 物理地址 | 常用大小 | 中断上下文安全 | 特点 |
|------|---------|---------|--------------|------|
| `kmalloc` | **连续** | 小内存（<128KB） | 取决于 GFP 标志 | 基于 Slab/Slub，速度最快 |
| `kzalloc` | 连续 | 小内存 | 取决于 GFP 标志 | 同 kmalloc，**自动清零**（防信息泄露） |
| `vmalloc` | **不连续** | 大内存 | 否（睡眠） | 页表重映射离散页，有重映射开销 |
| `alloc_pages` | 连续 | 按页（2^order） | 取决于 GFP 标志 | Buddy System 底层页级分配器 |
| `dma_alloc_coherent` | 连续 | 按 DMA 需求 | 否 | DMA 专用，提供 CPU/DMA 一致性映射 |

### GFP 标志

| 标志 | 行为 | 使用场景 |
|------|------|---------|
| `GFP_KERNEL` | 可能睡眠等空闲页 | 进程上下文首选 |
| `GFP_ATOMIC` | 绝不睡眠 | 中断/自旋锁内 |

### 分配机制链

- `kmalloc` → Slab/Slub 内存池（避免小分配碎片）
- `vmalloc` → Buddy 多次申请单页 + 页表构建连续虚拟映射
- `alloc_pages` → 直接 Buddy System，order=2 分配 4 页
- `dma_alloc_coherent` → CMA 连续物理 + Cache 一致性映射

### 与 YuchenOS 的关联

| 内存分配知识点 | 项目融入 | 说明 |
|--------------|---------|------|
| 连续 vs 非连续的取舍 | `core/bootdiag.py` 资源诊断 | 大块连续难申请 ↔ 引导阶段连续资源需求 |
| GFP_KERNEL vs GFP_ATOMIC | `core/install.py` 执行上下文 | 睡眠/非睡眠选择 ↔ 安装流程上下文约束 |
| kzalloc 自动清零 | `core/auto_update.py` 状态初始化 | 清零防残留 ↔ 更新后状态重建 |
| CMA 平时借出关键时刻收回 | `core/software_sync.py` 关键包 | 资源分级借用/归还的调度思想 |
| 碎片化导致大块申请失败 | `core/vuln_guard.py` 版本判定 | 碎片累积效应 ↔ 旧版本累积风险判定 |

---

## 23. 内核日志打印函数（来源：一口吃懂硬件）

### 函数族选择

| 场景 | 首选 | 说明 |
|------|------|------|
| 通用内核代码 | `pr_info()` / `pr_err()` | printk 的便捷封装，自动带级别 |
| 有 `struct device` 的驱动 | `dev_info()` / `dev_err()` | 日志带设备名，区分多实例 |
| 特殊级别/底层调试 | `printk(KERN_xxx)` | 显式指定级别 |

### 8 级日志级别（数字越小优先级越高）

| 级别 | 宏 | 典型用途 |
|------|-----|---------|
| 0 | KERN_EMERG | 系统不可用 |
| 1 | KERN_ALERT | 必须立即处理 |
| 2 | KERN_CRIT | 严重硬件/内核异常 |
| 3 | KERN_ERR | 驱动初始化失败 |
| 4 | KERN_WARNING | 配置异常、用默认值 |
| 5 | KERN_NOTICE | 重要状态变化 |
| 6 | KERN_INFO | 设备初始化完成 |
| 7 | KERN_DEBUG | 寄存器值、流程跟踪 |

`printk(KERN_ERR "...")` ≡ `pr_err("...")`，推荐后者更简洁。

### 实用接口

| 接口 | 用途 |
|------|------|
| `pr_err_ratelimited()` / `dev_warn_ratelimited()` | 限频日志——中断/高频路径反复打印会拖垮实时性 |
| `pr_warn_once()` / `dev_err_once()` | 只打印一次——异常只需报告一次 |
| `dev_dbg()` + Dynamic Debug | 运行时按需开启调试，免重编译：`echo 'file my_sensor.c +p' > /proc/dynamic_debug/control` |

### 驱动示例

```c
dev_info(&client->dev, "probe start\n");
ret = i2c_smbus_read_byte_data(client, 0x00);
if (ret < 0) {
    dev_err(&client->dev, "failed to read chip ID: %d\n", ret);
    return ret;
}
dev_dbg(&client->dev, "chip ID = 0x%x\n", ret);
```

日志带设备标识（`sensor 2-001a:`），可区分不同总线/地址的实例。

### 与 YuchenOS 的关联

| 日志知识点 | 项目融入 | 说明 |
|-----------|---------|------|
| dev_* 带设备标识 | `core/bootdiag.py` 五档健康度 | 每条结论指回日志行号 + 设备标识 |
| 级别分级（数字越小越优先） | `core/bootdiag.py` hard/soft 告警 | 严重度分级 ↔ OOM_KILL 为 soft 告警的反误判设计 |
| ratelimited 防刷屏 | `core/irqdiag.py` 饱和判定 | 高频路径限频 ↔ 两次快照 delta 防误报 |
| once 只报一次 | `core/shirudo.py` 就绪度 | 同一结论不重复报告 |
| Dynamic Debug 运行时开关 | `core/lsmcheck.py` 检查 | 诊断深度按需调，免重编译 |

---

## 24. platform_set_drvdata 设备数据管理（来源：一口吃懂硬件）

### 为什么放弃全局变量

```c
static int xxx_probe(struct platform_device *pdev) {
    struct my_dev *my_dev = devm_kzalloc(&pdev->dev, sizeof(*my_dev), GFP_KERNEL);
    platform_set_drvdata(pdev, my_dev);       // 保存
}
int xxx_remove(struct platform_device *pdev) {
    struct my_dev *key_dev = platform_get_drvdata(pdev);  // 获取
}
```

| 全局变量的问题 | set_drvdata 的优势 |
|--------------|------------------|
| 多实例设备（两个 SPI 控制器/两个温度传感器）共用同一全局变量 → 数据混乱、竞态 | 每个设备实例独立结构体，天然隔离 |
| 逻辑依赖外部状态，模块化差 | 每个 platform_device 带"私有成员"，松散的面向对象 |
| 非标准做法 | LDDM 标准化 API，内核开发者一眼看懂 |

### 结论

**除非确信驱动永远只有一个实例且不支持热插拔，否则永远用 set_drvdata 绑定私有数据。** 每个总线都有类似函数（i2c 用 `i2c_set_clientdata`，platform 用 `platform_set_drvdata`）。

### 与 YuchenOS 的关联

| set_drvdata 知识点 | 项目融入 | 说明 |
|------------------|---------|------|
| 实例数据隔离防竞态 | `core/hardware.py` 磁盘实例 | 每块盘独立状态对象，不共享可变全局 |
| 私有数据随设备生命周期 | `core/wizard.py` 状态缓存 | 阶段状态绑定向导实例，remove 即清理 |
| 标准化 API 降低理解成本 | `core/partitioning.py` 计划对象 | 计划状态绑定执行上下文 |
| 热插拔支持 | `core/peripheral.py` 外设探测 | 设备增减时数据结构随生命周期管理 |

---

## 25. RTC 子系统框架（来源：一口吃懂硬件）

### 三层架构

| 层 | 职责 |
|----|------|
| RTC 设备驱动 | 与特定芯片通信，实现标准操作集（读/设时间、闹钟、周期中断） |
| RTC 核心 | 统一 API 给内核服务（系统时间同步）和用户空间，路由注册/注销 |
| RTC 类设备 | sysfs 节点（/sys/class/rtc/rtc0）+ 字符设备（/dev/rtc0） |

### 核心结构体

| 结构体 | 作用 |
|--------|------|
| `struct rtc_device` | 一个 RTC 设备：`ops`（操作集）、`ops_lock`（保护 ops）、`irq_lock`、`irq_queue`（阻塞 read 直到中断）、三种定时器（aie/uie/pie） |
| `struct rtc_class_ops` | 操作回调集：`read_time`/`set_time`/`read_alarm`/`set_alarm`/`alarm_irq_enable`/`ioctl`/`proc` |
| `struct rtc_time` | 时间字段：tm_sec/min/hour/mday/mon(0~11)/year(自1900)/wday(0=周日)/yday/isdst |
| `struct rtc_wkalrm` | 闹钟：enabled + pending + time |

### 三种中断模式

| 模式 | 含义 |
|------|------|
| AIE | Alarm Interrupt——单次定时闹钟中断 |
| UIE | Update Interrupt——每秒更新中断（部分硬件不支持，`uie_unsupported=1`） |
| PIE | Periodic Interrupt——周期定时中断（hrtimer 模拟） |

### API

| 函数 | 作用 |
|------|------|
| `devm_rtc_allocate_device(dev)` | 分配 RTC 设备 |
| `rtc_register_device(rtc)` | 注册到核心 |
| `devm_rtc_device_register(...)` | 分配+注册一步封装 |
| `rtc_update_irq(rtc, num, events)` | 上报中断事件（闹钟到期/周期/秒更新） |

### 与 YuchenOS 的关联

| RTC 知识点 | 项目融入 | 说明 |
|-----------|---------|------|
| 三层抽象（驱动/核心/类设备） | `core/wizard.py` 状态机分层 | 驱动/核心/UI 三层分离，各司其职 |
| ops 回调集统一接口 | `core/bootdiag.py` STAGE_RULES | 操作集注册 ↔ 阶段规则注册 |
| uie_unsupported 硬件能力声明 | `core/lsmcheck.py` 能力检查 | 硬件不支持时显式声明而非静默失败 |
| 中断上报解耦驱动与核心 | `core/irqdiag.py` 中断统计 | 上报机制解耦生产者与消费者 |
| range_min/range_max 边界声明 | `core/vuln_guard.py` 版本边界 | 有效区间声明 ↔ 修复版本边界 |

---

## 26. RTC 驱动实战：PCF8563（来源：一口吃懂硬件）

> 第 25 节讲框架，本节看真实驱动如何组合 I2C 子系统 + RTC 子系统。

### 装载注册

```c
static const struct i2c_device_id pcf8563_id[] = {
    { "pcf8563", 0 }, { "rtc8564", 0 }, { }
};
static const struct of_device_id pcf8563_of_match[] = {
    { .compatible = "nxp,pcf8563" },
    { .compatible = "epson,rtc8564" },
    { .compatible = "microcrystal,rv8564" }, { }
};
module_i2c_driver(pcf8563_driver);
```

### probe 五步

1. `i2c_check_functionality` 检查适配器能力
2. `devm_kzalloc` 分配设备结构体 + `i2c_set_clientdata` 保存
3. 清标志位关中断（写 ST2 寄存器）
4. `devm_rtc_allocate_device` + 设置 `ops`、`uie_unsupported=1`、时间范围 2000~2099
5. `devm_request_threaded_irq`（共享、低电平触发、oneshot 线程中断）+ `rtc_register_device`

### 时间设置：BCD 码转换

PCF8563 寄存器存 BCD 值，必须 `bin2bcd` 转换：

```c
buf[PCF8563_REG_SC] = bin2bcd(tm->tm_sec);
buf[PCF8563_REG_MN] = bin2bcd(tm->tm_min);
buf[PCF8563_REG_MO] = bin2bcd(tm->tm_mon + 1);   // month 1~12
buf[PCF8563_REG_YR] = bin2bcd(tm->tm_year - 100);
buf[PCF8563_REG_DW] = tm->tm_wday & 0x07;
pcf8563_write_block_data(client, PCF8563_REG_SC, 9 - PCF8563_REG_SC, buf + PCF8563_REG_SC);
```

### 闹钟不支持秒的处理

PCF8563 闹钟只有分钟精度，秒非零时向上取整到下一分钟：

```c
if (tm->time.tm_sec) {
    time64_t alarm_time = rtc_tm_to_time64(&tm->time);
    alarm_time += 60 - tm->time.tm_sec;      // 进到下一分钟
    rtc_time64_to_tm(alarm_time, &tm->time);
}
```

### 中断处理

```
硬件中断 → 读 ST2 判断 AF 标志 → rtc_update_irq 上报 → 清 AF + 重使能 AIE
```

### I2C 读写两消息模式

```c
struct i2c_msg msgs[] = {
    { .addr = client->addr, .len = 1, .buf = &reg },        // msg1: 发寄存器地址
    { .addr = client->addr, .flags = I2C_M_RD, .len = length, .buf = buf },  // msg2: 读值
};
i2c_transfer(client->adapter, msgs, 2);
```

写用 `i2c_master_send` 逐字节发（地址+值）。

### 与 YuchenOS 的关联

| PCF8563 实战知识点 | 项目融入 | 说明 |
|------------------|---------|------|
| probe 五步标准流程 | `core/install.py` lsm_preflight | 能力检查→分配→初始化→注册的标准顺序 |
| BCD/二进制格式转换 | `core/payloadcheck.py` struct 解析 | 硬件存储格式与逻辑格式必须显式转换 |
| 硬件精度限制显式补偿 | `core/bootdiag.py` DEGRADED 判定 | 闹钟无秒→取整补偿 ↔ 能力受限时的显式降级 |
| 中断标志读-判-清-重使能 | `core/irqdiag.py` 中断处理 | 中断处理的标准四步闭环 |
| 两消息 I2C 事务 | `core/network.py` chunk 下载 | 地址+数据分离的两段式事务 ↔ 协议头+载荷 |

---

## 27. I2C 总线协议（来源：一口吃懂硬件）

### 总线特征

I2C（Inter-Integrated Circuit）由 Philips（现 NXP）提出，用于主控与外设（EEPROM、传感器、RTC、GPIO 扩展芯片）之间的低速短距离通信。

| 信号线 | 说明 |
|--------|------|
| SCL | 时钟，由 Master 产生 |
| SDA | 数据，双向传输 |

两根线都是**开漏（Open-Drain）设计**，需要上拉电阻，保证"线与"逻辑——空闲时 SDA/SCL 均为高电平。

### 五种速率模式

| 模式 | 速率 |
|------|------|
| Standard | 100 kbps |
| Fast | 400 kbps |
| Fast-Plus | 1 Mbps |
| High-speed | 1.7~3.4 Mbps |
| Ultra-Fast | 5 Mbps（单向） |

地址支持 7 位和 10 位，目前 7 位为主流。

### 四种信号

| 信号 | 定义 |
|------|------|
| 起始 START | SCL 高电平时 SDA 由高→低跳变 |
| 停止 STOP | SCL 高电平时 SDA 由低→高跳变 |
| 应答 ACK | 第 9 个时钟 SDA 被从机拉低 |
| 非应答 NACK | 第 9 个时钟 SDA 保持高 |

**数据有效性铁律：** SCL 为高时 SDA 必须保持稳定（采样发生在此期间），只有 SCL 低电平时 SDA 才允许变化——起始/停止信号正是利用这一规则定义的。

### 写时序（7 步）

```
START → [Slave地址+写标志'0'] → ACK → [寄存器地址] → ACK → [写入值] → ACK → STOP
```

### 读时序（11 步，"伪写"技巧）

```
START → [Slave地址+写'0'] → ACK → [寄存器地址] → ACK
→ 重复 START（restart）
→ [Slave地址+读'1'] → ACK → [从机发数据] → Master NACK → STOP
```

**关键技巧：** 读寄存器必须先"伪写"（发写标志）告知寄存器地址，再 restart 切换读标志——这解释了第 26 节 PCF8563 驱动为什么要用两条 i2c_msg。

### 与 YuchenOS 的关联

| I2C 协议知识点 | 项目融入 | 说明 |
|--------------|---------|------|
| 开漏"线与"逻辑 | `core/bootdiag.py` 多源判定 | 多源汇聚的低电平优先 ↔ 多条件任一命中即触发 |
| SCL 高时 SDA 必须稳定 | `core/bootdiag.py` 日志行解析 | 采样窗口内数据不可变 ↔ 解析窗口内字段不漂移 |
| 伪写技巧（写地址再读） | `core/network.py` 两段式下载 | 先建立上下文再取数据 ↔ 先握手再传输 |
| ACK/NACK 应答机制 | `core/install.py` 校验回执 | 每步操作需应答确认，失败即中止 |
| 速率模式分级 | `core/software_sync.py` 关键包分级 | 按场景选档位 ↔ 按重要性选优先级 |

---

## 28. I2C 控制器驱动实战：RK3399（来源：一口吃懂硬件）

> 第 27 节讲协议，本节看控制器驱动如何把协议落到寄存器与状态机上。

### probe 五步

1. **初始化 `struct i2c_adapter`**：算法指针、重试次数（`adap.retries = 3`）、设备树节点
2. **映射寄存器**：`devm_platform_ioremap_resource(pdev, 0)`
3. **申请中断**：`devm_request_irq`（控制器编号用 `of_alias_get_id(np, "i2c")`）
4. **设置时钟**：`clk_prepare/clk_enable`（总线时钟 + 外设时钟）
5. **注册控制器**：`i2c_add_adapter(&i2c->adap)`

### i2c_algorithm 数据传输接口

```c
static const struct i2c_algorithm rk3x_i2c_algorithm = {
    .master_xfer       = rk3x_i2c_xfer,          // 中断驱动传输
    .master_xfer_atomic = rk3x_i2c_xfer_polling,  // 原子上下文轮询传输
    .functionality     = rk3x_i2c_func,           // 声明支持的能力
};
```

`functionality` 返回 `I2C_FUNC_I2C | I2C_FUNC_SMBUS_EMUL | I2C_FUNC_PROTOCOL_MANGLING`——**能力声明式设计**，上层据此决定可用操作。

### 传输主流程（中断模式）

```
spin_lock_irqsave → clk_enable
→ 循环每条 msg:
    rk3x_i2c_setup()   // 设置 slave_addr + reg_addr
    rk3x_i2c_start()   // 产生 Start 信号 → 触发 Start 中断
    wait_event_timeout  // 等传输完成（超时保护）
    → 超时: 强制 STOP + state=IDLE + 返回 -ETIMEDOUT
    → error: 直接返回
clk_disable → spin_unlock_irqrestore
```

### 中断处理 = 状态机

```
irq → switch (i2c->state):
    STATE_START → handle_start: 清中断标志 → 按 mode 分流
                  写: 使能 MBTF 中断 → state=WRITE → 填充发送缓冲
                  读: 使能 MBRF 中断 → state=READ  → 准备读取
    STATE_WRITE → handle_write: 全部传完 → stop；否则继续填充
    STATE_READ  → handle_read
    STATE_STOP  → handle_stop
```

**设计要点：**
- 每个中断处理函数先验证中断标志是否匹配当前状态，不匹配即 `unexpected irq` 告警并清理——**防御式状态机**
- `is_last_msg` 标记最后一条消息，决定是否发 STOP
- 轮询模式（原子上下文）用 `disable_irq` + 轮询等待，避开睡眠

### 与 YuchenOS 的关联

| I2C 控制器知识点 | 项目融入 | 说明 |
|----------------|---------|------|
| functionality 能力声明 | `core/bootdiag.py` 健康度五档 | 先声明能力再执行，上层据此路由 |
| 中断状态机（START/WRITE/READ/STOP） | `core/wizard.py` 10 阶段状态机 | 状态+事件+动作的转移表模式完全一致 |
| 防御式状态校验 | `core/bootdiag.py` 结论指回日志行号 | 状态不符即告警，不静默吞掉 |
| 超时强制 STOP 兜底 | `core/install.py` 执行超时处理 | 超时后强制复位状态，防卡死 |
| spin_lock_irqsave 保护 | `core/partitioning.py` execute 锁 | 中断安全的临界区保护 |
| 原子/中断双路径（xfer vs polling） | `core/irqdiag.py` 快照采集 | 同一操作的两条执行路径按需选择 |

---

## 29. debugfs 调试文件系统（来源：杨永达 / 嵌入式软件开发交流）

### 定位

debugfs 是内核**专用于调试**的虚拟文件系统，挂载在 `/sys/kernel/debug/`。与 procfs/sysfs 不同，它**不依赖严格的数据模型**，允许快速创建临时调试接口。

| 用途 | 说明 |
|------|------|
| 快速暴露调试信息 | 寄存器值、内核变量、统计信息 |
| 动态控制驱动行为 | 触发异常、切换调试模式 |

### 开启

```bash
# 内核配置
CONFIG_DEBUG_FS=y
# 挂载（默认可能未挂载）
mount -t debugfs none /sys/kernel/debug/
```

### API

| 函数 | 作用 |
|------|------|
| `debugfs_create_dir(name, parent)` | 创建目录 |
| `debugfs_create_file(name, mode, parent, data, fops)` | 创建文件（自定义 file_operations） |
| `debugfs_create_u8/u16/u32/u64(name, mode, parent, value)` | **直接读写整数**——最常用 |
| `debugfs_remove(dentry)` / `debugfs_remove_recursive` | 删除（宏别名相同） |

### 驱动示例

```c
static int my_value = 42;

static int __init debugfs_demo_init(void) {
    dir_entry = debugfs_create_dir("my_debugfs", NULL);
    file_hello = debugfs_create_file("hello", 0444, dir_entry, NULL, &hello_fops);
    file_value = debugfs_create_u32("value", 0666, dir_entry, (u32 *)&my_value);
    return 0;
}
```

测试：

```bash
cat /sys/kernel/debug/my_debugfs/hello     # 读文本
cat /sys/kernel/debug/my_debugfs/value     # 读整数 → 42
echo 100 > /sys/kernel/debug/my_debugfs/value  # 写整数
```

### 与 YuchenOS 的关联

| debugfs 知识点 | 项目融入 | 说明 |
|--------------|---------|------|
| 调试接口与正式接口分离 | `core/bootdiag.py` 诊断专用路径 | 诊断走独立通道，不污染正式数据流 |
| 直接绑定内存变量（u32） | `core/shirudo.py` 就绪度检查 | 变量与文件一一绑定，读写即变量 |
| 临时调试不依赖数据模型 | `core/irqdiag.py` 快照文件 | 诊断数据结构灵活，不要求严格 schema |
| 运行时挂载开关 | `core/lsmcheck.py` 检查开关 | 调试能力按需启用，不常驻 |

---

## 30. sysfs 与设备属性模型（来源：杨永达 / 嵌入式软件开发交流）

### 核心结构体链

```
kobject（设备内核对象）
  └─ kobj_type（定义行为：release/sysfs_ops/属性表）
       └─ attribute（属性文件：name/mode）
            └─ show/store 回调（sysfs_ops）
```

| 结构体 | 作用 |
|--------|------|
| `struct kobject` | 内核对象基类，sysfs 目录的载体 |
| `struct kobj_type` | release 回调 + sysfs_ops + 默认属性组 |
| `struct sysfs_ops` | `show()`（读）/ `store()`（写）回调集 |
| `struct attribute` | 属性名 + 权限 |
| `device_attribute` | 设备属性 = attribute + show/store 绑定设备 |

### 属性宏（变量名规则）

```c
DEVICE_ATTR_RW(name)   // 生成 dev_attr_name（读写）
DEVICE_ATTR_RO(name)   // 只读
DEVICE_ATTR_WO(name)   // 只写
// 同理 CLASS_ATTR_* / BUS_ATTR_* / DRIVER_ATTR_*
```

**变量命名规则：** `DEVICE_ATTR_RW(x)` 生成 `dev_attr_x`，调用接口时注意变量名。日常开发主要用**设备属性**，其他属性少用。

### API 三层

| 层 | 函数 |
|----|------|
| kobject | `kobject_init_and_add` / `kobject_create_and_add` / `kobject_put`（引用计数归零触发 release）/ `kobject_del` |
| kset | `kset_create_and_add` / `kset_unregister` |
| 属性文件 | `sysfs_create_file` / `sysfs_create_group` / `device_create_file`（按对象类型） |

### 测试

```bash
cat /sys/class/sysfs_simple/sysfs_simple/value          # 读
echo 42 > /sys/class/sysfs_simple/sysfs_simple/set_value  # 写
```

### 与 YuchenOS 的关联

| sysfs 知识点 | 项目融入 | 说明 |
|-------------|---------|------|
| show/store 读写回调 | `core/bootdiag.py` 结论输出 | 读=展示诊断结论，写=触发诊断动作 |
| 属性权限分级（RO/WO/RW） | `core/shirudo.py` 就绪度 | 只读暴露状态、可写触发操作 |
| kobject 引用计数 release | `core/auto_update.py` 清理器 | 计数归零自动释放 ↔ 生命周期自动清理 |
| 属性按对象类型分离 | `core/peripheral_db.py` 分类查询 | Device/Class/Bus/Driver 分层 ↔ 外设分类 |
| 设备属性为主流 | `core/hardware.py` 磁盘属性 | 设备级属性文件是 sysfs 的主战场 |

---

## 31. Linux 并发与竞争（来源：一口吃懂硬件）

### 并发来源

- 中断处理程序（可抢占当前执行）
- 多进程/线程同时系统调用
- 内核模块多接口被并发调用
- SMP 多核并行

### 七种处理手段对比

| 手段 | 能否睡眠 | 适用场景 | 关键约束 |
|------|---------|---------|---------|
| **中断屏蔽** `local_irq_disable` | — | 短临界区 | 屏蔽时间必须短，不能长时间不响应中断 |
| **原子操作** `atomic_t` | 不睡眠 | 计数器 | 保证整型操作排他性，绝不被打断 |
| **自旋锁** `spin_lock` | 不睡眠 | 短临界区 | 持锁期间禁止阻塞；递归获取即死锁；中断中须用 `_irqsave` 变体防中断重入死锁 |
| **读写锁** `rwlock` | 不睡眠 | 频繁读偶尔写 | 多读者并发，有写者时独占 |
| **信号量** `down/up` | 睡眠 | 进程上下文互斥 | 新内核不再推荐直接用作互斥 |
| **互斥锁** `mutex` | 睡眠 | 长临界区 | 驱动中最常用；允许临界区内阻塞 |
| **完成量** `wait_for_completion/complete_all` | 睡眠 | 线程间任务通知 | 一方休眠等通知，另一方完成任务后唤醒 |

### 选择铁律

1. **中断上下文只能用自旋锁**——信号量会睡眠，中断中睡眠即 panic
2. **自旋锁临界区必须小**（持锁不阻塞）；互斥锁适合临界区大的场景
3. **驱动中最常用互斥锁**

### 与 YuchenOS 的关联

| 并发知识点 | 项目融入 | 说明 |
|-----------|---------|------|
| 短临界区用自旋、长用互斥 | `core/partitioning.py` 锁策略 | 护栏复检（短）vs 分区执行（长）的锁选择 |
| 中断上下文禁睡眠 | `core/irqdiag.py` 采集路径 | 中断路径只能忙等/快返回，不能阻塞 |
| `_irqsave` 防中断重入死锁 | `core/bootdiag.py` 阶段互斥 | 嵌套场景保存/恢复中断状态 |
| 读写锁"频繁读偶尔写" | `core/peripheral_db.py` 查询缓存 | 读多写少的缓存场景 |
| 完成量任务通知 | `core/auto_update.py` 更新等待 | 更新完成通知等待方 |
| 原子计数防打断 | `core/kernel_sync.py` 版本计数 | 计数操作的排他性保证 |

---

## 32. Linux 内核链表（来源：一口吃懂硬件）

### 结构设计

```c
struct list_head {
    struct list_head *next, *prev;
};
```

**双向循环链表**：最后一个节点的 next 指向头节点，头节点的 prev 指向最后一个节点。`list_head` 是**通用节点**（"钩子"），嵌入自定义结构体即可组织成链表；链表头本身不携带数据。

### 初始化

```c
struct list_head my_list = LIST_HEAD_INIT(my_list);  // 直接初始化
// 或
struct list_head my_list;
INIT_LIST_HEAD(&my_list);
```

### 核心操作

| 操作 | 宏 | 说明 |
|------|-----|------|
| 头部插入 | `list_add(new, head)` | 插在 head 之后 |
| 尾部插入 | `list_add_tail(new, head)` | 插在 head 之前（循环链表视角） |
| 删除 | `list_del(node)` | 只摘链，**不释放内存**，需手动 kfree |
| 遍历 | `list_for_each_entry(pos, head, member)` | 普通遍历 |
| 安全遍历 | `list_for_each_entry_safe(pos, n, head, member)` | 遍历中删除安全 |
| 空判断 | `list_empty(head)` | — |
| 结构体取回 | `list_entry(ptr, type, member)` | 从 list_head 指针反查宿主结构体 |

### safe 版本的重要性

```c
list_for_each_entry_safe(pos, n, &my_list, list) {
    if (pos->data == 123) {
        list_del(&pos->list);   // 安全删除
        kfree(pos);
    }
}
```

普通遍历中删除当前节点后 `pos->next` 就是野指针；safe 版本用 `n` 提前保存下一个节点。**建议默认用 safe 版本**。

### 与 YuchenOS 的关联

| 链表知识点 | 项目融入 | 说明 |
|-----------|---------|------|
| 通用节点嵌入宿主结构 | `core/bootdiag.py` 诊断规则链表 | 规则节点嵌入宿主，链表与规则一体 |
| list_entry 反查宿主 | `core/hardware.py` 磁盘链表 | 从节点指针取回完整磁盘对象 |
| safe 遍历防野指针 | `core/auto_update.py` 清理遍历 | 清理列表时边遍历边删除必须 safe |
| 删除不释放内存 | `core/software_sync.py` 版本列表 | 摘链与释放分离，两阶段管理 |
| 循环链表头无数据 | `core/wizard.py` 阶段链表 | 头节点仅作锚点 |

---

## 33. devres 设备资源管理（来源：一口吃懂硬件）

### 问题背景

probe 中分配 irq/regulator/gpio 等资源，失败时要 goto 一长串错误标签逐个释放——**容易漏释放导致泄漏**。

### devres 解法

设备资源管理机制，类似**垃圾回收器**：资源在驱动的 probe/remove 时统一处理，分配后**无需关心释放**。

Linux 设备资源：Power、Clock、Memory、GPIO、IRQ、DMA、虚拟地址空间。

### devm 前缀 API 家族

| 资源类 | 代表 API |
|--------|---------|
| Clock | `devm_clk_get` / `devm_clk_put` |
| DMA | `dmam_alloc_coherent` / `dmam_pool_create` |
| GPIO | `devm_gpiod_get` / `devm_gpiod_put` |
| IRQ | `devm_request_irq` / `devm_free_irq` / `devm_request_threaded_irq` |
| Memory | `devm_kzalloc` / `devm_kfree` / `devm_kstrdup` |
| IO region | `devm_request_mem_region` / `devm_release_mem_region` |
| IOMAP | `devm_ioremap` / `devm_ioremap_resource` / `devm_iounmap` |
| Regulator | `devm_regulator_get` / `devm_regulator_put` |
| Pinctrl | `devm_pinctrl_get` / `devm_pinctrl_put` |
| PCI | `pcim_enable_device` / `pcim_iomap_regions` |

### 对比：新旧 probe

```c
// 旧式：goto 错误标签链（exit_put_clk → exit_kfree → exit_release → ...）
clk = clk_get(&pdev->dev, "csi_clk");
base = ioremap(res->start, resource_size(res));
// 失败路径要逐个逆序释放...

// devres：分配即注册，remove 时统一回收
clk = devm_clk_get(&pdev->dev, "csi_clk");
base = devm_ioremap(&pdev->dev, res->start, resource_size(res));
// probe 失败直接 return，释放交给框架
```

### 结论

除旧代码外大部分驱动都用 devres 接口——**代码更简洁、不易内存泄漏**。

### 与 YuchenOS 的关联

| devres 知识点 | 项目融入 | 说明 |
|-------------|---------|------|
| 分配即注册、remove 统一回收 | `core/auto_update.py` 清理器 | 资源生命周期框架化管理 |
| 消除 goto 错误标签链 | `core/install.py` 错误处理 | 线性流程替代逆序释放链 |
| 资源按类别分 API | `core/hardware.py` 资源分类 | 时钟/中断/内存分门别类管理 |
| 防泄漏的核心收益 | `core/partitioning.py` 分区回滚 | 失败路径资源不遗漏 |
| dmam 前缀 DMA 专用 | `core/payloadcheck.py` 载荷校验 | DMA 资源的独立管理族 |

---

## 34. Camera 驱动分析：OV13850（来源：一口吃懂硬件）

> 第 26 节 RTC 是「I2C + RTC 子系统」组合，本节是「I2C + V4L2 子系统」组合——同一个 I2C 底座，不同子系统上层。

### probe 三步

```c
static int ov13850_probe(struct i2c_client *client, const struct i2c_device_id *id) {
    ov13850_filltimings(&ov13850_custom_config);          // 填充时序信息
    v4l2_i2c_subdev_init(&ov13850.sd, client, &ops);      // 初始化 v4l2_subdev
    ov13850.sd.flags |= V4L2_SUBDEV_FL_HAS_DEVNODE;       // 声明有设备节点
    mutex_init(&ov13850.lock);                            // 并发保护
    return 0;
}
```

### 回调集注册（config 结构体）

```c
static struct ov_camera_module_custom_config ov13850_custom_config = {
    .start_streaming = ov13850_start_streaming,   // sensor 开始输出数据流
    .stop_streaming  = ov13850_stop_streaming,    // 停止输出
    .s_ctrl = ov13850_s_ctrl,                    // 设置控制
    .g_timings = ov13850_g_timings,              // 获取时序
    .check_camera_id = ov13850_check_camera_id,   // 读 sensor ID
    .s_vts = ov13850_auto_adjust_fps,             // 自动调刷新率
    .power_up_delays_ms = {5, 20, 0},             // 上电时序延迟（core→sensor→...）
    .exposure_valid_frame = {4, 4},               // 曝光参数生效帧数
};
```

**回调基本都是去设置寄存器**——sensor 端驱动的核心就是参数控制。

### 开启数据流

```c
static int ov13850_start_streaming(struct ov_camera_module *cam_mod) {
    ov13850_g_VTS(cam_mod, &cam_mod->vts_min);          // 读最小行周期
    mutex_lock(&cam_mod->lock);
    ov_camera_module_write_reg(cam_mod, 0x0100, 1);     // 0x0100: 0=standby 1=streaming
    mutex_unlock(&cam_mod->lock);
    msleep(25);                                        // 等待生效
    return 0;
}
```

### 架构结论

**sensor 驱动不复杂**——主要做参数与控制；sensor 生产数据，**数据处理交给 ISP**。

### 与 YuchenOS 的关联

| Camera 驱动知识点 | 项目融入 | 说明 |
|------------------|---------|------|
| config 结构体集中注册回调 | `core/bootdiag.py` STAGE_RULES | 配置结构体集中声明回调集 |
| power_up_delays 上电时序 | `core/install.py` 安装时序 | 阶段间延迟声明驱动执行节奏 |
| 读 ID 校验身份 | `core/peripheral.py` VID:PID 核对 | 身份校验是 probe 第一步 |
| mutex 保护寄存器写 | `core/partitioning.py` execute 锁 | 共享寄存器并发写保护 |
| sensor 产数据 / ISP 处理 | `core/bootdiag.py` 分层诊断 | 数据生产与处理分层解耦 |
| standby/streaming 状态位 | `core/shirudo.py` 就绪度状态 | 单一寄存器位切换工作模式 |

---

## 35. /proc/meminfo 内存占用分析（来源：嵌入式软件开发交流）

### 核心字段速查

| 字段 | 含义 | 诊断用途 |
|------|------|---------|
| MemTotal | 物理内存总量 | 基数 |
| MemFree | 完全空闲页 | **不等于可用**——还要减不可回收缓存 |
| MemAvailable | 估算可分配内存 | **比 MemFree 更准**（内核估算了可回收缓存） |
| Buffers | 块设备缓冲 | 可回收 |
| Cached | 文件页缓存（减 swapcache/bufferram） | 可回收 |
| SwapCached | 曾被 swap 出又 swap 回的文件页 | swap 抖动信号 |
| Active(anon/file) | 活跃匿名页 / 活跃文件页 | 热数据 |
| Inactive(anon/file) | 非活跃页 | **回收候选池** |
| AnonPages | 匿名映射（进程堆栈等） | 进程实际占用 |
| Mapped | 文件映射页 | — |
| Shmem | tmpfs/共享内存 | tmpfs 占用 |
| Slab | 内核 slab 占用 | 内核态内存 |
| SReclaimable | **可回收** slab | dmesg/内核缓存 |
| SUnreclaim | 不可回收 slab | 内核结构（常驻） |
| SwapTotal / SwapFree | swap 总量/空闲 | swap 使用率 |
| Dirty / Writeback | 待写回 / 正在写回 | 写压力 |
| KernelStack | 内核栈 | 进程数 × 栈大小 |
| PageTables | 页表 | 大内存进程多时膨胀 |
| Committed_AS / CommitLimit | 已承诺 / 承诺上限 | overcommit 水位 |
| AnonHugePages | 透明大页匿名段 | THP 生效量 |

### 关键源码（fs/proc/meminfo.c）

```c
cached = global_node_page_state(NR_FILE_PAGES)
       - total_swapcache_pages() - i.bufferram;   // Cached = 文件页 - swapcache - buffers
available = si_mem_available();                   // MemAvailable 是估算值
pages[lru] = global_node_page_state(NR_LRU_BASE + lru);  // LRU 链表统计
```

### 分析要点

1. **MemFree 高 ≠ 内存够用**——要看 MemAvailable（内核会把可回收缓存算进去）
2. **Cached 高不是坏事**——文件缓存可随时回收，是"借来"的内存
3. **SwapCached 持续增长** → swap 抖动（频繁换入换出）
4. **SReclaimable 增长** → dmesg/内核日志缓存堆积，可回收
5. **AnonHugePages 增长** → THP 在生效，关注碎片影响
6. **PageTables 异常大** → 进程数或地址空间碎片化

### 与 YuchenOS 的关联

| meminfo 知识点 | 项目融入 | 说明 |
|--------------|---------|------|
| MemAvailable 估算可用 | `core/bootdiag.py` 启动资源判定 | 可用资源 ≠ 空闲资源，要算可回收部分 |
| LRU 活跃/非活跃分级 | `core/colddata.py` 冷数据探测 | 活跃/非活跃分级 ↔ 冷热数据分级 |
| SReclaimable 可回收 slab | `core/auto_update.py` 缓存清理 | 可回收部分统一清理 |
| SwapCached 抖动信号 | `core/bootdiag.py` soft lockup 成因④ | swap 抖动是内存回收抖动的直接证据 |
| Dirty/Writeback 写压力 | `core/install.py` 写入等待 | 写回队列深度决定等待策略 |
| 源码字段可推导 | `core/payloadcheck.py` struct 解析 | 从源码理解字段语义 ↔ 从 superblock 理解结构 |

---

## 36. I/O 内存与 MMIO 访问（来源：一口吃懂硬件）

### 两种编址方式

| 方式 | 地址空间 | 代表平台 |
|------|---------|---------|
| **统一编址（MMIO）** | 内存与外设同一地址空间 | ARM、MIPS |
| **独立编址（I/O 端口）** | 内存与外设分开 | x86 |

MMIO（Memory-Mapped I/O）即"I/O 内存"：外设寄存器映射进内存地址空间，用普通内存读写指令访问。

### 四步访问流程

```
1. request_mem_region(start, n, name)   // 申请 IO 内存资源（标记占用）
2. ioremap(phys_addr, size)            // 物理地址 → 虚拟地址映射
3. readb/readw/readl / writeb/writew/writel  // 访问寄存器
4. iounmap() + release_mem_region()    // 解除映射 + 释放资源
```

### API

| 函数 | 作用 |
|------|------|
| `request_mem_region(start, n, name)` | 申请 IO 内存区域（防冲突标记） |
| `devm_request_mem_region(dev, start, n, name)` | devres 版本（自动释放） |
| `ioremap(phys_addr, size)` | 物理 → 虚拟映射 |
| `devm_ioremap(dev, offset, size)` | devres 版本 |
| `devm_ioremap_resource(dev, res)` | **申请+映射一步封装**（最常用） |
| `readb/readw/readl(addr)` | 读 8/16/32 位（带内存屏障） |
| `writeb/writew/writel(val, addr)` | 写 8/16/32 位（带内存屏障） |
| `iounmap(addr)` | 解除映射 |
| `release_mem_region(start, n)` | 释放资源 |

### 内存屏障细节

```c
#define readl(c)  ({ u32 __v = readl_relaxed(c); __iormb(); __v; })   // 读后屏障
#define writel(v, c) ({ __iowmb(); writel_relaxed(v, c); })           // 写前屏障
```

`readl`/`writel` 内置 `__iormb`/`__iowmb` 屏障——保证寄存器访问顺序不被 CPU/编译器重排。**relaxed 版本无屏障**，只在证明顺序无所谓的场景用。

### 常见坑

| 坑 | 表现 | 后果 |
|----|------|------|
| 跳过 request 直接 ioremap | 多驱动映射同一区域 | 寄存器操作互相踩踏 |
| 忘 iounmap | 映射泄漏 | 内存映射表耗尽 |
| 用普通指针读写寄存器 | 编译器重排/缓存不一致 | 寄存器读写顺序错乱 |
| 忘了读写屏障 | 前后寄存器操作乱序 | 硬件状态机错乱 |

### 与 YuchenOS 的关联

| MMIO 知识点 | 项目融入 | 说明 |
|------------|---------|------|
| 申请→映射→访问→释放四步 | `core/install.py` 资源生命周期 | 资源四步管理 ↔ 设备资源四步管理 |
| devm 一步封装（申请+映射） | `core/auto_update.py` 清理器 | 分配即注册模式 |
| 读写屏障保证顺序 | `core/bootdiag.py` 阶段顺序 | 操作顺序对硬件可见性 ↔ 诊断步骤顺序 |
| relaxed 版本按需使用 | `core/shirudo.py` 就绪检查 | 无屏障快路径 vs 有屏障安全路径 |
| 区域申请防冲突 | `core/partitioning.py` 区域互斥 | 资源占用标记防并发冲突 |
| 物理/虚拟地址分离 | `core/payloadcheck.py` 偏移解析 | 物理布局与逻辑访问的映射层 |

---

## 37. VFS 虚拟文件系统与四大对象（来源：嵌入式软件开发交流）

### VFS 的存在意义

每个实际文件系统（ext2/ext3/fat32/ntfs）有自己的组织方法和操作方法，用户不可能全懂。**VFS 作为中间层**：
- 对上层屏蔽底层不同调用方法，提供统一接口（read/write → sys_read/sys_write，按实际文件系统分发）
- 对不同文件系统组织管理
- 只存在于内存中，系统初始化时构造 VFS 目录树（源码中的 namespace）

**核心机制：钩子结构**——VFS 提供抽象 struct，具体文件系统把自己的字段和函数填充进去，解决异构问题。（内核很多子系统都用了这种机制。）

### 四大对象总览

| 对象 | 粒度 | 一句话 |
|------|------|--------|
| super_block | 一个文件系统（一个分区） | 文件系统的"总控" |
| inode | 一个文件（元数据） | 文件的身份与属性 |
| dentry | 一个路径分量 | 路径解析的缓存节点 |
| file | 一次打开的实例 | 进程视角的"打开的文件" |

### 1. 超级块 super_block

| 字段 | 说明 |
|------|------|
| `s_list` | 超级块链表（所有 super_block 用 list_head 串起来） |
| `s_dev` | 块设备标识符（如 /dev/hda1 → 0x301） |
| `s_blocksize_bits` / `s_blocksize` | 数据块大小（512B = 9 bits） |
| `s_maxbytes` | 允许的最大文件大小 |
| `s_type` | 文件系统**类型**（ext2 还是 fat32——类型 ≠ 文件系统，一个类型下可有很多 super_block） |
| `s_op` | super_operations 函数集（超级块操作） |
| `s_flags` / `s_magic` | 安装标识 / 文件系统魔数标识 |
| `s_root` | 安装目录的 dentry |
| `s_umount` | 超级块读写同步信号量 |
| `s_count` / `s_active` | 使用计数 / 引用计数 |
| `s_fs_info` | 文件系统私有信息 |
| `s_dentry_lru` / `s_inode_lru` | dentry/inode 的 LRU 链表 |

super_operations 关键方法：`alloc_inode`/`destroy_inode`（inode 生命周期）、`dirty_inode`/`write_inode`（写回）、`sync_fs`（同步）、`statfs`（统计）、`remount_fs`（重新挂载）。

### 2. inode（索引节点）

- 文件元数据的载体：大小、权限、时间戳、数据块位置
- 一个文件一个 inode（**文件系统类型下 inode 编号唯一**）
- inode 链表挂在本超级块的 `s_inodes` 上

### 3. dentry（目录项）

- 路径解析的产物：/a/b/c 中每个分量一个 dentry
- dentry 缓存：加速路径查找（避免每次都走磁盘）
- 匿名 dentry（s_anon）：NFS 导出等场景

### 4. file（打开的文件实例）

| 字段 | 说明 |
|------|------|
| `f_path` / `f_dentry` | 路径与 dentry |
| `f_op` | file_operations 操作表 |
| `f_count` | 使用计数（归零触发 release） |
| `f_flags` / `f_mode` | 打开标志 / 访问模式 |
| `f_pos` | 当前文件位移量 |
| `f_ra` | 预读状态 |
| `f_mapping` | 页缓存映射 |

**file 是"文件的一个打开实例"**——同一文件可被多进程各自打开，各持有独立 file（独立 f_pos）。

### files_struct（进程的文件表）

一个进程同时处理多个文件 → `files_struct` 管理所有打开的 file：

| 字段 | 说明 |
|------|------|
| `fd` | 文件对象指针数组（超 NR_OPEN_DEFAULT 时重新分配） |
| `max_fds` | 当前最大 fd 数 |
| `next_fd` | 已分配最大 fd + 1 |
| `open_fds` / `close_on_exec` | 打开集合 / exec 时关闭集合 |

### file_operations（驱动最熟悉的操作表）

| 方法 | 系统调用 | 作用 |
|------|---------|------|
| `owner` | — | 拥有此操作表的模块（THIS_MODULE） |
| `llseek` | lseek | 设置偏移量 |
| `read` / `write` | read/write | 读写 |
| `open` | open | 打开并关联 inode |
| `release` | close | f_count 归零时释放 |
| `mmap` | mmap | 映射到地址空间 |
| `fsync` | fsync | 缓冲数据写回磁盘 |
| `poll` | poll | 轮询 |
| `unlocked_ioctl` | ioctl | 控制命令 |
| `flock` | flock | 文件锁 |

### 与 YuchenOS 的关联

| VFS 知识点 | 项目融入 | 说明 |
|-----------|---------|------|
| 抽象 struct + 钩子填充解决异构 | `core/network.py` MediaSource 枚举 | 统一接口 + 具体实现填充 |
| s_type 类型 vs 实例区分 | `core/hardware.py` 磁盘探测 | 文件系统类型（ext4/btrfs）≠ 具体分区实例 |
| superblock 是分区总控 | `core/payloadcheck.py` ext4 superblock 解析 | 直接解析 s_magic/s_blocks_count 的就是 super_block |
| dentry 缓存加速路径解析 | `core/install.py` 挂载点查找 | 路径解析结果缓存，避免重复计算 |
| file 是打开实例（多进程独立 f_pos） | `core/partitioning.py` 分区操作句柄 | 每实例独立位移量/状态 |
| f_count 归零触发 release | `core/auto_update.py` 清理器 | 引用计数归零自动清理 |
| inode 是文件身份 | `core/payloadcheck.py` four_coordinates | 产物版本/身份坐标 ↔ inode 唯一性 |
| LRU 链表管理 dentry/inode | `core/colddata.py` 冷数据探测 | LRU 淘汰 ↔ 冷热数据判定 |

---

## 38. 文件落盘：sync / fsync / fdatasync（来源：nick / 嵌入式软件开发交流）

### 问题：write() 不等于落盘

`write()` 数据先经过层层缓存（用户空间 + 内核空间）才到磁盘——缓存加速读写，但也带来**掉电丢数据**风险。

| 缓存层 | 说明 |
|--------|------|
| 用户空间缓存 | 应用自管 + 库维护（stdio 缓冲：printf 要 `\n` 或 `fflush()` 才输出） |
| 内核空间缓存 | `write()` 先入内核缓冲区，需显式刷新才落盘 |

### 三个刷新系统调用

| 调用 | 范围 | 刷新内容 |
|------|------|---------|
| `sync()` | **所有文件** | 数据 + 元数据 |
| `fsync(fd)` | 指定文件 | 数据 + 元数据（修改日期、长度等） |
| `fdatasync(fd)` | 指定文件 | **仅数据**（元数据按需——更快） |

sync 与 fsync 功能近似（落盘后返回），区别是前者全局、后者单文件。fdatasync 更省——不一定刷元数据。

### 两种方案

**方案一：写完显式调用**

```c
write(fd, buf, len);
fsync(fd);            // 或 fdatasync(fd) / sync()
```

**方案二：打开时设置标志位**

```c
fd = open("file", O_RDWR | O_CREAT | O_SYNC, S_IRUSR | S_IWUSR);
```

| 标志 | 效果 |
|------|------|
| `O_SYNC` | 每次 write 后自动 fsync |
| `O_DSYNC` | 每次 write 后自动 fdatasync |

### 选型建议

- 追求数据安全（日志、配置、关键状态）→ `fsync`/`O_SYNC`
- 数据对但元数据无所谓（纯数据文件）→ `fdatasync`/`O_DSYNC`（性能更好）
- 性能敏感且能容忍少量丢失 → 不刷（依赖内核周期写回）

### 与 YuchenOS 的关联

| 落盘知识点 | 项目融入 | 说明 |
|-----------|---------|------|
| write ≠ 落盘 | `core/install.py` 安装写入 | mkfs/rsync 完成后必须确认落盘才算成功 |
| fsync 指定文件 | `real_install.py` 真写执行器 | 分区写完后 fsync 该分区设备 |
| fdatasync 省元数据 | `core/auto_update.py` 日志写入 | 日志数据落盘即可，元数据不急 |
| O_SYNC 打开即保证 | `core/payloadcheck.py` 产物校验 | 关键产物写入即落盘 |
| 掉电丢数据风险 | `core/bootdiag.py` 健康度判定 | 安装中断电 → 数据不完整是硬故障 |
| 用户/内核双层缓存 | `core/bootdiag.py` 日志解析 | printf 缓冲 ↔ write 缓冲的两层延迟 |

---

## 39. 内核定时器：jiffies 与 timer_list（来源：一口吃懂硬件）

### 定时器本质

内核定时器是**软件实现**的机制（区别于硬件定时器）：控制未来某个时间点（基于 jiffies）调度执行某个函数。

- 被调度函数**异步执行**，类似"软件中断"，处于**非进程上下文**
- 运行一次后不再运行；回调里重新调用即可周期运行

### 两个基础概念

| 概念 | 含义 |
|------|------|
| HZ | 每秒 tick 数（宏） |
| jiffies | 系统启动以来经过的 tick 数。CONFIG_HZ=200 → 一个 jiffies = 5ms |

**基于 jiffies 的定时器精度 = 5ms（CONFIG_HZ=200 时）**——这是普通定时器的精度天花板。

### struct timer_list

```c
struct timer_list {
    struct hlist_node entry;      // 定时器列表
    unsigned long expires;         // 到期时间
    void (*function)(struct timer_list *);  // 处理函数
    u32 flags;
};
```

### API 四步

| 步骤 | API | 说明 |
|------|-----|------|
| 定义初始化 | `DEFINE_TIMER(name, function)` | 宏定义并初始化 |
| 初始化 | `timer_setup(timer, callback, flags)` | 新式初始化 |
| 注册 | `add_timer(timer)` | 挂到定时软中断队列，激活 |
| 删除 | `del_timer(timer)` | — |
| 修改到期 | `mod_timer(timer, expires)` | 运行中改超时 |

### 最小示例

```c
static void xxx_timer_function(struct timer_list *unused) {
    printk("timer callback\n");
}
static DEFINE_TIMER(xxx_timer, xxx_timer_function);

static int xxx_drv_init(void) {
    xxx_timer.expires = 1000;   // 设置超时
    add_timer(&xxx_timer);      // 激活
    return 0;
}
static void xxx_drv_exit(void) {
    del_timer(&xxx_timer);
}
```

### 与 YuchenOS 的关联

| 定时器知识点 | 项目融入 | 说明 |
|------------|---------|------|
| 软件定时器异步执行 | `core/bootdiag.py` 异步诊断 | 定时触发 ↔ 阶段超时判定 |
| jiffies 精度天花板 | `core/bootdiag.py` 超时阈值 | 5ms 粒度决定超时判定下限 |
| 回调重注册实现周期 | `core/irqdiag.py` 周期快照 | 回调里重启 = 周期采样 |
| 非进程上下文执行 | `core/irqdiag.py` 采集路径 | 软中断上下文约束 |
| DEFINE_TIMER 宏初始化 | `core/kernel_sync.py` 版本链 | 声明式初始化模式 |

---

## 40. 高精度定时器 hrtimer（来源：杨永达 / 嵌入式软件开发交流）

> 第 39 节普通定时器精度受 jiffies 限制（5ms），hrtimer 提供**纳秒级精度**。

### struct hrtimer

```c
struct hrtimer {
    struct timerqueue_node node;
    ktime_t _softexpires;                        // 到期时间
    enum hrtimer_restart (*function)(struct hrtimer *);  // 回调
    struct hrtimer_clock_base *base;
    u8 state;
    u8 is_rel;    // 相对时间
    u8 is_soft;
};
```

### API 四步

| 步骤 | API | 说明 |
|------|-----|------|
| 初始化 | `hrtimer_init(timer, clockid, mode)` | 时钟源 + 模式 |
| 启动 | `hrtimer_start(timer, time, mode)` | 按 time+mode 计算超时 |
| 取消 | `hrtimer_cancel(timer)` | — |
| 设置回调 | `timer.function = hr_callback` | 初始化时赋值 |

### 时钟源选择

| clockid | 含义 |
|---------|------|
| CLOCK_REALTIME | 系统实时时间（可被 NTP 调整） |
| CLOCK_MONOTONIC | 从系统启动起计时（不受 NTP 影响） |
| CLOCK_BOOTTIME | 同 MONOTONIC，但**系统暂停时间也算在内** |

### 模式

| mode | 含义 |
|------|------|
| HRTIMER_MODE_REL | 相对时间（从现在起多少） |
| HRTIMER_MODE_ABS | 绝对时间（到某个时刻） |

### 回调返回值：决定是否重启

```c
enum hrtimer_restart {
    HRTIMER_NORESTART,   // 定时器不重启（一次性）
    HRTIMER_RESTART,     // 必须重启（周期）
};
```

周期实现：回调里 `hrtimer_forward(timer, timer->base->get_time(), m_kt)` 推进到期时间 + 返回 `HRTIMER_RESTART`。

### 完整示例要点

```c
// 写 '0' 启动：m_kt = ktime_set(value/1000, (value%1000)*1000000);  // ms → ktime
hrtimer_start(&hrtimer_test_timer, m_kt, HRTIMER_MODE_REL);
// 写 '1' 停止：hrtimer_cancel(&hrtimer_test_timer);
// 回调：printk 计数 → hrtimer_forward 推进 → return HRTIMER_RESTART
```

### 与 YuchenOS 的关联

| hrtimer 知识点 | 项目融入 | 说明 |
|--------------|---------|------|
| 纳秒级精度突破 jiffies 限制 | `core/bootdiag.py` 精确超时 | 毫秒级诊断需要高精度定时 |
| CLOCK_MONOTONIC 不受 NTP 影响 | `core/kernel_sync.py` 版本比对 | 单调时钟适合测量间隔 |
| CLOCK_BOOTTIME 含暂停时间 | `core/bootdiag.py` 启动耗时 | 挂起恢复后仍要计时的场景 |
| REL/ABS 模式选择 | `core/irqdiag.py` 快照采样 | 相对触发 vs 绝对对齐 |
| HRTIMER_RESTART 周期重启 | `core/irqdiag.py` 两次快照 delta | 回调推进 + 重启 = 周期采样 |
| ktime_set 毫秒转换 | `core/software_sync.py` 延迟配置 | ms→ns 精度换算 |

---

## 41. USB 基础（二）：拓扑、传输方式与设备组织（来源：杨永达 / 嵌入式软件开发交流）

### 拓扑结构

```
USB主控制器 + 根集线器
    └─ USB集线器（一个口扩展多个口，可多级级联）
         └─ 设备...
```

| 规则 | 说明 |
|------|------|
| 集线器层数限制 | USB1.1 最多 4 层，USB2.0 最多 6 层 |
| 设备数上限 | 每个主控最多 127 个设备（7bit 地址，0~127，0 保留给未初始化设备） |
| 多主控 | 一台机器可接多个 USB 主控制器 |

### 四种传输方式

| 传输方式 | 特点 | 典型场景 |
|---------|------|---------|
| 批量传输 | 大量数据，实时性不高 | U盘拷贝 |
| 中断传输 | 数据量小，**轮询式查询**（非硬件中断机制，主机按指定时间反复查询设备有无数据） | 鼠标、键盘 |
| 同步传输 | 保证实时性，**但不要求 100% 包正确** | 摄像头 |
| 控制传输 | 传控制信息：寻址、建立数据传输通道 | 设备初始化/配置 |

### 设备逻辑组织四层

```
设备（Device）
 └─ 配置（Configuration）：不同配置让设备表现出不同功能
     └─ 接口（Interface）：基本功能单元，驱动控制的对象；一个配置内所有接口可同时有效
         └─ 端点（Endpoint）：通信的基本形式，主机与设备通信的唯一通道
```

- 端点地址唯一；**端点 0 通常为控制端点**（设备初始化用）
- IN = 流向主机，OUT = 流出主机

### 与 YuchenOS 的关联

| USB 知识点 | 项目融入 | 说明 |
|-----------|---------|------|
| 拓扑层级限制（4/6 层） | `core/bootdiag.py` 启动阶段链 | 级联深度限制 ↔ 诊断链路深度 |
| 127 设备上限 + 7bit 地址 | `core/peripheral.py` VID:PID 匹配 | 设备数量上限与寻址空间 |
| 批/中断/同步/控制四分类 | `core/network.py` 下载方式分级 | 按实时性和数据量选传输方式 ↔ 按需求选下载策略 |
| 四层逻辑组织 | `core/peripheral_db.py` 分类查询 | 设备→配置→接口→端点 ↔ 外设分类层级 |
| 端点 0 控制端点 | `core/install.py` 初始化握手 | 默认通道先行建立 |
| 中断传输是轮询式 | `core/irqdiag.py` 中断统计 | USB"中断"≠硬件中断 |

---

## 42. USB 基础（三）：枚举过程、OTG 与 PHY 接口（来源：杨永达 / 嵌入式软件开发交流）

### 设备枚举九步

USB 设备插入后，Host 通过枚举确定设备身份并加载驱动：

| 步骤 | 请求 | 说明 |
|------|------|------|
| 1 | Hub 检测电压变化 | Hub 用**中断传输**上报事件 |
| 2 | Get_Status | Hub 读差分线高低判断**速度类型**，回报 Host |
| 3 | Set_Feature（复位端口） | 只复位目标端口，不影响其他端口 |
| 4 | 轮询 Get_Status | 等复位成功；复位后通过**默认地址 0 + 端点 0** 控制传输通信 |
| 5 | Get_Descriptor（设备描述符） | 读 `bMaxPacketSize0` 字段获取默认管道最大包长度 |
| 6 | Set_Address | 分配唯一地址，设备进入地址状态，启用新地址 |
| 7 | Get_Descriptor（全字段） | 重新发设备描述符，读 **VID/PID**；再读配置描述符、字符串描述符 |
| 8 | 挂载驱动 | 解析描述符后选最合适的驱动 |
| 9 | Set_Configuration | 驱动选定工作配置，设备进入配置状态并使能各接口 |

**关键顺序：先地址（步骤 6）后读 VID/PID（步骤 7）**——枚举早期设备还在地址 0，之后才用新地址读完整身份。

### USB OTG

OTG（On-The-Go）让两个"外设"在无 PC 的情况下直接传输——设备可兼做 Host 和 Peripheral。

| 协议 | 作用 |
|------|------|
| HNP（主机协商协议） | 不换插座，Host/Peripheral 角色在 A/B 设备间切换；A 设备无论何角色都供电 |
| SRP（对话请求协议） | A 设备总线空闲时关总线；B 设备想工作时请求开启总线 |

硬件识别：OTG 多一条 `USB_OTG_ID` 线——Micro-A 插座接地（A 设备，默认 Host），Micro-B 悬空（B 设备，默认 Peripheral）。

### ULPI 与 UTMI（Controller ↔ PHY 接口）

| 接口 | 特点 |
|------|------|
| UTMI | Pin 多，支持 8/16bit 数据接口，PHY 一般**内置** |
| ULPI | UTMI 的 Low Pin 版，Pin 少，PHY 一般**外挂** |

### 与 YuchenOS 的关联

| USB 枚举知识点 | 项目融入 | 说明 |
|--------------|---------|------|
| 枚举 9 步标准流程 | `core/install.py` lsm_preflight | 探测→握手→读身份→选驱动的标准顺序 |
| 先地址后读 VID/PID | `core/peripheral.py` VID:PID 核对 | 身份读取前的地址建立 ↔ 设备就绪后才核对身份 |
| 描述符逐层读取 | `core/peripheral_db.py` 描述符查询 | 设备/配置/接口/字符串描述符分层 |
| 复位只影响目标端口 | `core/partitioning.py` 分区操作隔离 | 操作隔离不波及其他实例 |
| OTG 角色切换 | `core/shirudo.py` 就绪度状态 | 角色可切换但供电方固定 |
| PHY 内置/外挂选型 | `core/hardware.py` 介质探测 | 硬件形态决定接口选择 |

---

## 43. USB 驱动框架（一）：分层与描述符结构体（来源：杨永达 / 嵌入式软件开发交流）

### 主机侧 vs 设备侧

```
USB核心层（热插拔控制 + 数据传输控制，向上下提供编程接口）
├── 主机侧（Host Side）
│   ├── 主机控制器驱动：控制插入的 USB 设备
│   └── USB 设备驱动：控制设备与主机如何通信
└── 设备侧（Device Side / Gadget）
    ├── UDC 驱动：控制设备与主机的通信
    └── Gadget Function 驱动：控制设备功能实现
```

**Gadget 命名原因**：避免与"USB 设备驱动"混淆，意为"器件驱动"。

### 五个描述符结构体

| 结构体 | 关键字段 | 说明 |
|--------|---------|------|
| `usb_device_descriptor` | `bMaxPacketSize0`（端点0最大包长）、`idVendor`/`idProduct`（VID/PID）、`bcdDevice`、`bNumConfigurations` | 设备身份 |
| `usb_config_descriptor` | `bNumInterfaces`、`bConfigurationValue`、`bmAttributes`（供电模式）、`bMaxPower` | 配置级 |
| `usb_interface_descriptor` | `bInterfaceNumber`、`bNumEndpoints`（不含端点0）、Class/SubClass/Protocol | 接口级 |
| `usb_endpoint_descriptor` | `bEndpointAddress`（bit7=方向，bit0~3=端点号）、`bmAttributes`（00控制/01同步/02批量/03中断）、`wMaxPacketSize`、`bInterval` | 端点级 |
| `usb_string_descriptor` | `wData[]`（UTF-16LE） | 可选；不支持时引用索引必须为 0 |

### struct usb_device（设备总控）

| 字段组 | 代表字段 | 说明 |
|--------|---------|------|
| 身份 | `devnum`（总线地址）、`descriptor` | 设备号 + 描述符 |
| 状态 | `state`、`speed`（high/full/low） | 设备状态机 + 速率 |
| 结构 | `parent`（父 hub）、`bus`、`portnum`、`level` | 拓扑位置 |
| 端点 | `ep0`（默认控制端点）、`ep_in[16]`/`ep_out[16]` | 端点数组 |
| 配置 | `config`（全部）、`actconfig`（当前激活） | 配置管理 |
| 字符串 | `product`/`manufacturer`/`serial` | 静态字符串 |
| 电源 | `bus_mA`（总线供电电流） | 功耗管理 |
| LPM | `usb2_hw_lpm_*`/`usb3_lpm_*` 系列 | 链路电源管理能力位 |

**TT（Transaction Translator）**：高速 Hub 内置转换电路，让高速总线兼容低速/全速设备。

### 与 YuchenOS 的关联

| USB 框架知识点 | 项目融入 | 说明 |
|--------------|---------|------|
| 核心层屏蔽上下差异 | `core/network.py` MediaSource | 中间层统一接口 |
| 主机侧/设备侧分离 | `core/peripheral.py` 探测 vs `core/install.py` 操作 | 发现与操作分层 |
| 描述符字段一一对应 lsusb -v | `core/peripheral_db.py` VID:PID 查询 | 描述符即设备身份数据源 |
| VID/PID 是身份核心 | `core/peripheral.py` VID:PID 匹配 | 枚举第 7 步读的就是这两个字段 |
| actconfig 当前激活配置 | `core/shirudo.py` 当前状态 | 激活态与全部态分离 |
| bmAttributes 传输方式声明 | `core/network.py` 传输分级 | 端点属性声明传输类型 |
| ep_in/ep_out 数组化 | `core/hardware.py` 分区列表 | 方向分离的数据结构 |

---

## 知识图谱：主题簇 → 项目模块映射总览

> 44 节内容按 11 个主题簇收敛后，与 YuchenOS 安装器各模块的映射关系一览。
> 诊断/安装遇到问题时，可按「症状 → 主题簇 → 章节」路径反查。

### 按项目模块反查（遇到问题看这里）

| 项目模块 | 常涉主题簇 | 关键章节 |
|---------|-----------|---------|
| `core/bootdiag.py` 启动诊断 | D 状态机/故障工程、C 内存、H 并发、J 文件系统 | 七、八、九、三十一、三十七 |
| `core/hardware.py` 磁盘探测 | C 内存、G 寄存器、F 驱动实战 | 五、二十二、三十四、三十六 |
| `core/partitioning.py` 分区执行 | B 可靠性、I 资源管理、H 并发 | 四、十九、二十四、三十一 |
| `core/install.py` 安装流程 | B 可靠性、I 资源、J 落盘、F 实战 | 三、四、三十三、三十八、二十六 |
| `core/network.py` 网络模块 | A 网络/重连 | 一、二、十二 |
| `core/peripheral.py` 外设探测 | E 协议、F 实战 | 二十七、四十一、四十二、四十三 |
| `core/peripheral_db.py` 外设库 | E 协议、G 寄存器 | 十六、十七、四十三 |
| `core/irqdiag.py` 中断诊断 | H 并发、K 定时器、E 协议 | 二十一、三十一、三十九、四十 |
| `core/kernel_sync.py` 内核同步 | K 定时器、C 内存 | 三十九、二十二 |
| `core/software_sync.py` 软件同步 | C 内存、I 资源 | 十五、二十二 |
| `core/auto_update.py` 自动更新 | I 资源、J 文件系统、C 内存 | 十四、二十四、三十三、三十五 |
| `core/shirudo.py` 就绪度 | I 电源、J 文件系统 | 十四、三十 |
| `core/colddata.py` 冷数据 | C 内存、J 文件系统 | 三十五、三十七 |
| `core/payloadcheck.py` 载荷校验 | C 内存、J 文件系统、G 寄存器 | 十六、二十二、三十七 |
| `core/vuln_guard.py` 漏洞防护 | C 内存 | 二十二 |
| `core/lsmcheck.py` LSM 检查 | D 故障工程、J 文件系统 | 八、二十九 |
| `core/wizard.py` 向导状态机 | D 状态机 | 七 |
| `core/qemugdb.py` QEMU 调试 | D 故障工程 | 十 |

### 按主题簇正查（想学什么看这里）

| 主题簇 | 核心问题 | 一句话入口 |
|--------|---------|-----------|
| A 网络与重连 | 连接断了怎么办 | 十二：退避+抖动+四支柱 |
| B 启动与可靠性 | 设备为何反复重启 | 四：复位源六分类 |
| C 内存体系 | 内存够为何还失败 | 二十二：五个分配函数对比 |
| D 状态机与故障工程 | 故障如何系统化 | 七：状态机六步法 |
| E 通信协议 | SPI/I2C/USB 怎么选 | 十八：SPI 四模式 |
| F 驱动实战 | 框架如何落地 | 二十六：probe 五步 |
| G 寄存器访问 | 寄存器怎么安全读写 | 十七：Regmap 统一抽象 |
| H 并发与结构 | 并发怎么防 | 三十一：七种手段对比 |
| I 资源与电源 | 资源如何自动管理 | 三十三：devres 家族 |
| J 文件系统 | 文件系统如何抽象 | 三十七：VFS 四对象 |
| K 定时器 | 定时精度怎么选 | 三十九：jiffies 天花板 |

### 三大横切主线

贯穿多个主题簇的三条主线，做架构决策时优先看：

1. **分层抽象主线**（一、十三、十七、二十、二十九、三十、三十七、四十三）：VFS/Regmap/Syscon/SPI 核心/USB 核心都是「抽象 struct + 钩子填充」——network.py 的 MediaSource 枚举、bootdiag 的规则注册沿用此模式
2. **生命周期主线**（十四、十九、二十四、三十三、三十七、四十二）：set_drvdata → devres → Runtime PM → 枚举九步 → VFS 引用计数，统一表达「资源获取/释放必须配对、归零自动清理」
3. **上下文约束主线**（十九、三十一、三十九、四十）：原子上下文禁睡眠、jiffies 精度天花板、中断状态机——执行环境决定可用手段，约束先于实现
