# 一页纸执行卡：启用 GitHub Actions workflow

> 目标：把 `yuchenos-iso-regress.yml` 落到远端 `main` 的 `.github/workflows/`，
> 让仓库 Actions 页签出现 `YuchenOS ISO Regression Test`。
>
> **当前状态**：远端 `main` = `48dbb70`，workflow 数 = 0，内容已备好且校验通过。

---

## 一、你在截图里找的入口，其实已经现成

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

## 二、四条路，按"省事程度"排序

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

## 三、验证是否成功

```bash
# 1) 远端 workflow 列表（应 total_count = 1）
curl -s https://api.github.com/repos/yljlpc/YuchenOS/actions/workflows \
  | python3 -c "import sys,json;d=json.load(sys.stdin);print(d.get('total_count'));[print(' ',w['name'],w['path']) for w in d.get('workflows',[])]"

# 2) 网页确认
#    https://github.com/yljlpc/YuchenOS/actions  → 左侧应出现
#    "YuchenOS ISO Regression Test" + "Run workflow" 按钮
```

---

## 四、workflow 运行机制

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
#     iso_url: { required: true }
```

---

## 五、收尾（别忘）

- 用完的令牌在 <https://github.com/settings/tokens> 点 **Delete**（classic PAT 的吊销按钮叫
  **Delete**，不叫 Revoke）
- 旧的只读令牌（`ghp_Yi4o...`、`eddD...`）一并清理
- 本轮推送用过的 `ghp_9HNe...` **已失效（401 Bad credentials）**，无需再管
