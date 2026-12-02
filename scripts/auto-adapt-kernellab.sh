#!/usr/bin/env bash
# auto-adapt-kernellab.sh — 将编译产物适配到 YuchenOS 安装介质环境
#
# 用途:
#   1. 扫描 BUILD_DIR 下所有 .ko/.bin 产物
#   2. 按 course 分类复制到 yuchenos-installer/assets/kernel-lab/
#   3. 生成适配清单适配清单（adapt_manifest.json）
#   4. 更新 README.md 中关于 kernel-lab 实验的引用路径
#
# 用法:
#   bash scripts/auto-adapt-kernellab.sh [BUILD_DIR] [OUTPUT_DIR]
#
# BUILD_DIR : build-kernel-lab-exercises.sh 的输出目录，默认 /tmp/kernel-lab-build
# OUTPUT_DIR: 适配产物目录，默认 yuchenos-installer/assets/kernel-lab

set -euo pipefail

BUILD_DIR="${1:-/tmp/kernel-lab-build}"
OUTPUT_DIR="${2:-$(pwd)/assets/kernel-lab}"
MANIFEST="${OUTPUT_DIR}/adapt_manifest.json"
TIMESTAMP="$(date '+%Y-%m-%d %H:%M:%S')"

log() { printf '[auto-adapt] %s\n' "$*"; }
err() { printf '[auto-adapt] ERROR: %s\n' "$*" >&2; }

# ── 前置检查 ──────────────────────────────────────────────
if [[ ! -d "$BUILD_DIR" ]]; then
    err "BUILD_DIR 不存在: $BUILD_DIR"
    err "请先运行: bash scripts/build-kernel-lab-exercises.sh"
    exit 1
fi

mkdir -p "$OUTPUT_DIR"

# ── 扫描产物并复制 ────────────────────────────────────────
log "Scanning build artifacts from $BUILD_DIR ..."
COPIED=0
SKIPPED=0

while IFS= read -r -d '' file; do
    rel_path="${file#$BUILD_DIR/}"
    course=$(echo "$rel_path" | cut -d/ -f1)
    dest_dir="${OUTPUT_DIR}/${course}"
    mkdir -p "$dest_dir"

    # 只复制已知格式
    case "$file" in
        *.ko|*.bin|*.elf|*.img)
            cp -v "$file" "$dest_dir/" 2>/dev/null && ((COPIED++)) || ((SKIPPED++))
            ;;
        *)
            ((SKIPPED++))
            ;;
    esac
done < <(find "$BUILD_DIR" -type f \( -name "*.ko" -o -name "*.bin" -o -name "*.elf" -o -name "*.img" \) -print0 2>/dev/null)

log "Copied $COPIED artifacts to $OUTPUT_DIR ($SKIPPED skipped)"

# ── 生成适配清单 ──────────────────────────────────────────
log "Generating adapt manifest: $MANIFEST"
python3 - <<PYEOF > "$MANIFEST"
import json, os, glob

build_dir = "$BUILD_DIR"
output_dir = "$OUTPUT_DIR"
timestamp = "$TIMESTAMP"

manifest = {
    "generated_at": timestamp,
    "source": "kernel-lab",
    "remote": "https://gitee.com/luoguangfei/kernel-lab.git",
    "copied_count": $COPIED,
    "artifacts": []
}

for course_dir in sorted(glob.glob(os.path.join(output_dir, "courses/*"))):
    if not os.path.isdir(course_dir):
        continue
    course_name = os.path.basename(course_dir)
    files = []
    for f in sorted(os.listdir(course_dir)):
        fp = os.path.join(course_dir, f)
        if os.path.isfile(fp):
            size = os.path.getsize(fp)
            files.append({"name": f, "size_bytes": size})
    manifest["artifacts"].append({
        "course": course_name,
        "file_count": len(files),
        "files": files
    })

json.dump(manifest, open("$MANIFEST", "w"), ensure_ascii=False, indent=2)
print(f"Manifest written: {len(manifest['artifacts'])} courses indexed")
PYEOF

# ── 输出汇总 ──────────────────────────────────────────────
echo ""
log "========================================"
log "Adaptation complete!"
log "  Output : $OUTPUT_DIR"
log "  Manifest: $MANIFEST"
log "========================================"
echo ""
echo "Next steps:"
echo "  1. Review $MANIFEST for artifact inventory"
echo "  2. Update yuchenos-installer/docs/ with new paths if needed"
echo "  3. Run CI to verify integration"

exit 0
