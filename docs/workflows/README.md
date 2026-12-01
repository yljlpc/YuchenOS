# GitHub Actions 工作流启用说明

> **为什么 workflow 不在 `.github/workflows/` 下？**
> GitHub 规定：通过 git 推送写入 `.github/workflows/` 下的文件，PAT 必须带
> **`workflow` scope**（classic）或 **Workflows: Read and write**（fine-grained）。
> 当前使用的 token 只有 `Contents: write`，会被 GitHub 拒绝：
> `refusing to allow a Personal Access Token to create or update workflow ... without workflow scope`
>
> 为此工作流暂存于 `ci/workflows/`，**内容完整、未做任何删改**。补一个带
> `workflow` scope 的 token 后，按下方任一方式归位即可启用。

---

## 启用方式

### 方式 A：带 workflow scope 的 token 推送（推荐，CI 自动生效）

1. 生成 token：
   - classic：`Settings → Developer settings → Tokens (classic)` → 勾 **`repo`** + **`workflow`**
   - fine-grained：勾 **`Contents: Read and write`** + **`Workflows: Read and write`**
2. 归位并推送：

```bash
cd <yuchenos-ci 目录>
mkdir -p .github/workflows
git mv ci/workflows/yuchenos-iso-regress.yml .github/workflows/yuchenos-iso-regress.yml
git commit -m "ci: 启用 GitHub Actions 工作流（归位到 .github/workflows/）"
GH_TOKEN="<带 workflow scope 的 token>" git push origin HEAD:ci
```

推送成功后仓库 **Actions** 页签即出现 `YuchenOS ISO Regression Test`。

### 方式 B：GitHub 网页手工新建（不需要额外 token）

1. 打开仓库 → **Actions** → **New workflow** → **New workflow**（或直接新建文件）
2. 路径填 `.github/workflows/yuchenos-iso-regress.yml`
3. 内容粘贴 `ci/workflows/yuchenos-iso-regress.yml` 全文
4. 直接在网页提交（网页操作不受 git push 的 workflow scope 限制）

---

## 工作流说明

| 项 | 值 |
|----|-----|
| 名称 | YuchenOS ISO Regression Test |
| 触发 | 手动（Actions → Run workflow → 填 ISO 下载链接） |
| 输入 | `iso_url`（必填）、`iso_sha256`（可选，强烈建议）、`timeout_sec`（默认 120）、`mem_mb`（默认 2048） |
| 执行 | 下载 ISO → 校验 SHA256 → 跑 `regress_iso.sh` → 上传日志 artifact → 生成 Job Summary |
| 加速 | 优先探测 `/dev/kvm`（GH Actions ubuntu-latest 自带 KVM）；缺失时回退用户态 QEMU（TCG，慢） |
| 超时 | 30 分钟 |

`release` 触发器与 `workflow_call` 复用入口已在文件内以注释形式预留，取消注释即生效。

---

## 依赖的仓库内脚本

工作流会 checkout 本仓库并按序查找以下脚本（`path: repo`）：

- `scripts/regress_iso.sh`（或 `regress_iso.sh`）— 回归主脚本
- `scripts/kvm-node-setup.sh`（或 `kvm-node-setup.sh`）— KVM 节点探测/修复
- `scripts/qemu-userspace-install.sh`（或 `qemu-userspace-install.sh`）— 无 root 时装用户态 QEMU

> 本仓当前分支已包含上述脚本；若迁到新仓后缺失，工作流会在
> `Verify regress script exists` 步骤明确报错，不会静默跳过。
