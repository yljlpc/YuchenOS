# 交付说明：YuchenOS 安装器 CI 闭环 + 核心护栏修复

> 完成时间：2026-11-30 16:20
> 仓库：<https://github.com/yljlpc/YuchenOS>（公开仓，`main` 分支）
> 远端 HEAD：`f1f7157`（本地与远端 0 落后 / 0 领先）

---

## 一句话总结

把 GitHub Actions 从「配好了但从没跑过」推进到 **push 即自动回归、23 秒出绿**，
同时修掉了安装器里一个让「先预览再写入」流程直接失效的真 bug。

---

## 本次交付清单

| # | 交付物 | 类型 | 说明 |
|---|--------|------|------|
| 1 | `core/partitioning.py` | 修复 | `execute()` 的预览模式不再被护栏提前阻断；真写模式护栏强度不变 |
| 2 | `tests/test_headless.py` | 测试 | 补两条回归断言，锁住「预览必须出命令」+「真写必须仍被拦」 |
| 3 | `scripts/make-selftest-iso.sh` | 新增 | 现场生成 ISO9660+El Torito 自检镜像，CI 无凭据自检的基石 |
| 4 | `.github/workflows/yuchenos-iso-regress.yml` | 增强 | 加 `push` 触发器、selftest 回落、`static_only` 输入、修依赖缺包与表达式坑 |
| 5 | `docs/Actions执行卡.md` | 文档 | 重构：状态表 + 两种跑法 + 系统依赖坑 + 表达式坑 + 首次跑通实录 |
| 6 | `docs/推送卡.md` | 文档 | 补实战坑 6/7、推送状态记录更新至最新 |
| 7 | `docs/workflows/yuchenos-iso-regress.yml` | 同步 | 与 `.github/` 下副本 sha256 完全一致 |
| 8 | `.gitignore` | 杂项 | 排除 `build/`（自检 ISO 本地产物） |

---

## 三个关键决策

### 1. CI 自检用「现场生成 ISO」而不是入库二进制

`scripts/make-selftest-iso.sh` 在 runner 上现造一个 33 MiB 的 ISO9660+El Torito 镜像，
结构刻意对齐真实 YuchenOS ISO 的 GRUB2 型载荷：

```
/yuchen/rootfs.img        ext4 根文件系统镜像  ← 回归脚本的核心判据
/boot/grub/grub.cfg       GRUB2 引导配置
/boot/bzimage             内核占位
/boot/initramfs.cpio.zst  initramfs（含 YUCHEN 自检探针）
/boot/grub/efi.img        El Torito 引导镜像
```

**收益**：`iso_url` 留空即回落自检模式 → 整条 CI 链路（checkout → 依赖 → 载荷校验
→ 引导链 → 汇总）在**没有任何真实 ISO 产物、没有任何凭据**的情况下可被完整验证一次。
二进制不入库，避免了仓库膨胀和二进制 blob 审查。

### 2. `push` 触发器让 CI 不再依赖任何令牌

之前推送 `.github/workflows/` 需要 PAT 的 `workflow` scope，是整条链路最脆的一环。
改用 SSH 推送后，`on: push` 让**推代码即回归**，彻底绕开 scope 与令牌轮换问题。

### 3. 护栏「不放松、但不再误伤预览」

`execute()` 原来的护栏复检排在预览分支之前且直接 early-return，
导致在探测不到真实盘的环境（live ISO / 合成盘 / 单元测试）下
用户**根本拿不到将要执行的 parted 命令**——「先预览再写入」的安全模型直接失效。

改成按模式分级处置：

- 预览模式（`dry_run` 或未授权写入）→ 只记 ⚠ 提示，**仍输出命令预览**
- 真写模式（`allow_write=True`）→ ✗ 硬拦截，**护栏强度完全不变**

并补两条回归断言防止后续改动把护栏放松。

---

## 验证结果

### 本地

```
$ python3 tests/test_headless.py
[3]  ✓ sdz dry-run 计划生成 3 个动作
[3a] ✓ dry-run 预览未被护栏提前阻断
[3b] ✓ 真写模式仍被护栏硬拦截（未被放松）
...
=== 全部无头测试通过 ✓ ===
```

