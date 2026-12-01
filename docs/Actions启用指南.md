# GitHub Actions 启用指南 ——【已归档】

> **状态：已过时，仅留作历史追溯。**
> 本文描述的"workflow 尚未落到 `.github/workflows/`、需绕 PAT 的 workflow scope
> 手工网页新建 / enable-actions 分支推送"等场景，**已全部失效**。
>
> 现行事实（2025 起）：
> - 真实 workflow 在 **`.github/workflows/yuchenos-iso-regress.yml`**（main 分支），
>   已稳定跑 CI（push 命中 `scripts/** core/** gui/** tests/** .github/workflows/**` 即触发）。
> - 推送 `.github/workflows/` 走 **SSH**（账号级认证不做 PAT scope 检查），
>   本机 `/etc/ssh` 权限异常的绕行见 `docs/推送卡.md`。
> - `docs/workflows/yuchenos-iso-regress.yml` 是当年"workflow 暂移出 .github/"留下的
>   **陈旧副本**，与 main 真实 workflow 已脱节，**以 `.github/workflows/` 为准**，勿再引用。

## 现行文档

| 主题 | 文档 |
|------|------|
| 怎么手动触发 / 填 ISO 链接 / 读结果 | `docs/Actions执行卡.md` |
| 怎么推 workflow 文件（SSH 绕行） | `docs/推送卡.md` |
| 整体架构 | `docs/ARCHITECTURE.md` |

## 分支收敛结论（ci 分支）

`ci` 分支（"CI 工程独立分支"）使命已了：它落后 `main` 39 个提交、仅领先 5 个，
而那 5 个提交全是当年"因 PAT 缺 workflow scope 把 workflow 临时移出 `.github/`"的
操作——如今走 SSH 已无此限制，`ci` 的内容对 main 无增量价值。

**结论：CI 工程以 `main` 分支为准，`ci` 分支可废弃。**
远端 `origin/ci` 的删除涉及共享远端，需项目所有者确认后手动执行：

```bash
git push origin --delete ci
```
