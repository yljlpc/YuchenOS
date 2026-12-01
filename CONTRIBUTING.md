# YuchenOS 安装器 — 贡献指南

> 这不是通用模板，是针对本项目的**硬约束清单**。违反任一条会被 CI 拦截或在回归测试里踩坑。

## 一、核心铁律（违反即拒）

### 1. 零依赖——安装介质常年缺包
所有 `core/*.py` **只能用 Python 标准库**（`os/re/struct/fnmatch/json/argparse/dataclasses/shutil`）。禁止：
- `import pyusb / libkmod / pyudev / psutil ...`
- `subprocess.run(["debugfs", ...])` / `e2fsck` / `isoinfo`（这些工具安装介质上普遍缺失）
- shell out 到外部不可控二进制

如果必须用外部工具（比如 `xorriso`、`mkfs.ext4`），只能在 **`scripts/` 下的 bash 脚本**里用，并附清晰的 apt-install 提示；core 模块一律保持纯 Python stdlib。

### 2. 合成输入，不依赖真实硬件
每个新模块必须配套 **`tests/test_<name>.py`**，用内存构造的合成数据驱动（合成 `/proc` 树、fake sysfs、手工 ext4 superblock blob 等）。**不能**假设 `lsblk`、`/dev/kvm`、真实 USB 设备存在。
- 失败场景：「CI runner 没 KVM / 没真实盘 / 是 Docker-in-Docker」时仍能跑绿。
- 真机验证单独做冒烟（不是自测的任务）。

### 3. CI 自检步必须与测试文件数量同步
**18 个 `test_*.py` ↔ 18 个 CI 自检 step ↔ verdict 聚合全部 success。**
新增模块时：
- 必加 `tests/test_<x>.py`
- 必在 `.github/workflows/yuchenos-iso-regress.yml` 补一个 `Self-test: <name>` step
- 必在 verdict 步的 `steps.<id>.outcome` 判断里加一行

缺一即等于"新模块未进 CI"，会悄悄放过坏代码。

---

## 二、模块设计规范（每加一个 core 模块都要对照）

### 2.1 数据类 + 函数分离
```python
@dataclass
class XxxReport:          # 结果数据结构（可序列化）
    ...

def probe_real(...) -> XxxProbe:   # 探实际系统的薄壳（读文本即可）
    ...

def assess(p: XxxProbe) -> XxxReport:    # 纯函数判定逻辑
    ...
```
判定时 **不要 inline 文件系统访问**——用 `probe_*` 拿到结构化数据再喂给 `assess()`，这样测试可以直接传合成的 Probe 对象，不需挂载真 /sys。

### 2.2 CLI 入口统一用 argparse，输出双态
```bash
# 人可读报告
python3 -m core.<name> [args]

# 机器消费（KEY=VALUE 契约）
python3 -m core.<name> [args] --shell
```
--shell 输出键名大写、值不含换行、缺失字段输 `-` 或 `0/1`。CI/job summary 按这套规约抓字段。

### 2.3 退出码约定
| 返回值 | 含义 |
|--------|------|
| `0` | 正常 / OK / HEALTHY / PASS |
| `1` | 发现问题 / OVER_CAPACITY / FATAL_TRUNCATION / HIGH_RISK / FAIL |
| `2` | 用法错误 / 输入非法（缺参数、容量为 0、档位名未知等） |

体检类任务（peripheral / shirudo / colddata / irqdiag / iso_packcheck）**成功本身返回 0**，只在发现高风险/超容量时才返回 1。别把"体检完就报错"当常态。

### 2.4 模块注释顶部必须包含
```python
"""
core/<name>.py — <一句定位>
================================================================
回答问题：<这个模块最终回答哪一个问题？>

设计原则：
1. 零依赖（只读 XXX，不调 YYY）
2. 证据链（每条结论指回具体事实/行号）
3. <反误判纪律，如有>

CLI: python3 -m core.<name> [--shell]
退出码: 0=OK  1=FAIL  2=用法错误
"""
```

---

## 三、测试契约

### 3.1 测试文件命名
`tests/test_<module_name>.py` —— **必须与模块同名**，CI step id 也是 `st_<module_name>`。

### 3.2 必须覆盖的场景（自检）
| 场景 | 示例 |
|------|------|
| 正常路径 | 给出合法输入，期望特定 verdict |
| 边界/异常 | 空输入、容量 0、魔数不符、路径不存在 |
| 反误判 | 无关字符串不该命中该规则（OOM_KILL vs cgroup limit 这种历史坑） |
| shell 契约 | `--shell` 输出的 KEY 必须齐全 |
| CLI 退出码 | `HEALTHY→0, FATAL→1, BAD_ARG→2` |

### 3.3 不要用 pytest / unittest
本项目约定：**直接 `python3 tests/test_xxx.py` 跑**。main() 里 print + sys.exit。原因是安装介质上 pip install pytest 不一定有，但 Python 解释器永远在。

