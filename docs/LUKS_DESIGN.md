# YuchenOS 安装器 — LUKS 加密盘支持设计方案

> **决策日期**：2026-12-02  
> **状态**：Proposal (Phase 3 候选)

---

## 一、背景与动机

当前安装器仅支持明文 ext4/btrfs。生产环境中常见需求：
- 整盘加密防止物理窃取数据泄露
- LUKS2 + dm-crypt 是当前 Linux 标准方案
- openKylin 等发行版已内置支持

---

## 二、选项对比

| 方案 | 复杂度 | 安全性 | 用户体验 | 推荐度 |
|------|--------|--------|----------|--------|
| **A. 原生 LUKS 支持** | 高 | 完整密钥管理 | 安装时设密码 | ★★★★★ |
| **B. 模板化 luksopen 脚本** | 中 | 依赖外部工具 | 手动配置 | ★★★☆☆ |
| **C. 不支持，留给用户** | 低 | 无额外保障 | 事后手动加密 | ★★☆☆☆ |

---

## 三、推荐方案：A（原生支持）

### 3.1 架构变更点

```
core/partitioning.py
  ├── PartitionPlan.add_luks(layer: str = "luks2") → 新增 encrypted=True 标志
  └── execute()          → mkfs 前插入 cryptsetup luksFormat/open

core/install.py
  ├── InstallPlan         → 新增 luks_password_hint: str
  └── _grub_cmds(plan)   → add_efi_stub 挂载参数 include luks UUID

real_install.py
  └── 加密盘真写流程     → passphrase 交互式输入或环境变量注入
```

### 3.2 分区计划示例

```python
plan = PartitionPlan(
    target="/dev/sda",
    layout="wipe",
    boot_mode="uefi",
    root_fs="ext4",
    encrypted=True,           # 新增
    luks_version="luks2",     # 默认 LUKS2
    luks_pbkdf="argon2id",    # 防暴力破解
)
```

生成的命令序列：
```bash
# 1. 创建 LUKS 容器
cryptsetup luksFormat --type luks2 --pbkdf argon2id /dev/sda2

# 2. 打开映射
cryptsetup open /dev/sda2 encrypted_root

# 3. 在映射上 mkfs
mkfs.ext4 /dev/mapper/encrypted_root

# 4. 挂载到 /mnt
mount /dev/mapper/encrypted_root /mnt
```

### 3.3 grub.cfg 注入

```
linux /vmlinuz root=/dev/mapper/encrypted_root ro cryptdevice=UUID=<uuid>:encrypted_root
```

---

## 四、安全考虑

| 风险 | 缓解措施 |
|------|----------|
| 密码强度不足 | 强制最少 12 字符 + 复杂度校验（正则：字母数字混合） |
| 内存残留 | chroot 完成后 shred /etc/crypttab 临时文件 |
| 恢复困境 | 提供 recovery key 导出选项（Base64 编码写入 USB） |
| TPM 集成 | Phase 4 考虑绑定 TPM 自动解锁（需 shirudo 就绪） |

---

## 五、实施计划

### Phase 3a: 基础支持（预计 3 天）
- [ ] `partitioning.py` 增加 encrypted flag 与 luks_version 参数
- [ ] `install.py` 生成 cryptsetup + mkfs 命令序列
- [ ] `real_install.py` 支持交互模式录入 passphrase
- [ ] 单元测试：`tests/test_luks_plan.py`（合成盘验证）

### Phase 3b: 增强功能（预计 2 天）
- [ ] Recovery key 导出（USB 介质写入）
- [ ] systemd-boot 兼容路径（EFI stub loading）
- [ ] GRUB2 CRYPTODISK 模块集成（密码提示在 bootloader 层）

### Phase 3c: 生产验证（等待 Phase 2 环境）
- [ ] QEMU 实测：加密盘引导 + unlock 流程
- [ ] 真实硬件：不同主板 BIOS 兼容性测试

---

## 六、不做事项（明确排除）

- ~~LUKS1 向后兼容~~ — 仅支持 LUKS2，淘汰旧版本
- ~~网络解锁（network-crypt）~~ — 超出安装器职责边界
- ~~多密钥槽管理 UI~~ — Phase 4 或 external tool（如 `luksmeta`）

---

## 七、相关议题

- [ ] LUKS 与 btrfs subvolume 的嵌套关系？（建议先支持 ext4 only）
- [ ] Swap 分区是否也加密？（建议默认加密，可选关闭以提升休眠性能）
- [ ] 与现有 `peripheral.py` 外设检测的联动？（UKE key 设备识别）

---

*决策人：待定（需团队评审）*  
*最后更新：2026-12-02*
