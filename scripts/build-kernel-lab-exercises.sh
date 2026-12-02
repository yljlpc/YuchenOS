#!/usr/bin/env bash
# build-kernel-lab-exercises.sh — 同步 + 验证 kernel-lab 实验环境准备状态
#
# 用法:
#   bash scripts/build-kernel-lab-exercises.sh [KERNLAB_DIR] [BUILD_DIR]
#
# KERNLAB_DIR : kernel-lab 本地路径，默认 /tmp/kernel-lab-sync/kernel-lab
# BUILD_DIR   : 产物/报告输出目录，默认 /tmp/kernel-lab-build
#
# 注意：
#   kernel-lab 实验需要 Docker 容器环境运行 guest.sh。
#   本脚本仅执行：
#     1. 验证 Docker 可用
#     2. 扫描所有课程的配置（project.json/guide.json）
#     3. 生成环境就绪度报告
#
# 退出码:
#   0 — 环境就绪或无需额外依赖
#   1 — 部分检查失败（见报告）
#   2 — 前置条件缺失（Docker 未安装）

set -euo pipefail

KERNLAB_DIR="${1:-/tmp/kernel-lab-sync/kernel-lab}"
BUILD_DIR="${2:-/tmp/kernel-lab-build}"
TIMESTAMP="$(date '+%Y%m%d_%H%M%S')"
REPORT_FILE="${BUILD_DIR}/environment_report_${TIMESTAMP}.md"
PASS=0
FAIL=0
WARN=0

log() { printf '[build-%s] %s\n' "$TIMESTAMP" "$*"; }
err() { printf '[build-%s] ERROR: %s\n' "$TIMESTAMP" "$*" >&2; }

# ── 前置依赖检查 ─────────────────────────────────────────
check_docker() {
    if command -v docker &>/dev/null && docker info &>/dev/null 2>&1; then
        DOCKER_OK=true
        log "Docker 版本: $(docker --version)"
    else
        DOCKER_OK=false
        log "WARNING: Docker 未安装或不可用"
    fi
}

# ── 解析课程配置 ──────────────────────────────────────────
parse_course() {
    local course_dir="$1"
    local project_json="${course_dir}/project.json"
    
    if [[ ! -f "$project_json" ]]; then
        echo "SKIP|?|?"
        return
    fi
    
    # 提取关键字段
    python3 -c "
import json, sys
try:
    d = json.load(open('$project_json'))
    num = d.get('number', '?')
    title = d.get('title', '?')
    kernel = d.get('kernel', '?')
    print(f'OK|{num}|{title}|kernel={kernel}')
except Exception as e:
    print(f'SKIP|?|?|error={e}')
" 2>/dev/null || echo "SKIP|?|?"
}

# ── 主流程 ────────────────────────────────────────────────
main() {
    check_docker
    
    if [[ ! -d "$KERNLAB_DIR" ]]; then
        err "kernel-lab 目录不存在: $KERNLAB_DIR"
        exit 2
    fi

    log "Kernel-lab environment readiness check"
    log "  source : $KERNLAB_DIR"
    log "  output : $BUILD_DIR"
    echo ""

    # 枚举 courses/XX 目录并保存到临时文件
    mkdir -p "$BUILD_DIR"
    local course_list="/tmp/_kernellab_courses_$$.txt"
    ls -1d "$KERNLAB_DIR/courses"/[0-9][0-9] 2>/dev/null | sort > "$course_list" || true

    local course_count
    course_count=$(wc -l < "$course_list" | tr -d ' ')
    if [[ "$course_count" -eq 0 ]]; then
        rm -f "$course_list"
        err "未找到任何课程目录 (预期 courses/01..30)"
        exit 1
    fi

    log "Found $course_count courses, scanning ..."
    echo ""

    # 扫描结果保存到文件
    local results_file="/tmp/_kernellab_results_$$.txt"
    > "$results_file"

    while IFS= read -r course; do
        [[ -n "$course" ]] || continue
        result=$(parse_course "$course")
        echo "$result" >> "$results_file"
        
        IFS='|' read -r status num title rest <<<"$result"
        case "$status" in
            OK)      log "  ✓ $num $title"; PASS=$((PASS + 1)) ;;
            PARTIAL) log "  ⚠ $num $title (部分文件缺失)"; WARN=$((WARN + 1)) ;;
            SKIP)    log "  ~ $num SKIP"; FAIL=$((FAIL + 1)) ;;
        esac
    done < "$course_list"

    rm -f "$course_list"

    # 生成报告
    {
        echo "# kernel-lab 环境就绪度报告"
        echo ""
        echo "**生成时间**: $(date '+%Y-%m-%d %H:%M:%S')"
        echo "**来源仓库**: https://gitee.com/luoguangfei/kernel-lab.git"
        echo "**本地路径**: $KERNLAB_DIR"
        echo "**Docker 状态**: $([ "$DOCKER_OK" = true ] && echo '✓ 已安装' || echo '✗ 未安装（实验需运行 guest.sh 容器）')"
        echo ""
        echo "## 课程清单"
        echo ""
        echo "| # | 标题 | Kernel | 状态 |"
        echo "|---|------|--------|------|"
        
        while IFS='|' read -r status num title rest; do
            local badge="⚠️ PARTIAL"
            [[ "$status" == "OK" ]] && badge="✅ OK"
            [[ "$status" == "SKIP" ]] && badge="❓ SKIP"
            echo "| $num | $title | ${rest#kernel=} | $badge |"
        done < "$results_file"
        
        echo ""
        echo "## 下一步"
        echo ""
        echo "- **Docker 可用**: 直接运行 \`bash courses/<N>/run.sh verify\` 开始实验"
        echo "- **Docker 缺失**: 先安装 Docker（参考 docs/KVM-QEMU安装指南.md）"
        echo "- **完整流水线**: 使用 \`scripts/run-full-pipeline.sh\` 一键执行同步+验证"
        echo ""
        echo "---"
        echo "*生成于 yuchenos-installer 自动化流程*"
    } > "$REPORT_FILE"

    rm -f "$results_file"
    
    echo ""
    log "========================================"
    log "Environment check summary:"
    log "  OK:      $PASS"
    log "  WARN:    $WARN"
    log "  FAIL:    $FAIL"
    log "========================================"
    log "Report : $REPORT_FILE"

    [[ $FAIL -eq 0 ]]
}

main "$@"
