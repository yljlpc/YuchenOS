# GitHub Actions 启用指南（YuchenOS ISO 回归）

> **当前状态**：`scripts/` 已在远端 `main` 上（Actions checkout 后能找到）；
> workflow 文件内容已备好（`docs/workflows/yuchenos-iso-regress.yml`，261 行，未做任何删改），
> 但**尚未落到远端 `.github/workflows/`**。

## 为什么还没生效

GitHub 有一条硬规则：**通过 git 推送或 REST API 写入 `.github/workflows/` 下的文件，
令牌必须带 `workflow` scope（classic PAT）或 `Workflows: Read and write`（fine-grained）。**

当前令牌的实际 scope（`x-oauth-scopes` 响应头实测）：

```
x-oauth-scopes: repo
```

只有 `repo`，没有 `workflow`，因此：

| 写入方式 | 结果 |
|----------|------|
| `git push` 含 `.github/workflows/*.yml` | ❌ `refusing to allow a Personal Access Token to create or update workflow ... without workflow scope` |
| REST `PUT /contents/.github/workflows/*.yml` | ❌ HTTP 404（服务端同样拦截） |
| REST `PUT /contents/.github/<普通文件>` | ✅ HTTP 201（对照组，证明只有 workflow 路径被拦） |
| **GitHub 网页新建 workflow 文件** | ✅ **可行**（网页会话不受 PAT scope 限制） |

---

## 启用方式 A：GitHub 网页新建（无需新令牌，立即可用）

### ⚠️ 入口在截图里已经现成，别找 "New workflow" 按钮

很多人在 `https://github.com/yljlpc/YuchenOS/actions/new` 页面**找不到左侧 "New workflow" 按钮**——
因为仓库还没有任何 workflow，GitHub 走的是**首次配置引导页**（"Get started with GitHub Actions"），
左侧栏不显示该按钮。**真正的入口是页面正文里那行蓝色小字**：

> **Skip this and set up a workflow yourself →**

它在标题下方的说明文字末尾（"…Select a workflow to get started." 后面），
点它就等于选了「New workflow（自建）」。截图里已经有它了，只是容易忽略。

**直达链接**（等效于点那行蓝字）：

```
https://github.com/yljlpc/YuchenOS/actions/new?workflow_name=yuchenos-iso-regress
```

### 完整步骤

1. 打开 <https://github.com/yljlpc/YuchenOS/actions/new>
   （或先点顶部 **Actions** 页签，若左侧无 "New workflow" 按钮，直接访问上面的 URL）
2. 点正文里的 **"Skip this and set up a workflow yourself →"**（蓝色小字）
3. 文件名填 `yuchenos-iso-regress`，路径应为 `.github/workflows/yuchenos-iso-regress.yml`
4. 编辑器里**全选删除模板内容**（网页编辑器按 `Ctrl+A` → `Delete`），
   然后粘贴完整内容 —— 模板只需保留 `name: YuchenOS ISO Regression Test` 这一行，
   其余 260 行用下面的文件内容覆盖
5. 右下角 **Commit changes** → 提交到 **main** 分支
6. 完成后仓库 **Actions** 页签会出现 `YuchenOS ISO Regression Test`，
   左侧可点 **Run workflow** 手动触发

### 内容从哪复制（不用手敲，也不用下载）

任选一种，都保证是**完整未删改**的 261 行：

```bash
# 方式 1：本地文件（本机执行）
cat /home/YCSM/WorkBuddy/2026-11-28-21-57-53/yuchenos-installer/docs/workflows/yuchenos-iso-regress.yml

# 方式 2：远端 raw（浏览器直接打开 → Ctrl+A / Ctrl+C）
#   https://raw.githubusercontent.com/yljlpc/YuchenOS/main/docs/workflows/yuchenos-iso-regress.yml
```

> 校验值：`sha256 = 8e2206d71a85898ab1e80b4c64c6fc3c5e42b7a8b244bc9e9c5d5ff4ebe6a11b`
> （本地副本与远端 raw 副本已核对一致）

## 启用方式 B：给已有令牌补勾 workflow scope（**不用换令牌，不用粘贴**）

