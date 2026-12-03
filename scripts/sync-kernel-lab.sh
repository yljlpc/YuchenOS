#!/usr/bin/env bash
# sync-kernel-lab.sh — 自动同步上游 kernel-lab 教程仓 + 更新版本索引
#
# 用途：定期拉取 gitee.com/luoguangfei/kernel-lab 最新内容，
#       并记录到 yuchenos-installer 的 memory log 中。
#
# 用法：
#   bash scripts/sync-kernel-lab.sh [REPO_DIR]
#     REPO_DIR : kernel-lab 本地路径，默认 /tmp/kernel-lab-sync/kernel-lab
#
# 退出码：
#   0 — 同步成功（或已是最新）
#   1 — 同步失败（网络/权限/磁盘问题）
#   2 — 参数错误

set -euo pipefail

SYNC_LOG="${YUCHENOS_WORKSPACE:-/home/YCSM/WorkBuddy/2026-11-28-21-57-53/.workbuddy/memory}"
KERNLAB_REPO="${1:-/tmp/kernel-lab-sync/kernel-lab}"
REMOTE_URL="https://gitee.com/luoguangfei/kernel-lab.git"
TIMESTAMP="$(date '+%Y-%m-%d %H:%M:%S %Z')"

log() { printf '[sync-kernellab] %s\n' "$*"; }

# ── 前置检查 ──────────────────────────────────────────────
if ! command -v git &>/dev/null; then
    log "ERROR: git 未安装" >&2; exit 1
fi
if ! command -v date &>/dev/null; then
    log "ERROR: date 不可用" >&2; exit 1
fi

# ── 创建或刷新本地克隆 ────────────────────────────────────
if [[ -d "$KERNLAB_REPO/.git" ]]; then
    log "Pulling $REMOTE_URL → $KERNLAB_REPO ..."
    if ! (cd "$KERNLAB_REPO" && git fetch origin && git pull --ff-only origin master); then
        log "WARNING: pull failed, attempting re-clone"
        rm -rf "${KERNLAB_REPO}-bak"
        mv "$KERNLAB_REPO" "${KERNLAB_REPO}-bak" 2>/dev/null || true
        git clone --depth=1 "$REMOTE_URL" "$KERNLAB_REPO" || {
            log "ERROR: clone failed" >&2; exit 1
        }
    fi
    NEW_HEAD="$(cd "$KERNLAB_REPO" && git rev-parse HEAD)"
else
    log "Cloning $REMOTE_URL → $KERNLAB_REPO ..."
    mkdir -p "$(dirname "$KERNLAB_REPO")"
    git clone --depth=1 "$REMOTE_URL" "$KERNLAB_REPO" || {
        log "ERROR: clone failed" >&2; exit 1
    }
    NEW_HEAD="$(cd "$KERNLAB_REPO" && git rev-parse HEAD)"
fi

# ── 收集同步信息 ──────────────────────────────────────────
PREV_HEAD=""
HEAD_FILE="${KERNLAB_REPO}/.last_sync_head"
if [[ -f "$HEAD_FILE" ]]; then
    PREV_HEAD="$(cat "$HEAD_FILE")"
fi

if [[ "$NEW_HEAD" == "$PREV_HEAD" && -n "$PREV_HEAD" ]]; then
    log "OK  已是最新 (HEAD=$NEW_HEAD)，无变更"
    echo "UP_TO_DATE:$NEW_HEAD"
    exit 0
fi

# 写入本次 HEAD
echo "$NEW_HEAD" > "$HEAD_FILE"

# 统计 courses.json
COURSE_COUNT=0
COURSES_JSON="$KERNLAB_REPO/courses.json"
if [[ -f "$COURSES_JSON" ]]; then
    COURSE_COUNT=$(python3 -c "import json; print(len(json.load(open('$COURSES_JSON'))))" 2>/dev/null || echo "?")
fi

# 列出各课程目录
COURSE_DIRS=()
if [[ -d "$KERNLAB_REPO/courses" ]]; then
    while IFS= read -r d; do
        COURSE_DIRS+=("$(basename "$d")")
    done < <(ls -1d "$KERNLAB_REPO/courses"/[0-9][0-9] 2>/dev/null | sort)
fi

log "DONE HEAD=$NEW_HEAD prev=$PREV_HEAD courses=${#COURSE_DIRS[@]}(${COURSE_COUNT} in JSON)"
echo "CHANGED:$NEW_HEAD:$PREV_HEAD:${#COURSE_DIRS[@]}"

# ── 记录到工作区 memory ───────────────────────────────────
TODAY_LOG="$SYNC_LOG/$(date '+%Y-%m-%d').md"
mkdir -p "$SYNC_LOG"
{
    echo ""
    echo "## kernel-lab 自动同步 ($TIMESTAMP)"
    echo ""
    echo "- remote: $REMOTE_URL"
    echo "- local : $KERNLAB_REPO"
    echo "- head  : $NEW_HEAD${PREV_HEAD:+  (prev $PREV_HEAD)}"
    echo "- courses: ${#COURSE_DIRS[@]} 章, courses.json 索引: ${COURSE_COUNT} 项"
    if [[ ${#COURSE_DIRS[@]} -gt 0 ]]; then
        echo "- dirs  : ${COURSE_DIRS[*]}"
    fi
} >> "$TODAY_LOG"

log "Logged to $TODAY_LOG"
exit 0
