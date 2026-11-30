#!/usr/bin/env bash
# ============================================================
# YuchenOS ISO 回归验证脚本 (v2 · 多形态自适应)
#
# 支持三种 YuchenOS ISO 家族：
#   A. GRUB2 型   : /yuchen/rootfs.img                      (如 7.4.0-rc4)
#   B. 嵌套型    : /YUCHENOS.ISO (自引用副本)               (如 1.0.0)
#   C. cpio 型   : /BOOT/ISOLINUX/BOOT.ISO/YUCHEN_I.ZST     (initramfs)
#
# 核心判据：载荷"声明大小" 必须 == "实际可读大小"
#
# 用法: ./regress_iso.sh <iso-path> [选项]
#   --expect-payload=auto|grub2|nested|cpio  指定载荷类型 (默认 auto)
#   --timeout=<秒>                           QEMU 启动等待 (默认 120)
#   --mem=<MB>                              QEMU 内存 (默认 2048)
#   --no-qemu                               跳过 QEMU 实测步骤
#
# 退出码: 0=PASS  1=FAIL  2=用法错误
# ============================================================
set -uo pipefail

# ---------- 参数解析 ----------
ISO_PATH=""
EXPECT_PAYLOAD="auto"
TIMEOUT_SEC=120
MEM_MB=2048
RUN_QEMU=1

while [[ $# -gt 0 ]]; do
  case "$1" in
    --expect-payload=*) EXPECT_PAYLOAD="${1#*=}" ;;
    --timeout=*)        TIMEOUT_SEC="${1#*=}" ;;
    --mem=*)            MEM_MB="${1#*=}" ;;
    --no-qemu)          RUN_QEMU=0 ;;
    -h|--help)          sed -n '2,24p' "$0"; exit 0 ;;
    *)                  ISO_PATH="$1" ;;
  esac
  shift
done

if [[ -z "$ISO_PATH" || ! -f "$ISO_PATH" ]]; then
  echo "Usage: $0 <iso-path> [--expect-payload=auto|grub2|nested|cpio] [--timeout=N] [--mem=N] [--no-qemu]"
  exit 2
fi

QEMU_BIN="${QEMU_BIN:-qemu-system-x86_64}"
# 若系统无 qemu，尝试用户态无 root 安装版
if ! command -v "$QEMU_BIN" >/dev/null 2>&1; then
  for c in /home/YCSM/qemu-user/qemu.sh "$HOME/qemu-user/qemu.sh"; do
    if [ -x "$c" ]; then QEMU_BIN="$c"; break; fi
  done
fi
WORKDIR="$(mktemp -d -t yuchen_regress_XXXXXX)"
LOG_FILE="$WORKDIR/regress_$(date +%Y%m%d_%H%M%S).log"
SERIAL_LOG="$WORKDIR/serial.log"

# 仓库根目录（诊断器 core/bootdiag.py 需要 import core 包）
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(dirname "$SCRIPT_DIR")"

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; BLUE='\033[0;34m'; NC='\033[0m'
log()  { echo -e "${GREEN}[INFO]${NC} $*" | tee -a "$LOG_FILE"; }
warn() { echo -e "${YELLOW}[WARN]${NC} $*" | tee -a "$LOG_FILE"; }
err()  { echo -e "${RED}[ERR ]${NC} $*" | tee -a "$LOG_FILE"; }
step() { echo -e "${BLUE}[STEP]${NC} $*" | tee -a "$LOG_FILE"; }
FAIL_COUNT=0
fail() { err "$*"; FAIL_COUNT=$((FAIL_COUNT+1)); }

cleanup() { pkill -f "qemu-system-x86_64.*${ISO_PATH}" 2>/dev/null || true; }
trap cleanup EXIT

{
  echo "=========================================="
  echo " YuchenOS ISO Regression Test v2"
  echo " ISO : $ISO_PATH"
  echo " 时间: $(date '+%Y-%m-%d %H:%M:%S')"
  echo "=========================================="
} | tee -a "$LOG_FILE"

