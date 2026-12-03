# kernel-lab 课程资料索引

> 自动生成时间: 2026-12-03
> 来源: https://gitee.com/luoguangfei/kernel-lab.git
> 本地路径: /tmp/kernel-lab-sync/kernel-lab
> 内核基线: Linux 7.4-rc5（2026-11-29 发布，kernel.org mainline）

## 课程列表

| # | 标题 | Kernel | 对应YuchenOS模块 |
|---|------|--------|------------------|
| ? | Linux 内核：全书内容与学习路线 | 7.4-rc5 | - |
| ? | Debian 容器与 QEMU 实验环境 | 7.4-rc5 | - |
| ? | 配置、编译与启动内核 | 7.4-rc5 | - |
| ? | 启动流程：从入口到第一个用户进程 | 7.4-rc5 | qemugdb, bootdiag |
| ? | 源码阅读：目录、符号与调用路径 | 7.4-rc5 | - |
| ? | 内核模块：加载、符号与初始化 | 7.4-rc5 | modaliascheck, peripheral |
| ? | 系统调用：参数、返回值与用户内存 | 7.4-rc5 | libcabi |
| ? | 内核内存分配：页、slab 与 GFP | 7.4-rc5 | - |
| ? | 对象生命周期：使用 KASAN 定位释放后使用 | 7.4-rc5 | - |
| ? | 链表、哈希表与 XArray | 7.4-rc5 | - |
| ? | 进程与线程：task_struct 与生命周期 | 7.4-rc5 | - |
| ? | 调度与执行上下文 | 7.4-rc5 | - |
| ? | 并发竞争与原子操作 | 7.4-rc5 | - |
| ? | mutex、spinlock 与上下文约束 | 7.4-rc5 | - |
| ? | 死锁与 lockdep | 7.4-rc5 | - |
| ? | 等待队列与 completion | 7.4-rc5 | - |
| ? | 中断、工作队列与定时器 | 7.4-rc5 | - |
| ? | 设备模型：注册、匹配与 probe | 7.4-rc5 | peripheral |
| ? | 字符设备：读取规则与用户缓冲区 | 7.4-rc5 | - |
| ? | VFS：文件描述符、打开实例与 inode | 7.4-rc5 | - |
| ? | 虚拟内存：映射、缺页与写时复制 | 7.4-rc5 | - |
| ? | 内存压力：回收、组内限制与 OOM | 7.4-rc5 | - |
| ? | 网络命名空间：从接口到 ICMP 的排查 | 7.4-rc5 | - |
| ? | 内核诊断：WARN、Oops 与调用栈 | 7.4-rc5 | - |
| ? | QEMU 与 GDB：暂停、断点与现场 | 7.4-rc5 | - |
| ? | ftrace 与 trace-cmd：从切换事件读时间线 | 7.4-rc5 | - |
| ? | perf：事件计数、软件采样与热点解释 | 7.4-rc5 | - |
| ? | KUnit 与用户接口自测：把接口要求写成测试 | 7.4-rc5 | - |
| ? | 故障注入：分阶段取得资源与逆序回滚 | 7.4-rc5 | - |
| ? | 综合实战：从 KASAN 报告到可复查的修复 | 7.4-rc5 | - |

## 知识点覆盖对照

### 已实现的诊断工具

- `bootdiag.py`: 启动阶段诊断 (课程04, 24)
- `payloadcheck.py`: ISO载荷截断检测 (课程20)
- `irqdiag.py`: 中断系统诊断 (课程17)
- `modaliascheck.py`: 驱动自动加载检查 (课程06, 18)
- `peripheral.py`: 外设四级风险体检 (课程18, 19)
- `lsmcheck.py`: LSM安全配置检查 (课程14)
- `colddata.py`: rootfs冷数据探测 (课程21, 22)
- `qemugdb.py`: QEMU+GDB崩溃捕获 (课程25)
- `shirudo.py`: eBPF就绪度检查 (课程28)
- `timingdiag.py`: 时间子系统诊断 (课程12, 17)
- `traceanalyze.py`: 调度事件分析 (课程26)
- `perfanalyze.py`: CPU消耗形态分析 (课程27)
- `wayland.py`: Wayland就绪度 (课程28)
- `libcabi.py`: glibc ABI地板检查 (课程07)

## 下一步

- Docker 可用时执行完整流水线
- 或到外部机器运行 `bash scripts/run-full-pipeline.sh`