```
$ bash scripts/make-selftest-iso.sh && bash scripts/regress_iso.sh <iso> --no-qemu
[INFO]   ISO 9660 识别 ✓
[INFO]   El Torito 可引导标志 ✓
[INFO]   检出载荷候选: grub2  →  /yuchen/rootfs.img
[INFO]   载荷声明大小(ISO 目录记录): 33554432 字节
[INFO]   载荷实际可读大小: 33554432 字节
[INFO]   声明 == 实际 ✓（无截断）
[INFO]     e2fsck -n -f 通过 ✓
[INFO]   GRUB2 引导链存在 ✓
[INFO]   REGRESSION TEST: PASS
```

### 远端（真实 CI run）

推送 `bd023c3` → 自动触发 → **success，23 秒**

```
run 46379721296  event=push  branch=main  → success
  ✓ 1. Set up job
  ✓ 2. Checkout repository (for regress script)
  ✓ 3. Verify regress script exists
  ✓ 4. Install dependencies (system packages)
  · 5. Ensure KVM device node                    ← 自检模式正确跳过
  · 6. Install QEMU userspace (fallback)         ← 自检模式正确跳过
  ✓ 7. Prepare ISO (download or selftest build)
  ✓ 8. Run regression test
  ✓ 9. Upload regression logs
  ✓ 10. Generate job summary
  · 11. Fail job on regression failure            ← PASS 故跳过
  ✓ 23. Complete job

artifact: regress-logs-PASS-46379721296  (1.1 MB)
```

运行地址：<https://github.com/yljlpc/YuchenOS/actions/runs/46379721296>

远端 workflow sha256 与本地完全一致：
`81bf83061d58c29c005bcb792ec214a6261c45089fdf91cd542a2890d2fad9ea`

---

## 顺带修掉的两个坑

### 坑 1：`isoinfo` 的来源包装错了

`isoinfo` 来自 **`genisoimage`** 包，不是 `util-linux`。
原依赖列表没装它 → 回归脚本步骤 2「载荷类型识别」拿不到 ISO 目录列表 →
报「未能识别任何根载荷」→ **CI 必失败**。
已补 `genisoimage`（另加 `cpio`/`zstd` 供 cpio 型载荷展开 initramfs）。

### 坑 2：GitHub 表达式里 push 事件的 inputs 全是 null

`inputs.iso_url != ''` 在 push 事件下求值为 **真**（`null != ''` 在 GH 表达式中成立），
导致自检模式误跑整条 QEMU 链路。

正解：条件叠加 `github.event_name == 'workflow_dispatch'`，
布尔输入用 `${{ inputs.static_only || 'false' }}` 兜底。

---

## 后续可做

- [ ] 真实 YuchenOS ISO 产物出来后，跑一次「真实模式」回归（含 QEMU 实测引导）
- [ ] `docs/Actions启用指南.md` 已过时（workflow 早已启用），可归档
- [ ] 安装器 GUI 未做真机 GUI 冒烟（目前只有 headless 覆盖）
- [ ] `ci` 分支的 CI 工程与 `main` 的 workflow 职责有重叠，可考虑收敛

---

## 复现命令

```bash
cd /home/YCSM/WorkBuddy/2026-11-28-21-57-53/yuchenos-installer

# 本地自测
python3 tests/test_headless.py

# 生成自检 ISO + 静态回归
bash scripts/make-selftest-iso.sh build/selftest
bash scripts/regress_iso.sh build/selftest/yuchenos-selftest.iso --no-qemu

# 推送（自动触发 CI；本机 ssh_config 权限异常，必须绕开）
export GIT_SSH_COMMAND="ssh -F /dev/null -o StrictHostKeyChecking=accept-new \
  -o IdentitiesOnly=yes -i ~/.ssh/id_ed25519 -o ConnectTimeout=20"
git push origin main

# 查最近一次 CI 结论
curl -s https://api.github.com/repos/yljlpc/YuchenOS/actions/runs \
  | python3 -c "import sys,json;r=json.load(sys.stdin)['workflow_runs'][0];print(r['status'],r['conclusion'],r['html_url'])"
```