# ---------- 四坐标标注（第 30 章方法论）----------
# 回归现象必须同时标注「执行位置 / 被测产物 / 产物版本 / 构建配置」，
# 否则拼出来的观察可能"分别正确但不属于同一系统"。
HOST_OS="$(uname -srm 2>/dev/null || echo unknown)"
INPUT_ARGS="--expect-payload=$EXPECT_PAYLOAD --timeout=$TIMEOUT_SEC --mem=$MEM_MB $([[ $RUN_QEMU -eq 1 ]] && echo qemu || echo no-qemu)"
# 产物版本尽量从 ISO 名 / 所在路径推断（含 rc / 版本号则采用），否则标"未标注"
BUILD_ID="$(basename "$ISO_PATH")"
F4_COORDS="$(PYTHONPATH="$REPO_ROOT" python3 -c "import sys; from core.payloadcheck import four_coordinates; print(four_coordinates(host_os='$HOST_OS', iso_path='$ISO_PATH', build_id='$BUILD_ID', input_params='$INPUT_ARGS'))" 2>/dev/null || echo '(四坐标生成失败，未标注)')"
echo "$F4_COORDS" | tee -a "$LOG_FILE"

# ============================================================
# 步骤 1：文件层面校验
# ============================================================
step "=== 1/6 文件层面校验 ==="
ISO_SIZE=$(stat -c %s "$ISO_PATH")
log "  大小: $ISO_SIZE 字节 ($((ISO_SIZE/1024/1024)) MiB)"

FILE_DESC=$(file "$ISO_PATH")
echo "  file: $FILE_DESC" | tee -a "$LOG_FILE"
if echo "$FILE_DESC" | grep -q "ISO 9660"; then
  log "  ISO 9660 识别 ✓"
else
  fail "file 未识别为 ISO 9660"
fi
if echo "$FILE_DESC" | grep -q "bootable"; then
  log "  El Torito 可引导标志 ✓"
else
  warn "  未见 bootable 标志（isolinux 型可能正常）"
fi
for s in 2048 4096; do
  if [[ $((ISO_SIZE % s)) -eq 0 ]]; then
    log "  扇区对齐 mod $s = 0 ✓"
  else
    warn "  扇区对齐 mod $s = $((ISO_SIZE % s))（非整倍数）"
  fi
done
log "  总扇区数(2048): $((ISO_SIZE/2048))"

# ============================================================
# 步骤 2：载荷类型识别
# ============================================================
step "=== 2/6 载荷类型识别 ==="
PAYLOAD_TYPE=""
PAYLOAD_PATH=""
declare -a PAYLOADS=()

if [[ "$EXPECT_PAYLOAD" == "auto" || "$EXPECT_PAYLOAD" == "grub2" ]]; then
  if isoinfo -i "$ISO_PATH" -l 2>/dev/null | grep -qi "ROOTFS.IMG"; then
    PAYLOADS+=("grub2:/yuchen/rootfs.img")
  fi
fi
if [[ "$EXPECT_PAYLOAD" == "auto" || "$EXPECT_PAYLOAD" == "nested" ]]; then
  if isoinfo -i "$ISO_PATH" -l 2>/dev/null | grep -qi "YUCHENOS.ISO"; then
    PAYLOADS+=("nested:/YUCHENOS.ISO")
  fi
fi
if [[ "$EXPECT_PAYLOAD" == "auto" || "$EXPECT_PAYLOAD" == "cpio" ]]; then
  if isoinfo -i "$ISO_PATH" -l 2>/dev/null | grep -qi "YUCHEN_I.ZST"; then
    PAYLOADS+=("cpio:/BOOT/ISOLINUX/BOOT.ISO/YUCHEN_I.ZST")
  fi
fi

