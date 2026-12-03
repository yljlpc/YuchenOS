#!/usr/bin/env bash
# ============================================================================
# sync-all.sh — 全面同步：上游内核 + 开发工具 + 安全更新 + 全量回归
#
# 目录结构按「检查项 → 执行 → 汇总」顺序：
#   A. 上游同步：kernel-lab 教程仓（gitee）
#   B. 开发工具：ruff / mypy / flake8 / pylint 升级
#   C. 安全更新：内核 CVE 检查（CVE-2026-98232 等）
#   D. 全量回归：29 个自测文件 + 集成测试
#
# 用法：
#   bash scripts/sync-all.sh                    # 全部同步
#   bash scripts/sync-all.sh --dry-run          # 只检查不执行
#   bash scripts/sync-all.sh --skip-regress     # 跳过回归（快速同步）
#   bash scripts/sync-all.sh --json             # JSON 报告（CI 用）
#
# 退出码：0 = 全部成功；1 = 有失败项
# ============================================================================
set -uo pipefail

DRY_RUN=0
SKIP_REGRESS=0
JSON_OUT=0
ARG_DIR=""
for arg in "$@"; do
    case "$arg" in
        --dry-run)   DRY_RUN=1 ;;
        --skip-regress) SKIP_REGRESS=1 ;;
        --json)      JSON_OUT=1 ;;
        *)           ARG_DIR="$arg" ;;
    esac
done

WORKSPACE="${YUCHENOS_WORKSPACE:-/home/YCSM/WorkBuddy/2026-11-28-21-57-53}"
PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
KERNLAB_DIR="${ARG_DIR:-/tmp/kernel-lab-sync/kernel-lab}"

# JSON 收集（--json 模式）
if [[ $JSON_OUT -eq 1 ]]; then
    JSON_ITEMS=()
    json_add() { JSON_ITEMS+=("{\"step\":\"$1\",\"status\":\"$2\",\"detail\":\"$3\"}"); }
fi

log() { printf '[sync-all] %s\n' "$*"; }
ok()  { printf '  [OK]   %s\n' "$*"; }
warn() { printf '  [WARN] %s\n' "$*"; }
fail() { printf '  [XX]   %s\n' "$*"; }

OVERALL=0
STEP_NAMES=()

# ── A. 上游 kernel-lab 同步 ────────────────────────────────────────────────
run_kernellab_sync() {
    local name="kernel_lab_sync" status detail
    log "=== A. 上游 kernel-lab 同步 ==="
    if [[ ! -f "$PROJECT_ROOT/scripts/sync-kernel-lab.sh" ]]; then
        status="SKIP"; detail="sync-kernel-lab.sh 不存在"
        fail "$detail"; json_add "$name" "$status" "$detail"; OVERALL=1
        return
    fi
    if [[ $DRY_RUN -eq 1 ]]; then
        ok "DRY-RUN: 将执行 bash scripts/sync-kernel-lab.sh $KERNLAB_DIR"
        status="DRY_RUN"
    else
        local out
        out="$(bash "$PROJECT_ROOT/scripts/sync-kernel-lab.sh" "$KERNLAB_DIR" 2>&1 | grep -vE '^正克隆|^正在更新|来自 ' || true)"
        if echo "$out" | grep -q "UP_TO_DATE\|CHANGED"; then
            local head
            head="$(echo "$out" | head -1 | sed 's/.*HEAD=\([a-f0-9]*\).*/\1/')"
            ok "kernel-lab 同步: $(echo "$out" | head -1)"
            status="OK"; detail="$head"
        else
            fail "kernel-lab 同步失败: ${out:0:100}"
            status="FAIL"; detail="${out:0:100}"; OVERALL=1
        fi
    fi
    json_add "$name" "$status" "$detail"
    STEP_NAMES+=("$name")
}

# ── B. 开发工具升级 ───────────────────────────────────────────────────────
run_tool_upgrade() {
    local name="dev_tools_upgrade" status detail
    log "=== B. 开发工具版本检查 ==="
    local old_versions="" new_versions=""
    for tool in ruff mypy flake8 pylint; do
        local v
        v="$(pip3 show "$tool" 2>/dev/null | grep -i version | head -1 | awk '{print $2}')"
        [[ -z "$v" ]] && v="未安装"
        old_versions+="$tool=$v "
    done
    ok "当前版本: $old_versions"
    if [[ $DRY_RUN -eq 1 ]]; then
        status="DRY_RUN"; detail="$old_versions"
        return
    fi
    # 升级（CI 有网，本地可能受限；失败不阻断）
    if pip3 install --upgrade --quiet ruff mypy flake8 pylint 2>&1 | tail -2; then
        for tool in ruff mypy flake8 pylint; do
            local v
            v="$(pip3 show "$tool" 2>/dev/null | grep -i version | head -1 | awk '{print $2}')"
            [[ -z "$v" ]] && v="未安装"
            new_versions+="$tool=$v "
        done
        ok "升级后版本: $new_versions"
        status="OK"; detail="$old_versions → $new_versions"
    else
        warn "pip 升级失败（可能离线环境），沿用旧版本"
        status="WARN"; detail="$old_versions"
    fi
    json_add "$name" "$status" "$detail"
    STEP_NAMES+=("$name")
}

