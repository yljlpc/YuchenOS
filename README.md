# YuchenOS CI 工程

YuchenOS ISO 的回归测试、KVM/QEMU 环境准备与 CI 物料集合。
推送后，把 `docs/workflows/yuchenos-iso-regress.yml` 复制到 `.github/workflows/` 即可驱动 ISO 回归
（GitHub 要求写入该路径的令牌带 `workflow` scope；详见 `docs/workflows/README.md`）。

## 目录结构

```
yuchenos-ci/
├── docs/workflows/
│   ├── yuchenos-iso-regress.yml   # GitHub Actions：ISO 回归（三层降级：系统包→KVM→用户态 QEMU）
│   └── README.md                  # 启用说明（workflow scope 要求 + 两种归位方式）
├── .gitlab-ci.yml                 # GitLab CI 等价配置（含三层降级 + 日志 artifact）
├── Jenkinsfile                    # Jenkins Declarative Pipeline（三层降级 + 结果判定 + 归档）
├── Dockerfile.regress             # Docker 镜像：一键跑回归（--privileged --device=/dev/kvm）
├── Makefile                       # 本地快捷入口（check-kvm / install-qemu / regress / syntax）
├── LICENSE                        # MIT
├── scripts/
│   ├── regress_iso.sh             # 主回归脚本：ISO 完整性 + 引导链 + ext4 + QEMU 实测，exit 0=PASS
│   ├── kvm-node-setup.sh          # /dev/kvm 节点诊断 + 修复（--check-only 无需 root；修复需 sudo）
│   └── qemu-userspace-install.sh  # 无 root 用户态安装 QEMU 全家桶（含固件、依赖库、启动器）
├── docs/
│   ├── KVM-QEMU安装指南.md        # KVM 节点 + 用户态 QEMU 完整操作指南（本机实测可用）
│   ├── CI_CD集成指南.md           # GitHub Actions / GitLab / Jenkins / Azure / Docker 集成方案
│   └── reports/                  # 历史诊断报告
│       ├── YuchenOS-7.4.0-rc4-ISO诊断报告.md
│       ├── 基线验证报告-1.0.0.md
│       └── 给上游的缺陷反馈.md
└── .gitignore
```

## 多平台 CI 矩阵

| 平台 | 配置文件 | 三层降级 | 触发方式 |
|------|---------|:--------:|----------|
| GitHub Actions | `docs/workflows/yuchenos-iso-regress.yml`（启用后复制到 `.github/workflows/`） | ✅ | 手动 / Release / workflow_call |
| GitLab CI | `.gitlab-ci.yml` | ✅ | 手动 / Tag `^v` |
| Jenkins | `Jenkinsfile` | ✅ | 参数化 ISO_URL |
| Azure / Drone | `docs/CI_CD集成指南.md` | ✅ | 见指南 §5 |
| Docker 通用 | `Dockerfile.regress` | ✅ | `docker run --privileged --device=/dev/kvm` |

## 本地使用

```bash
# 1) KVM 节点诊断（无需 root）
bash scripts/kvm-node-setup.sh --check-only

# 2) 用户态安装 QEMU（无需 root；产物 $HOME/qemu-user/qemu.sh）
bash scripts/qemu-userspace-install.sh "$HOME/qemu-user"

# 3) 对一个 ISO 跑回归（QEMU 自动探测：系统包 → 用户态 → 跳过）
QEMU_BIN="$HOME/qemu-user/qemu.sh" bash scripts/regress_iso.sh /path/to/YuchenOS-xxx.iso
# 0=PASS，非0=FAIL；日志在 /tmp/yuchen_regress_*/
```

## CI 使用

把 `yuchenos-ci/` 整体提交进 YuchenOS 仓库根目录后，workflow 即生效：
- 手动触发：Actions → *YuchenOS ISO Regression Test* → Run workflow → 填 `iso_url`（建议附 `iso_sha256`）
- 三层降级：系统 QEMU 可用 → 直接跑；否则 KVM 节点探测/修复；再否则用户态安装回退 TCG
- 结果：Job Summary 显示 KVM 状态、QEMU 来源；FAIL 自动标红并上传日志 artifact

## 脚本与 workflow 的路径契约

workflow checkout 到 `repo/` 子目录，脚本位于 `repo/scripts/`，回退仓库根 `repo/`。
`regress_iso.sh` 自动探测 `~/qemu-user/qemu.sh`，与 `qemu-userspace-install.sh` 默认产物路径一致。
