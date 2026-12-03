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