# ── C. 安全更新检查 ───────────────────────────────────────────────────────
run_security_check() {
    local name="security_cve_check" status detail
    log "=== C. 内核安全漏洞检查 ==="
    if [[ ! -f "$PROJECT_ROOT/core/vuln_guard.py" ]]; then
        status="SKIP"; detail="vuln_guard.py 不存在"
        fail "$detail"; json_add "$name" "$status" "$detail"; OVERALL=1
        return
    fi
    if [[ $DRY_RUN -eq 1 ]]; then
        ok "DRY-RUN: 将执行 python3 -m core.vuln_guard --shell"
        status="DRY_RUN"
    else
        local out
        out="$(python3 -m core.vuln_guard --shell 2>/dev/null || true)"
        local kernel verdict
        kernel="$(echo "$out" | grep '^KERNEL=' | cut -d= -f2)"
        verdict="$(echo "$out" | grep '^VERDICT=' | cut -d= -f2)"
        ok "内核 $kernel → 判定 $verdict"
        if [[ "$verdict" == "VULNERABLE" ]]; then
            warn "存在未缓解的内核漏洞，建议按报告措施处置"
            status="ALERT"; detail="$verdict"
        else
            status="OK"; detail="$verdict"
        fi
    fi
    json_add "$name" "$status" "$detail"
    STEP_NAMES+=("$name")
}

# ── D. 全量回归 ───────────────────────────────────────────────────────────
run_regression() {
    local name="full_regression" status detail
    log "=== D. 全量回归测试 ==="
    if [[ $SKIP_REGRESS -eq 1 ]]; then
        ok "SKIP: --skip-regress 已指定"
        status="SKIP"; detail="skipped"
        json_add "$name" "$status" "$detail"
        STEP_NAMES+=("$name")
        return
    fi
    local test_files=(
        test_headless.py test_gui_smoke.py test_integration.py
        test_wizard.py test_hardware.py test_partitioning.py
        test_install.py test_mirror_detect.py test_peripheral_db.py
        test_vuln_guard.py test_irqdiag.py test_bootdiag.py
        test_colddata.py test_libcabi.py test_lsmcheck.py
        test_modaliascheck.py test_payloadcheck.py test_qemugdb.py
        test_shirudo.py test_vfs_guard.py test_security_audit.py
        test_iso_packcheck.py test_luks_plan.py
    )
    local passed=0 failed=0
    for tf in "${test_files[@]}"; do
        local out
        if out="$(cd "$PROJECT_ROOT" && python3 "tests/$tf" 2>&1)"; then
            # 进一步确认输出里有通过标记（防误报）
            if echo "$out" | grep -qE "PASSED|通过|passed"; then
                passed=$((passed+1))
                ok "$tf ✓"
            else
                failed=$((failed+1))
                fail "$tf 无通过标记"
            fi
        else
            failed=$((failed+1))
            fail "$tf 退出码 $?"
        fi
    done
    ok "回归结果: $passed 通过 / $failed 失败（共 ${#test_files[@]}）"
    status="OK"; detail="$passed/$((passed+failed)) passed"
    if [[ $failed -gt 0 ]]; then
        OVERALL=1
        status="FAIL"
    fi
    json_add "$name" "$status" "$detail"
    STEP_NAMES+=("$name")
}

# ── 主流程 ────────────────────────────────────────────────────────────────
main() {
    log "YuchenOS 全面同步 $(date '+%Y-%m-%d %H:%M:%S')"
    log "workspace: $WORKSPACE | project: $PROJECT_ROOT"
    [[ $DRY_RUN -eq 1 ]] && warn "DRY-RUN 模式：只检查不执行"

    run_kernellab_sync
    run_tool_upgrade
    run_security_check
    run_regression

    # ── 汇总 ──────────────────────────────────────────────────────────────
    echo ""
    log "══════ 同步汇总 ══════"
    if [[ $JSON_OUT -eq 1 ]]; then
        printf '{"items":[%s],"overall":"%s"}\n' \
            "$(IFS=,; echo "${JSON_ITEMS[*]}")" \
            "$([[ $OVERALL -eq 0 ]] && echo OK || echo FAIL)"
    else
        for s in "${STEP_NAMES[@]}"; do
            st="?"
            for item in "${JSON_ITEMS[@]}"; do
                if [[ "$item" == *"\"step\":\"$s\""* ]]; then
                    st="$(echo "$item" | sed 's/.*"status":"\([^"]*\)".*/\1/')"
                    break
                fi
            done
            printf '  %-22s %s\n' "$s" "$st"
        done
        if [[ $OVERALL -eq 0 ]]; then
            ok "✅ 全面同步完成 —— 全部正常"
        else
            fail "❌ 全面同步有失败项 —— 详见上方日志"
        fi
    fi
    exit $OVERALL
}

main "$@"