### 3.4 多步操作建议拆开
每个子功能一个 `def test_xxx():`，最后 main() 里逐个调。**不要**用一个超大测试函数把所有 case 打包——CI 日志里看不出哪个失败了。

---

## 四、Commit Message 格式（Conventional Commits 变体）

```
<type>(<scope>): <subject>
```

**type 只有这几类**（不要发明新 type）：
- `feat`: 新功能（core 模块 / 新增测试 / GUI 新阶段）
- `fix`: 修 bug
- `chore`: 工程物料（README / Makefile / CI step / docs 归档 / 分支收敛）
- `refactor`: 重构（无行为变化）
- `docs`: 文档变更
- `test`: 仅测试文件变动

**scope**（可选）: `packdiag` / `qemugdb` / `shirudo` / `modalias` / `ci` / `guard` 等模块名或子域。

**subject**: 中文简述，动词开头，不加句号。

### 正面示例
```
feat(diag): Shirudo eBPF 就绪度检查器（形态A，零依赖）
feat(pack): ISO 打包侧预检 iso_packcheck（把 7.4.0-rc4 截断缺陷前移到 xorriso 之前）
chore(ci+docs): CI 自检步补齐 18/18 + 归档过时 Actions 文档 + ci 分支收敛结论
feat(modalias): 扩展 PCI / platform MODALIAS 构造器
fix(hardware): VFS 三层护栏 regex fallback 误把字符设备当整盘
```

### 负面示例（不要这么做）
```
wip                                  ← 别留 wip commit，squash 干净再推
fix 一些 bug                         ← 太模糊，不知道动了啥
[Feature] Add xxx                    ← 方括号是旧式写法，已弃用
feat: update readme                  ← lowercase subject，scope 缺失
```

---

## 五、推送与 CI 触发

### 5.1 push main → 自动触发 CI
paths 命中规则：`scripts/** core/** gui/** tests/** .github/workflows/**` 任一变动即触发。
纯 `docs/` / `README.md` 不动 CI。

### 5.2 推送 workflow 必须走 SSH
本机 `/etc/ssh/ssh_config.d/20-systemd-ssh-proxy.conf` 权限异常，GitHub Token 不通过 scope 绕过：
```bash
GIT_SSH_COMMAND="ssh -F /dev/null -o StrictHostKeyChecking=accept-new \
  -o IdentitiesOnly=yes -i ~/.ssh/id_ed25519 -o ConnectTimeout=20" \
  git push origin main
```
详见 [`docs/推送卡.md`](./docs/推送卡.md)。

### 5.3 远端只剩 main
`origin/ci` 已在 2026-12-01 收敛删除（当时误判为废弃，后核查出 12 个独有文件并已捞回 main）。**不要在本地再建 ci 分支**，所有分支工作直接在 main 上做。

---

## 六、常见坑速查表（都是前人踩过的）

| 现象 | 根因 | 应对 |
|------|------|------|
| payloadcheck 初版 ext4 字段偏移全错 | s_blocks_count 写到 offset 0 而非 @4；魔数写成 0x53EF 而非 0xEF53 | 靠造真实 16MiB ext4 + 砍到 8MiB 实测才核对出来 |
| qemugdb 连不上 gdbstub | QEMU `-s` = `-gdb tcp::1234`（两个冒号），初版写成三冒号 | 见 core/qemugdb.py docstring |
| hardware.py regex 把 /dev/urandom 当整盘 | fallback 到原始 dev_name，没区分字符/块设备 | 修为：只统计认识的整块设备族，不认识跳过 |
| GH Actions `inputs.*` 在 push 时为 null 但 `null != ''` 为 True | 表达式求值陷阱 | 拿 inputs 分支判断必须叠 `github.event_name=='workflow_dispatch'` |
| systemd 彩色输出裸 grep 匹配不到 | ANSI 序列插断字符串 | 先做 ANSI 归一化 |
| CI continue-on-error 下 conclusion=success 掩盖真实失败 | `conclusion` 字段语义陷阱 | 用 `steps.x.outcome` 判断 |
| checkout `path: repo` 后脚本路径错位 | 代码落在 workspace/repo/ 子目录 | 所有跑仓库内脚本的 step 必须加 `working-directory: repo` |

---

## 七、提 PR 前的自查清单

- [ ] 新模块有配套 `tests/test_<name>.py`，直接 `python3` 跑绿
- [ ] CI 自检步已加（同 module 名的 `st_<name>`），verdict 聚合已更新
- [ ] `python3 -m core.<name> --shell` 输出 KEY 齐全、exit code 符合约定
- [ ] README / docs/ARCHITECTURE.md 已同步描述新模块
- [ ] Commit message 符合 §四 格式
- [ ] `make syntax` 全过（YAML + 所有 shell/python 语法）
- [ ] 无任何未提交的改动（`git status` clean）

---

有问题随时在 Issue 里贴 `--shell` 输出和 `git log --oneline -3`，我能快速定位。