if [[ ${#PAYLOADS[@]} -eq 0 ]]; then
  fail "未能识别任何根载荷（grub2 / nested / cpio）"
  PAYLOAD_TYPE="unknown"
else
  for p in "${PAYLOADS[@]}"; do
    log "  检出载荷候选: ${p%%:*}  →  ${p#*:}"
  done
  PAYLOAD_TYPE="${PAYLOADS[0]%%:*}"
  PAYLOAD_PATH="${PAYLOADS[0]#*:}"
  log "  采用载荷类型: $PAYLOAD_TYPE"
fi

# ============================================================
# 步骤 3：载荷完整性 —— 声明大小 vs 实际可读大小（核心判据）
# ============================================================
step "=== 3/6 载荷完整性核心校验（声明大小 vs 实际落盘）==="

if [[ "$PAYLOAD_TYPE" == "cpio" ]]; then
  log "  载荷为 cpio(initramfs)，走内容完整性校验"
  CPIO_TMP="$WORKDIR/payload.cpio"
  xorriso -osirrox on -indev "$ISO_PATH" -extract "$PAYLOAD_PATH" "$CPIO_TMP" 2>&1 | tail -2 | while IFS= read -r l; do log "    $l"; done || true
  if [[ ! -f "$CPIO_TMP" ]]; then
    fail "cpio 提取失败"
  else
    DECLARED_SIZE=$(stat -c %s "$CPIO_TMP")
    log "  cpio 提取大小: $DECLARED_SIZE 字节"
    CPIO_DIR="$WORKDIR/cpio_x"; mkdir -p "$CPIO_DIR"
    if command -v zstd >/dev/null 2>&1; then
      zstd -dc "$CPIO_TMP" 2>/dev/null | (cd "$CPIO_DIR" && cpio -idm 2>/dev/null) || true
    else
      (cd "$CPIO_DIR" && cpio -idm < "$CPIO_TMP" 2>/dev/null) || true
    fi
    INIT_CAND=$(find "$CPIO_DIR" -maxdepth 3 -name init -type f 2>/dev/null | head -1)
    if [[ -n "$INIT_CAND" ]]; then
      log "  initramfs /init 存在 ✓"
    else
      fail "initramfs 缺少 /init（无法承担 PID1 职责）"
    fi
    N_STAGES=$(find "$CPIO_DIR" -path "*/init.d/*" -type f 2>/dev/null | wc -l)
    if [[ "$N_STAGES" -gt 0 ]]; then
      log "  init.d 阶段脚本: $N_STAGES 个 ✓"
    else
      warn "  init.d 为空（可能仅用于内核搬运，非完整 initramfs）"
    fi
  fi

elif [[ "$PAYLOAD_TYPE" == "grub2" || "$PAYLOAD_TYPE" == "nested" ]]; then
  if [[ "$PAYLOAD_TYPE" == "grub2" ]]; then
    DECLARED_SIZE=$(isoinfo -i "$ISO_PATH" -l 2>/dev/null | grep -i "ROOTFS.IMG" | awk '{print $5}' | head -1)
  else
    DECLARED_SIZE=$(isoinfo -i "$ISO_PATH" -l 2>/dev/null | grep -i "YUCHENOS.ISO" | awk '{print $5}' | head -1)
  fi
  if [[ -z "$DECLARED_SIZE" || "$DECLARED_SIZE" == "0" ]]; then
    fail "无法取载荷声明大小"
    DECLARED_SIZE=""
  else
    log "  载荷声明大小(ISO 目录记录): $DECLARED_SIZE 字节"
  fi

  PAYLOAD_FILE="$WORKDIR/$(basename "$PAYLOAD_PATH")"
  log "  正在提取载荷（可能需 30-60s）..."
  xorriso -osirrox on -indev "$ISO_PATH" -extract "$PAYLOAD_PATH" "$PAYLOAD_FILE" 2>&1 | tail -3 | while IFS= read -r l; do log "    $l"; done || true

  if [[ ! -f "$PAYLOAD_FILE" ]]; then
    fail "载荷提取失败：文件未生成"
  else
    ACTUAL_SIZE=$(stat -c %s "$PAYLOAD_FILE")
    log "  载荷实际可读大小: $ACTUAL_SIZE 字节"
    if [[ -n "$DECLARED_SIZE" && "$ACTUAL_SIZE" != "$DECLARED_SIZE" ]]; then
      MISSING=$((DECLARED_SIZE - ACTUAL_SIZE))
      warn "载荷大小不一致：声明 $DECLARED_SIZE vs 实际 $ACTUAL_SIZE，缺 $MISSING 字节 ($((MISSING/1024/1024)) MiB)"
      # ★ 关键：判定缺失区是否落在已分配数据范围内（缺失全在 ext4 空闲区=无害；
      #   覆盖已分配数据=致命）。**权威判定用零依赖的 core.payloadcheck**
      #   （直接 struct 解析 ext4 superblock，不 shell out 到 debugfs），
      #   安装介质上没有 debugfs / e2fsck 也能跑出正确结论。
      FATAL=0
      step "  ↳ 判定缺失区性质（core.payloadcheck 零依赖，struct 解析 ext4 superblock）"
      PC_SHELL="$WORKDIR/payloadcheck.env"
      PYTHONPATH="$REPO_ROOT" python3 -m core.payloadcheck "$PAYLOAD_FILE" "$DECLARED_SIZE" \
        --shell > "$PC_SHELL" 2>/dev/null || true
      PC_VERDICT="-"; PC_FAT="0"
      if [[ -f "$PC_SHELL" ]]; then
        # shellcheck disable=SC1090
        eval "$(grep -E '^PAYLOAD_(VERDICT|IS_FATAL|IS_EXT4|BLOCK_SIZE|FS_USED|DEV_BLOCKS|NOTE)=' "$PC_SHELL" || true)"
        PC_VERDICT="${PAYLOAD_VERDICT:--}"
        PC_FAT="${PAYLOAD_IS_FATAL:0}"
        log "    判定: $PC_VERDICT (ext4=${PAYLOAD_IS_EXT4:-0} 已用块=${PAYLOAD_FS_USED:--} 设备可用块=${PAYLOAD_DEV_BLOCKS:--})"
        [[ -n "${PAYLOAD_NOTE:-}" ]] && log "    说明: $PAYLOAD_NOTE"
        # 权威结论来自 payloadcheck：FATAL=1 当且仅当它判定致命
        [[ "$PC_FAT" == "1" ]] && FATAL=1
      else
        # payloadcheck 跑不出来（python3/core 缺失）→ 回退到保守旧逻辑
        warn "    payloadcheck 不可用，回退保守判定（存在缺失即视为致命）"
        FATAL=1
      fi
      # 补充日志：debugfs 若在场，额外佐证（不改变上面权威判定）
      if command -v debugfs >/dev/null 2>&1 && file "$PAYLOAD_FILE" | grep -q "ext[234]"; then
        DF_STATS=$(debugfs -R "stats" "$PAYLOAD_FILE" 2>/dev/null | grep -oE "(Block count|Free blocks):[ ]*[0-9]+" | grep -oE '[0-9]+' | tr '\n' ' ')
        [[ -n "$DF_STATS" ]] && log "    [debugfs 佐证] $DF_STATS"
      fi
      if [[ "$FATAL" -eq 1 ]]; then
        fail "载荷被截断且影响已分配数据 —— 该 ISO 不可引导"
        echo "" | tee -a "$LOG_FILE"
        err "  ┌─────────────────────────────────────────────┐"
        err "  │  ❌ ISO 内部载荷致命截断 —— 不可引导          │"
        err "  └─────────────────────────────────────────────┘"
      fi
    elif [[ -n "$DECLARED_SIZE" ]]; then
      log "  声明 == 实际 ✓（无截断）"
    fi

    # 二次校验：嵌套 ISO 递归检查
    if [[ "$PAYLOAD_TYPE" == "nested" ]] && file "$PAYLOAD_FILE" | grep -q "ISO 9660"; then
      step "  ↳ 递归校验：嵌套 ISO 自身完整性"
      INNER_DECL=$(xorriso -osirrox on -indev "$PAYLOAD_FILE" -find / 2>&1 | grep -oE "ISO image size [0-9]+s" | grep -oE "[0-9]+" | head -1)
      INNER_AVAIL=$((ACTUAL_SIZE/2048))
      log "    内层声明镜像大小: ${INNER_DECL:-未知} 扇区；实际可用: $INNER_AVAIL 扇区"
      if [[ -n "$INNER_DECL" ]] && [[ "$INNER_DECL" -gt "$INNER_AVAIL" ]]; then
        INNER_MISS=$(( (INNER_DECL - INNER_AVAIL) * 2048 ))
        fail "    内层 ISO 自身也被截断：缺 $INNER_MISS 字节 ($((INNER_MISS/1024/1024)) MiB)"
      else
        log "    内层 ISO 一致 ✓"
      fi
    fi

    # ext4 校验
    if file "$PAYLOAD_FILE" | grep -q "ext[234]"; then
      step "  ↳ e2fsck 校验"
      if e2fsck -n -f "$PAYLOAD_FILE" >>"$LOG_FILE" 2>&1; then
        log "    e2fsck -n -f 通过 ✓"
      else
        fail "    e2fsck 校验失败（见日志）"
      fi
    fi
  fi
else
  fail "载荷类型未知，无法继续校验"
fi

# ============================================================
# 步骤 4：引导链关键文件存在性
# ============================================================
step "=== 4/6 引导链关键文件校验 ==="
# 用 xorriso -find 一次性列出 ISO 内所有路径（isoinfo -f 在部分版本语法不兼容）
ISO_PATHS=$(xorriso -osirrox on -indev "$ISO_PATH" -find / 2>/dev/null | tr -d "'" | tr 'A-Z' 'a-z')
for f in /boot/grub/grub.cfg /boot/bzimage /boot/initramfs.cpio.zst \
         /boot/grub/efi.img /boot/grub/bios.img \
         /boot/isolinux/isolinux.cfg /boot/isolinux/bootx64.efi /boot/isolinux/boot.iso; do
  if echo "$ISO_PATHS" | grep -qx "$f"; then
    log "  $f ✓"
  fi
done
if echo "$ISO_PATHS" | grep -qx "/boot/grub/grub.cfg"; then
  log "  GRUB2 引导链存在 ✓"
elif echo "$ISO_PATHS" | grep -qx "/boot/isolinux/isolinux.cfg"; then
  log "  isolinux 引导链存在 ✓"
else
  fail "未找到任何引导器配置（grub.cfg / isolinux.cfg）"
fi

# ============================================================
# 步骤 5：QEMU 实测启动（可选）
# ============================================================
step "=== 5/6 QEMU 实测启动 ==="
if [[ "$RUN_QEMU" -eq 0 ]]; then
  warn "  按参数要求跳过 (--no-qemu)"
  QEMU_RESULT="SKIPPED(user)"
elif ! command -v "$QEMU_BIN" >/dev/null 2>&1; then
  warn "  QEMU 不可用 ($QEMU_BIN 未安装)，跳过实测"
  warn "  → 本机无 KVM/无 sudo 时属预期；完整 PASS 验证请在 CI 环境执行"
  QEMU_RESULT="SKIPPED(qemu-unavailable)"
elif [[ ! -e /dev/kvm ]]; then
  warn "  /dev/kvm 不存在（无硬件加速），将以 TCG 模式启动（较慢）"
  QEMU_RESULT="PENDING"
else
  QEMU_RESULT="PENDING"
fi

if [[ "$QEMU_RESULT" == "PENDING" ]]; then
  # QEMU 优先用 KVM；无 /dev/kvm 则回退 TCG
  ACCEL="tcg,thread=multi"
  ACCEL_NOTE="TCG (无 KVM 加速)"
  if [[ -e /dev/kvm ]]; then
    ACCEL="kvm"
    ACCEL_NOTE="KVM (硬件加速)"
  fi
  log "  加速器: $ACCEL_NOTE"
  log "  启动: $QEMU_BIN -accel $ACCEL -cdrom $ISO_PATH -serial file:$SERIAL_LOG -m $MEM_MB -nographic"
  "$QEMU_BIN" -accel "$ACCEL" -cdrom "$ISO_PATH" -serial file:"$SERIAL_LOG" -m "$MEM_MB" -nographic \
    -display none >/dev/null 2>&1 &
  QEMU_PID=$!
  SECONDS=0
  while (( SECONDS < TIMEOUT_SEC )); do
    # ① 用户空间成功启动 = 强 PASS 信号
    if [[ -f "$SERIAL_LOG" ]] && grep -qE "Reached target (graphical|multi-user)\.target" "$SERIAL_LOG"; then
      log "  ✓ 检测到 'Reached target graphical/multi-user.target' —— 用户空间启动成功"
      QEMU_RESULT="PASS"; break
    fi
    # ② 内置语义探针跑完（该类 ISO 自检后自动 poweroff，属成功路径）
    if [[ -f "$SERIAL_LOG" ]] && grep -q "YUCHEN-DEBIAN-PROBE-DONE" "$SERIAL_LOG"; then
      log "  ✓ 检测到 'YUCHEN-DEBIAN-PROBE-DONE' —— 内置自检探针全部执行完毕"
      grep -E "PROBE-SUMMARY" "$SERIAL_LOG" | tail -1 | while IFS= read -r l; do log "    $l"; done
      QEMU_RESULT="PASS"; break
    fi
    # ③ 60 阶段完成（switch_root 成功）
    if [[ -f "$SERIAL_LOG" ]] && grep -q "switch_root to /newroot" "$SERIAL_LOG"; then
      log "  ✓ 检测到 switch_root 成功"
      QEMU_RESULT="PASS-STAGE60"; break
    fi
    # ④ 失败特征
    if [[ -f "$SERIAL_LOG" ]] && grep -qE "live-boot FAILED|PID1 will hang|stage:.*FAILED|Kernel panic|Attempted to kill init" "$SERIAL_LOG"; then
      err "  ✗ 串口出现失败特征："
      grep -E "stage:|live-boot|FAILED|PID1|panic" "$SERIAL_LOG" | tail -10 | while IFS= read -r l; do err "      $l"; done
      QEMU_RESULT="FAIL"; break
    fi
    sleep 2
  done
  [[ "$QEMU_RESULT" == "PENDING" ]] && QEMU_RESULT="FAIL(timeout ${TIMEOUT_SEC}s)"
  kill "$QEMU_PID" 2>/dev/null || true
  wait "$QEMU_PID" 2>/dev/null || true

  # ------------------------------------------------------------------
  # 阶段诊断器复核（关键）
  # ------------------------------------------------------------------
  # 裸 grep 判定有两条硬伤：
  #   ① systemd 的彩色输出用 ANSI 转义序列插断了字符串 ——
  #      "Reached target \e[0;1;39mmulti-user.target\e[0m"，
  #      裸 grep 的 "Reached target multi-user.target" 永远匹配不到；
  #   ② 更严重：只看「到达 multi-user.target」会把**坏 ISO 判成 PASS**。
  #      实测 YuchenOS-7.4.0-rc4 就是这样：引导链路走完了，但 rootfs
  #      所在介质差 88.3 MiB，EXT4 I/O error 刷屏、十几个 unit 启动失败。
  # 所以必须用诊断器做健康度复核：到达用户空间 **且** 无硬失败 才算 PASS。
  if [[ -f "$SERIAL_LOG" && -s "$SERIAL_LOG" ]]; then
    echo "" | tee -a "$LOG_FILE"
    log "=== 启动阶段诊断 ==="
    DIAG_REPORT="$WORKDIR/bootdiag.txt"
    DIAG_SHELL="$WORKDIR/bootdiag.env"

    if PYTHONPATH="$REPO_ROOT" python3 -m core.bootdiag "$SERIAL_LOG" \
        > "$DIAG_REPORT" 2>&1; then
      DIAG_RC=0
    else
      DIAG_RC=$?
    fi
    # shell 形态：HEALTH / HARD / LAST_STAGE / MISSING ...
    PYTHONPATH="$REPO_ROOT" python3 -m core.bootdiag "$SERIAL_LOG" --shell \
        > "$DIAG_SHELL" 2>/dev/null || true

    # shell 报告直接打到回归日志里（人可读）
    sed -n '1,220p' "$DIAG_REPORT" | while IFS= read -r l; do log "  $l"; done

    # 安全 eval：值来自 shlex.quote 转义过的键值对
    DIAG_HEALTH="UNKNOWN"; DIAG_HARD="-"; DIAG_LAST="-"; DIAG_MISSING="-"
    DIAG_SOFT="-"; DIAG_WCOORD="-"
    if [[ -f "$DIAG_SHELL" ]]; then
      # shellcheck disable=SC1090
      eval "$(grep -E '^(HEALTH|HEALTH_CN|HARD|SOFT|CATEGORIES|REACHED_USERSPACE|LAST_STAGE|MISSING|WARN_COORD)=' "$DIAG_SHELL" || true)"
      DIAG_HEALTH="${HEALTH:-UNKNOWN}"
      DIAG_HARD="${HARD:--}"
      DIAG_SOFT="${SOFT:--}"
      DIAG_WCOORD="${WARN_COORD:--}"
      DIAG_LAST="${LAST_STAGE:--}"
      DIAG_MISSING="${MISSING:--}"
    fi

    case "$DIAG_HEALTH" in
      HEALTHY)
        log "  ✓ 健康度 HEALTHY —— 引导完成且无任何失败特征"
        ;;
      DEGRADED)
        if [[ "$DIAG_SOFT" != "-" && "$DIAG_HARD" == "-" ]]; then
          # 只有软告警时也要点出告警坐标 —— 那是排查的起点
          err "  ✗ 健康度 DEGRADED —— 引导完成，但内核报告了软告警（$DIAG_SOFT）"
          [[ "$DIAG_WCOORD" != "-" ]] && err "    告警坐标: $DIAG_WCOORD"
          err "    注意：WARN 不中断启动，仅凭「到达 multi-user.target」会误判为 PASS"
          [[ "$QEMU_RESULT" == PASS* ]] && QEMU_RESULT="FAIL(warn: $DIAG_SOFT)"
        else
          err "  ✗ 健康度 DEGRADED —— 引导完成但系统持续报错（硬失败: $DIAG_HARD）"
          err "    注意：仅凭「到达 multi-user.target」会误判为 PASS，此处判 FAIL"
          [[ "$QEMU_RESULT" == PASS* ]] && QEMU_RESULT="FAIL(degraded: $DIAG_HARD)"
        fi
        ;;
      BROKEN)
        err "  ✗ 健康度 BROKEN —— 引导中断（硬失败: $DIAG_HARD）"
        [[ "$QEMU_RESULT" == PASS* ]] && QEMU_RESULT="FAIL(broken: $DIAG_HARD)"
        ;;
      UNHEALTHY)
        err "  ✗ 健康度 UNHEALTHY —— 未到达用户空间，且有失败特征"
        [[ "$QEMU_RESULT" == PASS* ]] && QEMU_RESULT="FAIL(unhealthy)"
        ;;
      *)
        warn "  ⚠ 健康度 $DIAG_HEALTH —— 无法确认系统健康（最后阶段: $DIAG_LAST）"
        ;;
    esac
    log "  诊断报告: $DIAG_REPORT"
  fi

  # ------------------------------------------------------------------
  # 时间子系统状态复核（可选，消费同一份串口日志的 clocksource 段）
  # ------------------------------------------------------------------
  # 来自《Linux 时间子系统深度解析》：高精度/tickless 不是配置即生效，
  # clocksource 被判 unstable 会撤销高精度资格、时间源退化为 jiffies 兜底。
  # 这是 bootdiag 没覆盖的一类「软降级」。
  # 策略：BROKEN（时间源失守）覆盖 PASS 为 FAIL；DEGRADED 仅告警不拦。
  if [[ -f "$SERIAL_LOG" && -s "$SERIAL_LOG" ]]; then
    TMG_REPORT="$WORKDIR/timingdiag.txt"
    TMG_SHELL="$WORKDIR/timingdiag.env"
    if PYTHONPATH="$REPO_ROOT" python3 -m core.timingdiag "$SERIAL_LOG" \
        > "$TMG_REPORT" 2>&1; then :; fi
    PYTHONPATH="$REPO_ROOT" python3 -m core.timingdiag "$SERIAL_LOG" --shell \
        > "$TMG_SHELL" 2>/dev/null || true
    if [[ -f "$TMG_SHELL" ]]; then
      eval "$(grep -E '^(TIMING_VERDICT|TIMING_CURRENT|TIMING_UNSTABLE|TIMING_CRITICAL)=' "$TMG_SHELL" || true)"
      TMG_VERDICT="${TIMING_VERDICT:-UNKNOWN}"
      TMG_CUR="${TIMING_CURRENT:--}"
      TMG_CRIT="${TIMING_CRITICAL:-0}"
      case "$TMG_VERDICT" in
        BROKEN)
          err "  ✗ 时间子系统 BROKEN —— 时间源失守（当前: $TMG_CUR），定时器精度崩坏"
          [[ "$QEMU_RESULT" == PASS* ]] && QEMU_RESULT="FAIL(timing: $TMG_CUR)"
          ;;
        DEGRADED)
          warn "  ⚠ 时间子系统 DEGRADED —— 有降级（当前: $TMG_CUR，critical=$TMG_CRIT），不影响启动"
          ;;
        HEALTHY)
          log "  ✓ 时间子系统 HEALTHY —— clocksource 正常（$TMG_CUR）"
          ;;
        UNKNOWN)
          log "  · 时间子系统 UNKNOWN —— 日志无 clocksource 段，未做判定"
          ;;
      esac
    fi
  fi

  # ------------------------------------------------------------------
  # 调度证据分析（可选，需要 initramfs 注入 trace 探针）
  # ------------------------------------------------------------------
  # bootdiag 从**串口日志**判断失败性质（waiting / starvation），
  # 但那是间接证据。调度证据是直接的：
  #   sched_wakeup  = 进程变为可运行（起点）
  #   sched_switch  = 进程真正拿到 CPU（终点）
  # 两者按 PID 配对，才能算出「谁在等谁、等了多久」。
  # 这条方法论来自《Linux 内核》第 26 章。
  #
  # 注意：tracefs 属于被测内核自己，必须在 guest 内采集；
  # 宿主侧 tracefs 采到的是宿主内核的数据，与被测系统无关。
  if [[ -f "$SERIAL_LOG" ]] && grep -q "YUCHEN-TRACE-PROBE-BEGIN" "$SERIAL_LOG"; then
    echo "" | tee -a "$LOG_FILE"
    log "=== 调度事件分析 ==="
    TRACE_RAW="$WORKDIR/trace-raw.txt"
    TRACE_REPORT="$WORKDIR/traceanalyze.txt"
    TRACE_SHELL="$WORKDIR/traceanalyze.env"

    # 从串口日志里抽出探针输出段（探针输出夹在 BEGIN/END 标记之间）
    sed -n '/YUCHEN-TRACE-PROBE-BEGIN/,/YUCHEN-TRACE-PROBE-END/p' "$SERIAL_LOG" \
      | grep -vE 'YUCHEN-TRACE-PROBE-(BEGIN|END)' \
      | sed 's/\r$//' > "$TRACE_RAW"

    META_LINE="$(grep -oE 'YUCHEN_TRACE_META=.*' "$SERIAL_LOG" | head -1)"
    if [[ -n "$META_LINE" ]]; then
      log "  采集元数据: $META_LINE"
    fi

    if [[ ! -s "$TRACE_RAW" ]]; then
      warn "  ⚠ 探针有标记但无有效 trace 内容 —— 可能是 guest 内无 tracefs 或无 trace-cmd"
    else
      if PYTHONPATH="$REPO_ROOT" python3 -m core.traceanalyze "$TRACE_RAW" \
          > "$TRACE_REPORT" 2>&1; then
        TRACE_RC=0
      else
        TRACE_RC=$?
      fi
      PYTHONPATH="$REPO_ROOT" python3 -m core.traceanalyze "$TRACE_RAW" --shell \
        > "$TRACE_SHELL" 2>/dev/null || true

      sed -n '1,120p' "$TRACE_REPORT" | while IFS= read -r l; do log "  $l"; done

      DIAG_T_VERDICT="NO_DATA"; DIAG_T_STARVED="-"; DIAG_T_NEVER="-"
      if [[ -f "$TRACE_SHELL" ]]; then
        # shellcheck disable=SC1090
        eval "$(grep -E '^(TRACE_VERDICT|TRACE_STARVED|TRACE_NEVER_SCHED)=' "$TRACE_SHELL" || true)"
        DIAG_T_VERDICT="${TRACE_VERDICT:-NO_DATA}"
        DIAG_T_STARVED="${TRACE_STARVED:--}"
        DIAG_T_NEVER="${TRACE_NEVER_SCHED:--}"
      fi

      case "$DIAG_T_VERDICT" in
        HEALTHY)
          log "  ✓ 调度 HEALTHY —— 唤醒/切入配对正常，无饥饿"
          ;;
        STARVED)
          err "  ✗ 调度 STARVED —— 存在调度饥饿（被抢占: $DIAG_T_NEVER, 长等待: $DIAG_T_STARVED）"
          err "    这证实了 bootdiag 的 starvation 怀疑：进程可运行但拿不到 CPU"
          [[ "$QEMU_RESULT" == PASS* ]] && QEMU_RESULT="FAIL(starved: $DIAG_T_NEVER)"
          ;;
        WAITING)
          warn "  ⚠ 调度 WAITING —— 有唤醒未完成，但不像被抢占（更可能是等条件）"
          ;;
        *)
          warn "  ⚠ 调度证据不足（$DIAG_T_VERDICT）—— 无法给出调度层结论"
          ;;
      esac
      log "  调度报告: $TRACE_REPORT"
    fi
  else
    log "  （未检测到调度探针标记，跳过调度分析 —— 需 TRACE_PROBE=1 生成 ISO）"
  fi

  [[ "$QEMU_RESULT" == FAIL* ]] && fail "QEMU 实测未通过"
