# YuchenOS 7.4.0-rc4 Desktop ISO 诊断报告（修订版 v2）

**目标文件**：`/run/media/YCSM/Ventoy1/YuchenOS-7.4.0-rc4-desktop-amd64_VTGRUB2.pre-autobuild.iso`
**文件大小**：1,730,150,400 字节（1.6113 GiB），844,800 × 2048 扇区
**修订时间**：2026-11-29
**结论**：✅ **可正常引导** —— 初版"不可引导"结论经 QEMU 实测推翻，根因判定为**误报（无害截断）**

---

## 0. 结论修订说明（重要）

初版报告基于静态分析判定"ISO 不可引导，rootfs.img 尾部截断 88.34 MiB"。**该结论经 QEMU 10.2.1 实机引导实测后被推翻**：

| 项目 | 初版判定（v1，静态） | v2 判定（QEMU 实测） |
|------|---------------------|---------------------|
| 引导能力 | ❌ 不可引导 | ✅ **成功引导至 graphical.target** |
| 40-mount-root | 预期失败 | ✅ `live-boot: root mounted at /newroot (loop=/dev/loop0)` |
| 60-switch-root | 预期失败 | ✅ `switch_root to /newroot with /sbin/init` |
| PID 1 | 预期 panic | ✅ `systemd 257.13-1~deb13u1 running in system mode` |
| 根因性质 | 致命截断 | ✅ **无害截断**（缺失区 100% 落在 ext4 空闲区） |

**教训**：仅凭"声明大小 ≠ 实际大小"判定致命截断是不充分的——必须核实**缺失区是否落在已分配数据范围内**。本案缺失的 88.34 MiB 全部位于 ext4 空闲区（已用数据仅 644.12 MiB，缺失区起点在 1629.66 MiB），对系统零影响。

---

## 1. 静态分析结论（仍然成立的部分）

### 1.1 客观事实

| 维度 | 数值 |
|------|------|
| ext4 超级块声明 fs 大小 | 1,801,453,568 字节（439,808 个 4K 块） |
| ISO 9660 目录记录声明 | 1,801,453,568 字节（与超级块一致 ✓） |
| ISO 内实际可读数据 | 1,708,818,432 字节（417,192 个 4K 块） |
| **差值** | **92,635,136 字节 = 88.34 MiB（22,616 个块）** |
| 缺失位置 | 块 [417192, 439808) |

`xorriso` 提取时报 `Read error occurred with IsoDataSource`（读到 ISO 物理末尾即止）——这**是真实的物理截断**，不是工具问题。

### 1.2 但缺失区是"空闲区"

关键证据链：

```
① debugfs stats:
   Block count:      439808
   Free blocks:      274912          ← 已用仅 164896 块 = 644.12 MiB
   Inode count:      113568
   Free inodes:       98347

② 二进制扫描 rootfs.img 实际数据边界:
   最后有数据的块 = 294913 (offset 1,207,963,648 = 1152.00 MiB)
   末尾零区 = 500,850,688 字节 = 477.65 MiB

③ 缺失区起点 = 块 417192 = 1629.66 MiB
   已用数据上界 = 644.12 MiB  <<  缺失区起点 1629.66 MiB
```

**判定**：缺失的 88.34 MiB 全部落在 ext4 空闲空间（unused blocks），**不含任何已分配的文件数据或元数据**。

### 1.3 关键系统文件实测可读

```
/usr/lib/systemd/systemd              Inode: 2438  regular  0755  ✓
/usr/bin/bash                          Inode: 333   regular  0755  ✓
/usr/bin/ls                            Inode: 481   regular  0755  ✓
/lib/x86_64-linux-gnu/libc.so.6        Inode: 3150  regular  0755  ✓
/etc/os-release                        Inode: 195   symlink        ✓
/usr/lib/x86_64-linux-gnu/libsystemd.so.0  Inode: 3454  symlink   ✓
```

---

## 2. QEMU 实测结果（决定性证据）

### 2.1 实测环境

| 项 | 值 |
|----|----|
| QEMU | 10.2.1（用户态无 root 安装，Debian trixie 最新库 + openKylin seabios 1.17.0） |
| 加速器 | TCG（`/dev/kvm` 不可用，见 §4） |
| 机器 | q35 / 2048 MB RAM / SeaBIOS 1.17.0 / iPXE 1.21.1 |
| 命令 | `./qemu.sh -accel tcg,thread=multi -machine q35 -m 2048 -nographic -cdrom <ISO> -serial file:/tmp/serial_74.log -display none` |

