# 一页纸执行卡：启用 GitHub Actions workflow

> 目标：把 `yuchenos-iso-regress.yml` 落到远端 `main` 的 `.github/workflows/`，
> 让仓库 Actions 页签出现 `YuchenOS ISO Regression Test`。
>
> **当前状态（2026-11-30 16:13 更新）**：✅ **已启用且已跑通，无需任何手动操作。**
>
> | 项 | 值 |
> |----|-----|
> | 远端 `main` | `bd023c3` |
> | workflow 数 | 1，state = `active` |
> | 首次自动触发 | run `46379721296`（event=`push`）→ **success**，耗时 23 秒 |
> | 运行地址 | <https://github.com/yljlpc/YuchenOS/actions/runs/46379721296> |
> | 远端内容校验 | sha256 与本地完全一致 = `81bf83061d58c29c005bcb792ec214a6261c45089fdf91cd542a2890d2fad9ea` |
>
> 下面第二~四节是**当时的启用路径记录**（留档备用；路线 ④ SSH 推送是当时实际用的那条），
> 日常使用直接看**第一节的「两种跑法」**。

---

## 一、日常怎么用（现在起只需要这两种）

### 跑法 A：什么都不做 —— 改代码自动回归

`main` / `ci` 分支上只要动了下面任一路径，GitHub 自动触发回归：

```
scripts/**   core/**   gui/**   tests/**   .github/workflows/**
```

推送即回归，无需任何令牌、无需任何凭据。

### 跑法 B：手动触发真实 ISO 回归

1. 打开 <https://github.com/yljlpc/YuchenOS/actions>
2. 左侧点 **YuchenOS ISO Regression Test** → 右侧 **Run workflow**
3. 填 `iso_url`（真实 ISO 的下载链接）、`iso_sha256`（强烈建议填）
4. 需要时调 `timeout_sec` / `mem_mb`；只想跑静态校验就勾 `static_only`
5. 点绿色 **Run workflow**

**`iso_url` 留空 = 自检模式**：CI 会现场生成一个自检 ISO，跑完整条静态校验链路，
23 秒出结果。这是验证「CI 链路本身没坏」的最快方式。

---

## 二、当初找不到入口的原因（历史留档）

你截图的页面是 `https://github.com/yljlpc/YuchenOS/actions/new`，
显示的是**首次配置引导页**（"Get started with GitHub Actions"）。

**左侧不会出现 "New workflow" 按钮**——那是"仓库已有 workflow"之后的界面。
真正的入口是**页面正文里那行蓝色小字**：

> **Skip this and set up a workflow yourself →**

位置：标题 `Get started with GitHub Actions` 下方，
说明文字 "…Select a workflow to get started." 的后面。**截图里已经有它了**，只是不显眼。

等效直达 URL（直接粘贴到浏览器地址栏）：

```
https://github.com/yljlpc/YuchenOS/actions/new?workflow_name=yuchenos-iso-regress
```

---

## 三、启用路径：四条路，按"省事程度"排序（历史留档）

> 实际走的是**路线 ④ SSH 推送**——一次配置，长期受益，完全绕开 PAT 的 scope 限制。

### 路线 ①：给现有令牌补勾 workflow scope（最推荐，不用换令牌、不用粘贴）

**前提**：你手上那个 classic PAT 还没删。如果已经删了，走路线 ②。

1. 打开 <https://github.com/settings/tokens> → **Tokens (classic)** 标签
2. 点进你那个令牌（Note 名与用途对应的那个）
3. **勾上 `workflow` 复选框**（当前只有 `repo`）
4. 页面底部点 **Update token**

> **令牌字符串（`ghp_...`）值不变、立即生效**——所以**不需要重新生成、不需要再发一次**。

然后推：

```bash
cd /home/YCSM/WorkBuddy/2026-11-28-21-57-53/yuchenos-installer
git checkout enable-actions          # 该分支已含 .github/workflows/yuchenos-iso-regress.yml
git push https://yljlpc:<令牌>@github.com/yljlpc/YuchenOS.git HEAD:main
git checkout main
```

