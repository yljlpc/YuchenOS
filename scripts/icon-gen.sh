#!/usr/bin/env bash
# ============================================================
# icon-gen.sh — YuchenOS 图标生成快捷脚本
# 用法:
#   ./scripts/icon-gen.sh <icon_name> [palette] [output_dir]
# 示例:
#   ./scripts/icon-gen.sh calendar advanced
#   ./scripts/icon-gen.sh printer user gui/icons/custom/
# ============================================================
set -euo pipefail

ICON_NAME="${1:?用法: $0 <icon_name> [palette] [output]}"
PALETTE="${2:-welcome}"
OUTPUT_DIR="${3:-$(pwd)/gui/icons/ui_style}"

python3 "$(dirname "$0")/gen_icons.py" \
  --name "$ICON_NAME" \
  --palette "$PALETTE" \
  --auto \
  --output "$OUTPUT_DIR"