fi

# ============================================================
# 步骤 6：汇总判定
# ============================================================
step "=== 6/6 汇总 ==="
log "  载荷类型: $PAYLOAD_TYPE"
log "  QEMU 实测: $QEMU_RESULT"

echo "" | tee -a "$LOG_FILE"
if [[ "$FAIL_COUNT" -eq 0 ]]; then
  echo "==========================================" | tee -a "$LOG_FILE"
  if [[ "$QEMU_RESULT" == PASS* ]]; then
    log "  ${GREEN}REGRESSION TEST: PASS${NC}  (含 QEMU 实测)"
  else
    log "  ${GREEN}REGRESSION TEST: PASS${NC}  (静态校验全过；QEMU: $QEMU_RESULT)"
    warn "注意: 未执行 QEMU 实测，完整 PASS 验证请在 CI (含 KVM) 环境复跑"
  fi
  echo "==========================================" | tee -a "$LOG_FILE"
  log "详细日志: $LOG_FILE"
  log "串口日志: $SERIAL_LOG"
  exit 0
else
  echo "==========================================" | tee -a "$LOG_FILE"
  err "  REGRESSION TEST: FAIL  ($FAIL_COUNT 项检查未通过)"
  echo "==========================================" | tee -a "$LOG_FILE"
  log "详细日志: $LOG_FILE"
  [[ -f "$SERIAL_LOG" ]] && log "串口日志: $SERIAL_LOG"
  exit 1
fi