`enable-actions` 分支与 `main` 的差异**只有 workflow 这一个文件**（262 行新增），
文件 sha256 = `8e2206d71a85898ab1e80b4c64c6fc3c5e42b7a8b244bc9e9c5d5ff4ebe6a11b`，与 `docs/workflows/` 副本一致，未删改。

### 路线 ②：新建一个带 workflow scope 的令牌

- classic PAT：`Settings → Developer settings → Tokens (classic) → Generate` → 勾 **`repo`** + **`workflow`**
- fine-grained：`Contents: Read and write` + **`Workflows: Read and write`**

推送命令同路线 ① 末尾。

### 路线 ③：网页新建（完全不用命令行，也不用令牌）

1. 打开 <https://github.com/yljlpc/YuchenOS/actions/new>
2. 点正文里的 **"Skip this and set up a workflow yourself →"**
3. 文件名填 `yuchenos-iso-regress`（路径应为 `.github/workflows/yuchenos-iso-regress.yml`）
4. 编辑器里 `Ctrl+A` → `Delete` 清空模板，然后粘贴完整内容
5. 右下角 **Commit changes** → 提交到 **main**

内容来源（任选，都是完整 261 行）：

```bash
# 方式 1：本地
cat /home/YCSM/WorkBuddy/2026-11-28-21-57-53/yuchenos-installer/docs/workflows/yuchenos-iso-regress.yml

# 方式 2：浏览器直接打开 → Ctrl+A / Ctrl+C
# https://raw.githubusercontent.com/yljlpc/YuchenOS/main/docs/workflows/yuchenos-iso-regress.yml
```

### 路线 ④：SSH 推送（一次配置，长期受益，完全绕开 scope）

GitHub 的 workflow scope 限制**只作用于 OAuth/PAT 通道**，SSH 账号密钥不经过 scope 检查。

本机公钥（贴到 <https://github.com/settings/keys> → **Authentication keys**）：

```
ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAICqCKnRfJVFjj+c/sDnhlInD6vl+LusfAYLQB8zGbqqk yuchen-bot@local
```

指纹：`SHA256:87tOgRgFT5A2FgnmgeO03KeBD1YJpmocmPd6bfZ+NiM`

```bash
cd /home/YCSM/WorkBuddy/2026-11-28-21-57-53/yuchenos-installer
git checkout enable-actions
git push git@github.com:yljlpc/YuchenOS.git HEAD:main
git checkout main
```

> 实测：`github.com:22` 端口**可达**，本机密钥存在；当前 `ssh -T git@github.com` 返回
> `Permission denied (publickey)` —— 说明**只差把公钥加到 GitHub 账号**这一步。
> 注意本机 `/etc/ssh/ssh_config.d/20-systemd-ssh-proxy.conf` 权限异常会让 ssh 客户端报错，
> 绕过用 `ssh -F /dev/null`（不影响 git push）。

---

## 四、验证是否成功

```bash
# 1) 远端 workflow 列表（应 total_count = 1）
curl -s https://api.github.com/repos/yljlpc/YuchenOS/actions/workflows \
  | python3 -c "import sys,json;d=json.load(sys.stdin);print(d.get('total_count'));[print(' ',w['name'],w['path']) for w in d.get('workflows',[])]"

# 2) 网页确认
#    https://github.com/yljlpc/YuchenOS/actions  → 左侧应出现
#    "YuchenOS ISO Regression Test" + "Run workflow" 按钮
```

---

## 五、workflow 运行机制