### 2.2 引导链路（完整成功）

```
SeaBIOS (version 1.17.0-debian-1.17.0-ok1)
iPXE (https://ipxe.org) 00:02.0 CA00 PCI2.10 ...
Booting from DVD/CD...
Welcome to GRUB!  Booting `Yuchen OS Desktop (Live from CD)'

[    0.000000] Linux version 7.4.0-rc2-yuchen-gb3d5734f7ea0 (YCSM@YCSM-pc)
                    (gcc (Openkylin 15.2.0-16ok8) 15.2.0) #5 SMP PREEMPT_DYNAMIC Sat Nov 14 08:53:08 CST 2026
[    0.000000] Command line: BOOT_IMAGE=/boot/bzImage console=tty0 console=ttyS0,115200n8
                    earlyprintk=serial,ttyS0 panic=0 crash=secure rdinit=/init root=live:/yuchen/rootfs.img
[    3.458769] EXT4-fs (loop0): mounted filesystem 14921fcc-809c-42e1-8ed8-14adca5993a7
                    ro with ordered data mode. Quota mode: none.      ← ★ 只读挂载成功
```

### 2.3 initramfs 七阶段全部通过

```
yuchen-init: Yuchen OS initramfs init starting
yuchen-init: root device: live:/yuchen/rootfs.img
yuchen-init: stage: 00-mount-proc-sys-dev ok
yuchen-init: stage: 10-modules ok
yuchen-init: stage: 20-udev ok
yuchen-init: stage: 30-luks ok
yuchen-init[40]: live-boot: ISO host found at /dev/sr0
yuchen-init[40]: live-boot: root mounted at /newroot (loop=/dev/loop0)
yuchen-init: stage: 40-mount-root ok
yuchen-init: stage: 50-prepare-root ok
yuchen-init: stage: 60-switch-root starting (exec as PID 1)
yuchen-init[60]: switch_root to /newroot with /sbin/init (path on real root)
```

**注**：`/sbin/yuchen-init` 不存在（静态分析第 4 阶段已提示），但 60 阶段的探测顺序正确回退到 `/sbin/init`（symlink → systemd），功能不受影响。

### 2.4 用户空间完整启动

```
[    4.827741] systemd[1]: systemd 257.13-1~deb13u1 running in system mode (+PAM +AUDIT +SELINUX ...)
[    4.832488] systemd[1]: Detected virtualization qemu.
[    6.837852] systemd[1]: Queued start job for default target graphical.target.
[  OK  ] Reached target basic.target - Basic System.
[  OK  ] Reached target getty.target - Login Prompts.
[  OK  ] Reached target multi-user.target - Multi-User System.
[  OK  ] Reached target graphical.target - Graphical Interface.        ← ★ 图形界面达成
```

**无 Kernel panic、无 "Attempted to kill init!"**（grep 计数 = 0）。

### 2.5 内置自检探针结果

ISO 内置 `yuchen-semantics-probe.service`，启动后自动跑 10 项语义探针：

| 探针 | 结果 | 说明 |
|------|------|------|
| T1 kernel-baseline | **FAIL** | release=7.4.0-rc2-yuchen-gb3d5734f7ea0（版本号与 ISO 名 7.4.0-rc4 不符） |
| T2 pid1-systemd | PASS | systemd |
| T3 cgroup-v2 | PASS | controllers=cpuset cpu io memory hugetlb pids rdma misc |
| T4 cow-fork-pagemap | PASS | parent_pfn=38558 child_write_copied=1 parent_intact=1 pfn_stable=1 |
| T5 vma-proc-maps | PASS | maps 可读且含 [stack] |
| T6 tlb-pcid | SKIP | 当前虚拟化后端不暴露 pcid（TCG 需 KVM/真机方可断言） |
| T7 tmpfs-run | PASS | mountinfo_fstype=tmpfs statfs_magic=0x01021994 |
| T8 devtmpfs-dev | **FAIL** | dev_fstype=devtmpfs vda_node=0 |
| T9 epoll-timerfd-signalfd | PASS | 三 ABI 烟雾通过 |
| T10 schedstats | PASS | 130952001 349796405 205 |
| I1 systemd-version | INFO | systemd 257 (257.13-1~deb13u1) |

`PROBE-SUMMARY 7/9 HAS-FAIL`

### 2.6 22 秒关机的原因

**不是故障**。是 ISO 内置的探针服务跑完后**主动 poweroff**（`systemd-shutdown[1]: Powering off` → `reboot: Power down`）。这属于该 ISO 的既定行为（自检型构建产物）。

### 2.7 唯一的实际告警

```
[   11.117608] systemd[1]: systemd-remount-fs.service: Main process exited, status=1/FAILURE
[  OK  ] Reached target local-fs.target - Local File Systems.
```

`systemd-remount-fs` 失败的原因：根文件系统以 **ro（只读）** 挂载（live-boot 设计如此，`mount -o ro "$LOOP"`），remount-fs 尝试转 rw 必然失败。**这是 live 模式的正常表现，非缺陷**。

---

## 3. 修正后的问题清单

| # | 严重级别 | 问题 | 影响 |
|---|---------|------|------|
| 1 | **P1** | ISO 内核版本 `7.4.0-rc2-yuchen-gb3d5734f7ea0` 与 ISO 文件名 `7.4.0-rc4` **不一致** | 版本标识错误；探针 T1 已报 FAIL。发布前必须对齐 |
| 2 | **P2** | rootfs.img 声明 439,808 块但实际只落盘 417,192 块 | 无功能影响（缺失全在空闲区），但 `e2fsck` 会报"超级块可能已损坏"，且任何全量校验工具都会误判为损坏。**建议重新生成并 `e2fsck` 验证** |
| 3 | **P3** | 探针 T8 `devtmpfs-dev FAIL vda_node=0` | 需在真机/KVM 环境复测，TCG 下可能为环境因素 |
| 4 | **P3** | 探针 T6 `tlb-pcid SKIP` | TCG 后端不暴露 pcid，需 KVM/真机断言 |
| 5 | **P4** | `/sbin/yuchen-init` 不存在，60 阶段回退到 `/sbin/init` | 功能正常（探测顺序设计如此），但建议补齐或修正文档 |

**原先 P0 级的"ISO 不可引导"结论撤销**。

---

## 4. 环境限制说明

| 项 | 状态 | 说明 |
|----|------|------|
| `/dev/kvm` | ❌ 不可用 | 内核模块 `kvm`/`kvm_intel` **已加载**（CPU 24 核支持 vmx），但设备节点不存在；`mknod` 被拒（无 CAP_MKNOD，cgroup devices 限制） |
| QEMU | ✅ 已装 | 10.2.1，用户态无 root 安装（`/home/YCSM/qemu-user/qemu.sh`） |
| 实际加速器 | TCG | 性能约慢 10-20 倍，但串口日志验证完全够用 |
| 影响 | T6/T8 探针需 KVM/真机复测 | 建议 CI 用 GitHub Actions `ubuntu-latest`（含 KVM）跑完整验证 |

---

## 5. 后续建议

### 5.1 上游修复
1. **对齐版本号**：内核 `7.4.0-rc2-yuchen-*` → 应为 `7.4.0-rc4-*`（或修正 ISO 文件名）
2. **重生成 rootfs.img 并 e2fsck 验证**：`resize2fs` 完成后跑 `e2fsck -f`，确保声明大小 == 实际大小，消除工具误判
3. **真机复测 T6/T8**

### 5.2 回归脚本改进（`regress_iso.sh` v2 已实现）
- 自动识别载荷类型（grub2 / nested / cpio）
- **核心判据升级**：不只比大小，还要核实缺失区是否落在 ext4 空闲区（用 `debugfs stats` 的 Free blocks）
- 嵌套 ISO 递归校验
- QEMU 不可用时标注 `SKIPPED(qemu-unavailable)` 而非 FAIL

### 5.3 CI 验证
用 `yuchenos-iso-regress.yml` 在 GitHub Actions（含 KVM）执行完整验证。

---

## 6. 复现命令

```bash
# 1. 用无 root 安装的 QEMU 启动
cd /home/YCSM/qemu-user
./qemu.sh -accel tcg,thread=multi -machine q35 -m 2048 -nographic \
  -cdrom /run/media/YCSM/Ventoy1/YuchenOS-7.4.0-rc4-desktop-amd64_VTGRUB2.pre-autobuild.iso \
  -serial file:/tmp/serial_74.log -display none

# 2. 判定
grep -E "stage:.*ok|switch_root|Reached target graphical" /tmp/serial_74.log
grep -c "Kernel panic" /tmp/serial_74.log   # 应为 0

# 3. 复核缺失区性质
debugfs -b 4096 -R "stats" rootfs.img | grep -E "Block count|Free blocks"
```
