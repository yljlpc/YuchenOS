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

1. 打开仓库：<https://github.com/yljlpc/YuchenOS>
2. 顶部导航点 **Actions** → 左侧 **New workflow**（或 "New workflow" 按钮）
3. 选 **New workflow**（自建）
4. 编辑页右上角 **"…"** 菜单里删掉模板内容，只留这一行标题：
   `YuchenOS ISO Regression Test`
5. 在下方大编辑器里，**粘贴完整内容**（文件在本地 `docs/workflows/yuchenos-iso-regress.yml`，
   也可用下面的命令直接复制到剪贴板）
6. 右下角点 **Commit changes** → 直接提交到 **main** 分支
7. 完成后仓库 **Actions** 页签会出现 `YuchenOS ISO Regression Test`，
   左侧可点 **Run workflow** 手动触发

复制命令（本地执行）：

```bash
cat /home/YCSM/WorkBuddy/2026-11-28-21-57-53/yuchenos-installer/docs/workflows/yuchenos-iso-regress.yml
# 或从 CI 仓取
cat /home/YCSM/WorkBuddy/2026-11-28-21-57-53/yuchenos-installer/docs/workflows/yuchenos-iso-regress.yml
```

## 启用方式 B：生成带 workflow scope 的令牌（可自动化）

1. 令牌权限（任选其一）：
   - classic PAT：`Settings → Developer settings → Tokens (classic) → Generate` → 勾 **`repo`** + **`workflow`**
   - fine-grained：`Contents: Read and write` + **`Workflows: Read and write`**
2. 归位并推送：

```bash
cd /home/YCSM/WorkBuddy/2026-11-28-21-57-53/yuchenos-installer
mkdir -p .github/workflows
cp docs/workflows/yuchenos-iso-regress.yml .github/workflows/yuchenos-iso-regress.yml
git add .github/ && git commit -m "ci: 启用 GitHub Actions workflow"
GH_TOKEN="<带 workflow scope 的 token>" git push origin HEAD:main
```

> 因当前令牌缺 `workflow` scope，workflow **不在本地 `.github/workflows/` 下**（放在
> `docs/workflows/` 随仓库分发，内容一致）。走方式 B 时先复制到 `.github/workflows/`
> 再提交推送即可。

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