| 项 | 值 |
|----|-----|
| 名称 | YuchenOS ISO Regression Test |
| 触发 | **① 自动**：`push` 到 `main`/`ci`，且改动命中 `scripts/**`、`core/**`、`gui/**`、`tests/**`、`.github/workflows/**`<br>**② 手动**：Actions → Run workflow |
| 手动输入 | `iso_url`（**留空 = 自检模式**）、`iso_sha256`（可选，强烈建议）、`timeout_sec`（默认 120）、`mem_mb`（默认 2048）、`static_only`（默认 false，仅静态校验跳过 QEMU 实测） |
| 两种模式 | **自检模式**：现场生成自检 ISO → 静态校验（秒级，无需凭据）<br>**真实模式**：下载 ISO → 校验 SHA256 → 静态校验 → QEMU 实测引导 |
| 流程 | checkout（`path: repo`）→ 装依赖 → *[真实模式才]* 探测 `/dev/kvm`、装用户态 QEMU → 准备 ISO（下载 or 生成）→ 跑 `regress_iso.sh` → 上传日志 artifact → 生成 Job Summary → 失败则标红 |
| 加速 | GH Actions 的 `ubuntu-latest` 自带 KVM；缺失时回退用户态 QEMU（TCG，慢很多） |
| 超时 | 30 分钟（`timeout-minutes: 30`） |

### 依赖的仓库内脚本（已确认在远端 main 上）

- `scripts/regress_iso.sh` — 回归主脚本
- `scripts/make-selftest-iso.sh` — **生成自检 ISO**（自检模式用，CI 现场生成，不入库二进制）
- `scripts/kvm-node-setup.sh` — KVM 节点探测/修复
- `scripts/qemu-userspace-install.sh` — 无 root 时安装用户态 QEMU

### 依赖的系统包（踩过的坑）

```bash
genisoimage xorriso e2fsprogs cpio zstd util-linux coreutils curl file
qemu-system-x86 qemu-system-data seabios ipxe-qemu vgabios
```

> ⚠ **`isoinfo` 来自 `genisoimage` 包，不是 `util-linux`。**
> 缺了它 → 回归脚本步骤 2「载荷类型识别」拿不到 ISO 目录列表 →
> 报「未能识别任何根载荷」→ **误判 FAIL**。旧版依赖列表就漏了这个包。

### 两个容易踩的表达式坑

| 坑 | 现象 | 正解 |
|----|------|------|
| `inputs.iso_url != ''` | push 事件下 `inputs.*` 求值为 `null`，而 GH 表达式里 `null != ''` 为 **真** → push 时误跑 QEMU 链路 | 叠加 `github.event_name == 'workflow_dispatch'` |
| `inputs.static_only` 直接当字符串用 | push 事件下为 `null`，渲染行为不稳定 | `${{ inputs.static_only \|\| 'false' }}` |

workflow 的查找逻辑（已与实际布局核对一致）：

```bash
ls -la repo/scripts/regress_iso.sh || ls -la repo/regress_iso.sh
```

### 预留的触发方式

文件内已以注释形式预留，取消注释即生效：

```yaml
# release:
#   types: [published]
```

```yaml
# workflow_call:
#   inputs:
#     iso_url: { required: false, default: '' }
```

---

## 五之二、首次跑通实录（2026-11-30）

推送 `bd023c3` 后自动触发，**23 秒完成**：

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
  ✓ 22. Post Checkout repository
  ✓ 23. Complete job

artifact: regress-logs-PASS-46379721296  (1.1 MB)
```

验证命令：

```bash
# 看最近一次 run 结论
curl -s https://api.github.com/repos/yljlpc/YuchenOS/actions/runs \
  | python3 -c "import sys,json;r=json.load(sys.stdin)['workflow_runs'][0];print(r['status'],r['conclusion'],r['html_url'])"

# 看每个 step 的结论
curl -s https://api.github.com/repos/yljlpc/YuchenOS/actions/runs/<run_id>/jobs \
  | python3 -c "
import json,sys
for j in json.load(sys.stdin)['jobs']:
    for s in j['steps']:
        print(('✓' if s['conclusion']=='success' else '·'), s['name'])
"
```

---

## 六、收尾（别忘）

- 用完的令牌在 <https://github.com/settings/tokens> 点 **Delete**（classic PAT 的吊销按钮叫
  **Delete**，不叫 Revoke）
- 旧的只读令牌（`ghp_Yi4o...`、`eddD...`）一并清理
- 本轮推送用过的 `ghp_9HNe...` **已失效（401 Bad credentials）**，无需再管
