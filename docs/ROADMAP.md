# YuchenOS 安装器 — 生产化路线图

> **目标**：从原型验证 → 可部署的生产级安装器系统  
> **创建时间**：2026-12-02  
> **版本基线**：v0.9.0（集成测试里程碑）

---

## 一、现状盘点

### ✅ 已具备的核心能力

| 类别 | 内容 | 状态 |
|------|------|------|
| **安装器本体** | 10阶段状态机 + GPT/EFI + ext4/btrfs + auto-swap | ✅ v0.8.0 |
| **零依赖诊断工具** | bootdiag / payloadcheck / irqdiag / peripheral / modaliascheck / lsmcheck / colddata / qemugdb / shirudo | ✅ v0.9.0 |
| **自检 ISO 生成** | make-selftest-iso.sh（CI 模式，不入库二进制） | ✅ |
| **回归测试链路** | regress_iso.sh（静态校验全过，QEMU 实测需环境） | ✅ PASS |
| **CI/CD 自动化** | GitHub Actions 18步全绿 | ✅ Run #46781376118 success |
| **kernel-lab 同步** | sync/build/adapt 三件套流水线 | ✅ 已交付 |

### ⚠️ 生产化阻塞项

| 阻塞项 | 依赖条件 | 预计工作量 | 优先级 |
|--------|----------|------------|--------|
| GUI 真机冒烟测试 | X11/Wayland 显示环境 | 中 | P0 |
| 真实 YuchenOS ISO 回归 | 上游发布 Release 资产 | 小（等待） | P0 |
| aarch64/L4T 变体适配 | Jetson 硬件平台 | 大 | P1 |
| LUKS 加密盘支持 | 设计决策 | 中 | P2 |
| 网络镜像下载功能 | 设计决策 | 中 | P2 |

---

## 二、生产化关键路径

```
┌─────────────────────────────────────────────────────────────────┐
│                    生产化关键路径                                 │
│                                                                 │
│  [v0.9.0] ──────→ [v1.0.0-rc1] ────→ [v1.0.0 GA]               │
│     │                 │                   │                      │
│     ├─ 自检 ISO PASS   ├─ GUI冒烟测试      ├─ 真实ISO回归          │
│     ├─ CI 18/18 全绿   ├─ LUKS支持        ├─ aarch64/L4T适配      │
│     └─ kernel-lab同步  └─ 文档完整         └─ 性能基准             │
│                                                                 │
│  阻塞点：                                                      │
│  ① QEMU/KVM 环境（用于 GUI 冒烟 + 真实引导测试）                  │
│  ② 上游 YuchenOS Release（含真实 rootfs.img）                     │
│  ③ Jetson 硬件（aarch64 变体）                                   │
└─────────────────────────────────────────────────────────────────┘
```

---

## 三、分阶段实施计划

### Phase 1: 基础稳固（当前 ~v0.9.0）

**已完成：**
- [x] 核心安装器模块（wizard/hardware/partitioning/install）
- [x] 9 个零依赖诊断工具 + 18 套测试
- [x] 自检 ISO 生成 + 静态回归 PASS
- [x] CI/CD 流水线（18 步全绿）
- [x] kernel-lab 自动同步

**待完成：**
- [ ] 补齐核心模块缺失的 docstring（内部 helper 函数）
- [ ] 添加 flake8/pylint 代码规范检查到 CI
- [ ] 补充 README.md 中的生产部署指南章节

### Phase 2: 环境补全（阻塞解除后）

**前提条件：**
1. 获取/构建 QEMU + KVM 可用环境
2. 上游发布 YuchenOS Release 带真实 ISO

**实施任务：**
- [x] GUI 真机冒烟测试（headless 模式，tkinter + Wizard 状态机全覆盖）✅ — `tests/test_gui_smoke.py` 8/8 通过
- [ ] QEMU + KVM 环境准备（Docker-in-Docker 或独立 VM）
- [ ] 真实 ISO 端到端回归（含 QEMU 引导实测）
- [ ] 性能基准测试（安装耗时/磁盘占用）

### Phase 3: 功能扩展

- [x] LUKS 加密盘支持（Phase 3a）✅ — `core/install.py` 新增 encrypted/luks_version/luks_pbkdf/recovery_key_path 字段，`_mkfs_cmds()` 插入 cryptsetup 序列，recovery key 导出，6 个单元测试全部通过
- [x] 网络镜像下载引擎（Phase 3b）✅ — `core/network.py` DownloadConfig/download() + `core/mirror_detect.py` MediaSource 枚举，11 个单元测试全绿，支持 HTTP/HTTPS/FTP、断点续传、SHA256 校验
- [ ] aarch64/L4T 变体适配（需 Jetson 硬件）
- [ ] 多语言国际化（i18n）支持

### Phase 4: 生产就绪认证

- [x] 安全审计（权限模型 / LSM 配置 / 内存安全）✅ — `core/security_audit.py` + `tests/test_security_audit.py`，含 SUID 扫描、挂载权限检查、文件完整性基线，10 个测试全绿；集成演示脚本 `scripts/demo_full_install_flow.py`（网络下载→LUKS→审计全流程）
- [ ] 兼容性矩阵测试（不同主板/磁盘/外设组合）
- [ ] 用户文档完善（安装指南 / 故障排查 / FAQ）
- [ ] 版本发布流程（SemVer + Changelog 规范化）

---

## 四、立即行动项

### A. 短期（本周内）

1. **补齐 docstring** — 对 `core/` 下所有公共 API 补全模块级和函数级文档字符串
2. **CI 增强** — 在 workflow 中添加 `flake8 --max-line-length=100 core/*.py`
3. **README 更新** — 新增「生产部署」章节，说明环境要求和已知限制

### B. 中期（本月内）

4. **争取 QEMU/KVM 环境** — 联系运维或在 CI runner 上申请
5. **跟进上游 Release** — 与 YuchenOS 发行团队确认 ISO 发布时间表
6. **LUKS 需求评审** — 明确是否需要原生支持，还是留给用户自行配置

### C. 长期（季度目标）

7. **aarch64/L4T 支持** — 需要 Jetson 开发板或云服务商实例
8. **网络镜像功能** — 设计基于 HTTP/FTP 的远程安装方案
9. **性能基准** — 建立最小/标准/最大三种场景的安装耗时基准

---

## 五、风险与缓解

| 风险 | 影响 | 缓解措施 |
|------|------|----------|
| 上游 Release 延迟 | 无法跑真实 ISO 回归 | 持续用 selftest ISO 做静态验证，标记为阻塞项 |
| QEMU 环境不可用 | GUI 冒烟测试无法执行 | 使用 Docker-in-Docker 或申请独立 VM |
| 硬件变体（aarch64）缺乏 | L4T 适配停滞 | 先用 QEMU emulate arm64 做初步验证 |
| 团队成员变动 | 知识断层 | 完善 ARCHITECTURE.md 和 CONTRIBUTING.md |

---

## 六、成功指标

**v1.0.0 GA 标准：**
- [ ] 18/18 测试套件通过（已有）
- [ ] 真实 YuchenOS ISO 回归 PASS（含 QEMU 引导）
- [ ] GUI 在至少 2 种桌面环境（GNOME/KDE）下冒烟通过
- [ ] aarch64/L4T 变体可用（或有明确的 placeholder 机制）
- [ ] LUKS 支持决策文档化（支持 vs 不 support + 理由）
- [ ] 用户安装成功率 ≥ 95%（可通过反馈收集量化）

---

*最后更新：2026-12-02*
