#!/usr/bin/env python3
"""
scripts/wallpaper_processor.py — 壁纸批量处理内置工具
======================================================

能力（以后新增图片直接跑本脚本即可自动处理）：
1. 去白边：检测并裁剪图片四周的均匀白色/近白边框带
   - 判定标准：连续 ≥3px 的边缘带，其中 ≥85% 像素近白（RGB 各通道 > threshold）
   - 安全护栏：裁剪后内容区必须 ≥ 原图 60%，防止把浅色天空等
     壁纸本体误当白边裁掉；无白边的图原样保留（只重命名）
2. 自动命名：按主色调/场景生成中文描述名 + 分辨率后缀
   - 格式：壁纸-<场景描述>-<宽>x<高>.jpg
   - 场景识别：天空（蓝+亮）/ 森林（绿）/ 日落（暖色）/
     夜景（暗+蓝）/ 梦幻（紫）/ 抽象（低饱和）/ 海洋（深蓝）

用法：
    python3 scripts/wallpaper_processor.py <输入目录> <输出目录> [选项]

选项：
    --dry-run      只报告不写文件
    --recursive    递归扫描子目录
    --threshold N  近白判定阈值（默认 235，越大越宽松）
    --min-band N   最小白边宽度 px（默认 3）
    --quality N    JPEG 保存质量（默认 92）

依赖：Pillow（宿主机侧工具，非安装器运行时依赖）
"""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass

try:
    from PIL import Image
except ImportError:
    print("需要 Pillow：pip install Pillow（或 apt install python3-pil）",
          file=sys.stderr)
    sys.exit(2)

# 近白判定：RGB 三通道全部高于阈值
WHITE_THRESHOLD = 235
MIN_BAND_WIDTH = 3          # 白边最小宽度（px），小于此视为噪点
MIN_CONTENT_RATIO = 0.60    # 裁剪后内容区占原图比例下限（防误裁）
BAND_WHITE_RATIO = 0.85     # 边缘带内近白像素占比下限
JPEG_QUALITY = 92

# 场景命名规则：(判定函数, 名称)
# 判定基于 64x36 缩略图的平均 RGB + 饱和度 + 亮度


@dataclass
class CropResult:
    """单图处理结果。"""
    src: str
    dst: str
    cropped: bool
    box: tuple[int, int, int, int] | None  # (left, upper, right, lower)
    name: str
    reason: str


def _near_white(rgb: tuple[int, int, int], threshold: int) -> bool:
    """RGB 三通道均高于阈值 → 近白。"""
    return rgb[0] > threshold and rgb[1] > threshold and rgb[2] > threshold


