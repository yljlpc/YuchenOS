#!/usr/bin/env bash
# run-full-pipeline.sh — 一键执行：同步 → 编译 → 适配
#
# 用法:
#   bash scripts/run-full-pipeline.sh [--sync-only|--build-only|--adapt-only]
#
# 环境变量:
#   KERNLAB_REMOTE : 远端 URL（默认 gitee）
#   BUILD_PARALLEL : make -j NPROC（默认自动检测）

set -euo pipefail

PIPELINE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SCRIPTS_DIR="$PIPELINE_DIR/scripts"
KERNLAB_REPO="/tmp/kernel-lab-sync/kernel-lab"
BUILD_DIR="/tmp/kernel-lab-build"

MODE="full"
case "${1:-}" in
    --sync-only)  MODE="sync"  ;;
    --build-only) MODE="build" ;;
    --adapt-only) MODE="adapt" ;;
    --help|-h)
        echo "Usage: $0 [--sync-only|--build-only|--adapt-only|--help]"
        echo ""
        echo "Modes:"
        echo "  full         Sync → Build → Adapt (default)"
        echo "  sync-only    Only update kernel-lab clone"
        echo "  build-only   Only compile exercises"
        echo "  adapt-only   Only adapt built artifacts"
        exit 0
        ;;
esac

log() { printf '[pipeline] %s: %s\n' "$(date '+%H:%M:%S')" "$*"; }

run_sync() {
    log "STEP 1/3: Sync kernel-lab ..."
    bash "$SCRIPTS_DIR/sync-kernel-lab.sh" "$KERNLAB_REPO"
    local head
    head=$(git -C "$KERNLAB_REPO" rev-parse HEAD 2>/dev/null || echo "unknown")
    log "  HEAD: $head"
}

run_build() {
    log "STEP 2/3: Build kernel-lab exercises ..."
    bash "$SCRIPTS_DIR/build-kernel-lab-exercises.sh" "$KERNLAB_REPO" "$BUILD_DIR"
}

run_adapt() {
    log "STEP 3/3: Adapt artifacts to YuchenOS ..."
    bash "$SCRIPTS_DIR/auto-adapt-kernellab.sh" "$BUILD_DIR"
}

case "$MODE" in
    sync)     run_sync     ;;
    build)    run_build    ;;
    adapt)    run_adapt    ;;
    full)
        run_sync
        run_build
        run_adapt
        ;;
esac

log "Pipeline complete."
exit 0