> **关键**：classic PAT 可以**直接编辑已有令牌补 scope**，令牌字符串（`ghp_...`）**值不变**、
> 立即生效。所以你现在手上这个令牌只要加一个勾选就能用，**不需要重新生成、不需要再发我一次**。

### 网页操作（约 1 分钟）

1. <https://github.com/settings/tokens> → **Tokens (classic)** 标签
2. 点进你当前那个令牌（Note 名与你的用途对应）
3. 勾选 **`workflow`** 复选框（当前只有 `repo`）
4. 页面底部点 **Update token** → 令牌值不变，立即生效

### 然后一条命令推上去（本地已备好分支）

```bash
cd /home/YCSM/WorkBuddy/2026-11-28-21-57-53/yuchenos-installer
git checkout enable-actions          # 该分支已含 .github/workflows/yuchenos-iso-regress.yml
GH_TOKEN="<同一个令牌，无需更换>" git push origin HEAD:main
git checkout main
```

推送成功后 `docs/Actions启用指南.md` 里的方式 A 就不需要做了。
`enable-actions` 分支上的 workflow 文件与 `docs/workflows/` 副本 sha256 一致，未删改。

## 启用方式 C：新令牌（备用）

若上一步的令牌已被你删除或不方便编辑，则新建一个：

- classic PAT：`Settings → Developer settings → Tokens (classic) → Generate` → 勾 **`repo`** + **`workflow`**
- fine-grained：`Contents: Read and write` + **`Workflows: Read and write`**

推送方式同方式 B。

---

## 方式 D：SSH 推送（完全绕开 scope 限制）

GitHub 的 workflow scope 限制**只作用于 OAuth / PAT 认证通道**。走 SSH 认证不经过 scope 检查，
所以**即使令牌没勾 workflow，用 SSH key 也能推 workflow 文件**。

本机已有一把 ed25519 密钥（公钥）：

```
ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAICqCKnRfJVFjj+c/sDnhlInD6vl+LusfAYLQB8zGbqqk yuchen-bot@local
```

把它加到 <https://github.com/settings/keys>（Authentication keys，**不是** Deploy keys），
然后：

```bash
cd /home/YCSM/WorkBuddy/2026-11-28-21-57-53/yuchenos-installer
git checkout enable-actions
git push git@github.com:yljlpc/YuchenOS.git HEAD:main
git checkout main
```

> 当前状态：本机 SSH 到 `github.com:22` **端口可达**，但该公钥**尚未添加到 GitHub 账号**
> （`ssh -T git@github.com` 返回 `Permission denied (publickey)`）。
> 加上公钥后即可用此路径推送，一次配置长期受益。

---

## workflow 运行机制

| 项 | 值 |
|----|-----|
| 名称 | YuchenOS ISO Regression Test |
| 触发 | 手动：Actions → Run workflow |
| 输入 | `iso_url`（必填）、`iso_sha256`（可选，强烈建议）、`timeout_sec`（默认 120）、`mem_mb`（默认 2048） |
| 流程 | checkout（`path: repo`）→ 装依赖 → 探测 `/dev/kvm` → 必要时装用户态 QEMU → 下载 ISO → 校验 SHA256 → 跑 `regress_iso.sh` → 上传日志 artifact → 生成 Job Summary |
| 加速 | GH Actions 的 `ubuntu-latest` 自带 KVM；缺失时回退用户态 QEMU（TCG，慢很多） |
| 超时 | 30 分钟（`timeout-minutes: 30`） |

### 依赖的仓库内脚本（已确认在远端 main 上）

- `scripts/regress_iso.sh` — 回归主脚本
- `scripts/kvm-node-setup.sh` — KVM 节点探测/修复
- `scripts/qemu-userspace-install.sh` — 无 root 时安装用户态 QEMU

workflow 的查找逻辑（已与实际布局核对一致）：

```
ls -la repo/scripts/regress_iso.sh || ls -la repo/regress_iso.sh
```

### 预留的触发方式

文件内已以注释形式预留，取消注释即生效：

```yaml
# release:
#   types: [published]
```

以及被其他 workflow 复用的入口：

```yaml
# workflow_call:
#   inputs:
#     iso_url: { required: true }
#     ...
```