def detect_white_border(im: Image.Image, threshold: int,
                        min_band: int) -> tuple[int, int, int, int] | None:
    """检测四周均匀白边，返回内容区 bbox (l, u, r, lo)；无白边返回 None。

    算法：行/列方向统计近白占比 → 从各边向内数连续近白 run，
    ≥min_band 且占比 ≥BAND_WHITE_RATIO 才视为白边。边缘连续-run 语义
    保证对侧白边不会串扰；JPEG 1px 毛边由 min_band=3 过滤。
    """
    rgb = im.convert("RGB")
    w, h = rgb.size
    px = rgb.load()

    def white_ratio_row(y: int) -> float:
        step = max(1, w // 256)
        n = 0
        cnt = 0
        for x in range(0, w, step):
            if _near_white(px[x, y], threshold):
                cnt += 1
            n += 1
        return cnt / max(1, n)

    def white_ratio_col(x: int) -> float:
        step = max(1, h // 256)
        n = 0
        cnt = 0
        for y in range(0, h, step):
            if _near_white(px[x, y], threshold):
                cnt += 1
            n += 1
        return cnt / max(1, n)

    def edge_run_row_from_top() -> int:
        """从 y=0 向下数连续近白行数（≥min_band 才算白边）。"""
        run = 0
        for y in range(h):
            if white_ratio_row(y) >= BAND_WHITE_RATIO:
                run += 1
            else:
                break
        return run if run >= min_band else 0

    def edge_run_row_from_bottom() -> int:
        """从 y=h-1 向上数连续近白行数。"""
        run = 0
        for y in range(h - 1, -1, -1):
            if white_ratio_row(y) >= BAND_WHITE_RATIO:
                run += 1
            else:
                break
        return run if run >= min_band else 0

    def edge_run_col_from_left() -> int:
        """从 x=0 向右数连续近白列数。"""
        run = 0
        for x in range(w):
            if white_ratio_col(x) >= BAND_WHITE_RATIO:
                run += 1
            else:
                break
        return run if run >= min_band else 0

    def edge_run_col_from_right() -> int:
        """从 x=w-1 向左数连续近白列数。"""
        run = 0
        for x in range(w - 1, -1, -1):
            if white_ratio_col(x) >= BAND_WHITE_RATIO:
                run += 1
            else:
                break
        return run if run >= min_band else 0

    # 边缘连续-run 语义：只数紧贴各边的白像素 run，对侧白边不会串扰
    u = edge_run_row_from_top()
    lo = h - edge_run_row_from_bottom()
    left_e = edge_run_col_from_left()
    r = w - edge_run_col_from_right()

    # 完全没有白边 → 原样保留
    if left_e == 0 and u == 0 and r == w and lo == h:
        return None

    # 安全护栏：内容区不得小于原图 60%
    if (r - left_e) * (lo - u) < MIN_CONTENT_RATIO * w * h:
        return None
    if r - left_e < 32 or lo - u < 32:
        return None
    return (left_e, u, r, lo)


def describe_scene(im: Image.Image) -> str:
    """按主色调生成中文场景描述（用于自动命名）。"""
    small = im.convert("RGB").resize((64, 36))
    px = small.load()
    n = 64 * 36
    rs = gs = bs = 0
    for y in range(36):
        for x in range(64):
            r, g, b = px[x, y]
            rs += r
            gs += g
            bs += b
    r, g, b = rs // n, gs // n, bs // n
    mx, mn = max(r, g, b), min(r, g, b)
    sat = (mx - mn) / mx if mx else 0.0
    bright = (r + g + b) / 3 / 255

    # 夜空：整体暗 + 蓝色主导
    if bright < 0.35 and b > r * 1.2:
        return "夜空"
    # 日落：暖色主导且亮度中等偏高
    if r > g > b and bright > 0.45:
        return "日落"
    # 梦幻：紫主导（r、b 都大于 g）——先于天空判定，紫调优先
    if r > g and b > g and sat > 0.2:
        return "梦幻"
    # 天空：高亮 + 蓝主导 + 有一定饱和
    if bright > 0.55 and b >= r and sat > 0.15:
        return "天空"
    # 海洋：深蓝 + 亮度中低
    if b > r and b > g and bright < 0.55:
        return "海洋"
    # 森林：绿主导
    if g >= r and g >= b and sat > 0.12:
        return "森林"
    # 梦幻：紫主导
    if r > g and b > g and sat > 0.2:
        return "梦幻"
    # 抽象/极简：低饱和
    if sat < 0.12:
        return "抽象"
    return "风景"


def unique_path(out_dir: str, stem: str, ext: str) -> str:
    """避免重名：name.jpg → name-2.jpg → name-3.jpg …"""
    base = os.path.join(out_dir, stem)
    p = f"{base}{ext}"
    i = 2
    while os.path.exists(p):
        p = f"{base}-{i}{ext}"
        i += 1
    return p


def process_one(src: str, out_dir: str, threshold: int, min_band: int,
                quality: int, dry_run: bool) -> CropResult | None:
    """处理单张图：去白边 + 自动命名 + 保存（dry-run 只报告）。"""
    try:
        im = Image.open(src)
        im.load()
    except Exception as e:
        print(f"  ✗ 无法打开 {os.path.basename(src)}: {e}")
        return None

    w, h = im.size
    box = detect_white_border(im, threshold, min_band)
    scene = describe_scene(im)

    if box is not None:
        l, u, r, lo = box
        content = im.crop(box)
        reason = (f"裁掉白边 {l}px 上/{u}px 左/{w - r}px 右/{h - lo}px 下 "
                  f"→ {r - l}x{lo - u}")
        dst_img = content
        dst_w, dst_h = r - l, lo - u
    else:
        reason = "无白边，原样保留"
        dst_img = im
        dst_w, dst_h = w, h
    name = f"壁纸-{scene}-{dst_w}x{dst_h}"

    # 保持原格式输出（JPEG 系统一 .jpg，PNG 系保持 .png）
    fmt = (im.format or "JPEG").upper()
    if fmt in ("JPEG", "JPG", "MPO"):
        ext = ".jpg"
    elif fmt == "PNG":
        ext = ".png"
    else:
        ext = os.path.splitext(src)[1].lower()
    dst = unique_path(out_dir, name, ext)
    if dry_run:
        print(f"  [dry-run] {os.path.basename(src)} → {name}{ext} "
              f"({reason})")
        return CropResult(src, dst, box is not None, box, name, reason)

    # 保持原格式输出（JPEG 系统一 .jpg，PNG 系保持 .png）
    fmt = (im.format or "JPEG").upper()
    if fmt in ("JPEG", "JPG", "MPO"):
        ext = ".jpg"
    elif fmt == "PNG":
        ext = ".png"
    dst = unique_path(out_dir, name, ext)
    if fmt in ("JPEG", "JPG", "MPO"):
        dst_img.save(dst, "JPEG", quality=quality)
    else:
        dst_img.save(dst, fmt)
    print(f"  ✓ {os.path.basename(src)} → {os.path.basename(dst)} ({reason})")
    return CropResult(src, dst, box is not None, box, name, reason)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="壁纸批量处理：自动去白边 + 自动命名")
    ap.add_argument("input_dir", help="输入目录（图片所在）")
    ap.add_argument("output_dir", help="输出目录（处理结果）")
    ap.add_argument("--dry-run", action="store_true",
                    help="只报告不写文件")
    ap.add_argument("--recursive", action="store_true",
                    help="递归扫描子目录")
    ap.add_argument("--threshold", type=int, default=WHITE_THRESHOLD,
                    help=f"近白判定阈值（默认 {WHITE_THRESHOLD}）")
    ap.add_argument("--min-band", type=int, default=MIN_BAND_WIDTH,
                    help=f"最小白边宽度 px（默认 {MIN_BAND_WIDTH}）")
    ap.add_argument("--quality", type=int, default=JPEG_QUALITY,
                    help=f"JPEG 保存质量（默认 {JPEG_QUALITY}）")
    args = ap.parse_args(argv)

    if not os.path.isdir(args.input_dir):
        print(f"输入目录不存在: {args.input_dir}", file=sys.stderr)
        return 2
    if not args.dry_run:
        os.makedirs(args.output_dir, exist_ok=True)

    exts = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
    if args.recursive:
        pairs = []
        for root, _dirs, fnames in os.walk(args.input_dir):
            for fn in fnames:
                if os.path.splitext(fn)[1].lower() in exts:
                    pairs.append((root, fn))
    else:
        pairs = []
        for entry in sorted(os.listdir(args.input_dir)):
            p = os.path.join(args.input_dir, entry)
            if os.path.isfile(p) and os.path.splitext(entry)[1].lower() in exts:
                pairs.append((args.input_dir, entry))

    files = [os.path.join(root, fn) for root, fn in pairs]

    print(f"输入: {args.input_dir}")
    print(f"输出: {args.output_dir}"
          f"{'（dry-run）' if args.dry_run else ''}")
    print(f"参数: threshold={args.threshold} min_band={args.min_band} "
          f"quality={args.quality}\n")

    n_crop = n_keep = 0
    for p in files:
        r = process_one(p, args.output_dir, args.threshold, args.min_band,
                        args.quality, args.dry_run)
        if r is None:
            continue
        if r.cropped:
            n_crop += 1
        else:
            n_keep += 1

    print(f"\n完成: {len(files)} 张 | 裁掉白边 {n_crop} | 原样保留 {n_keep}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
