#!/usr/bin/env python3
"""
tests/test_wallpaper_processor.py — 壁纸处理器合成自测
========================================================

覆盖 scripts/wallpaper_processor.py 的核心算法（全部合成图驱动，
不依赖真实壁纸）：
  1. detect_white_border：四周/单边/不对称白边精确裁剪
  2. 防误裁：全浅色图、1px 毛边、无白边原图不动
  3. describe_scene：六类场景命名路由
  4. process_one：dry-run 报告 + 实际落盘 + 重名去重

环境缺 Pillow 时自动 skip（宿主侧工具，非安装器运行时依赖）。
运行：python3 tests/test_wallpaper_processor.py
"""

from __future__ import annotations

import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(
    os.path.dirname(__file__), "..", "scripts"))

try:
    from PIL import Image, ImageOps
except ImportError:
    print("SKIP: Pillow 不可用（宿主侧工具依赖）")
    sys.exit(0)

from wallpaper_processor import (
    detect_white_border,
    describe_scene,
    process_one,
)

PASS = 0
FAIL = 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ✓ {name}")
    else:
        FAIL += 1
        print(f"  ✗ {name} {detail}")


def make_scene(color: tuple[int, int, int], size=(200, 120)) -> Image.Image:
    """纯色场景图（用于场景命名测试）。"""
    return Image.new("RGB", size, color)


def make_gradient(size=(300, 200)) -> Image.Image:
    """合成渐变底图（避免依赖真实壁纸文件）。"""
    im = Image.new("RGB", size)
    px = im.load()
    w, h = size
    for y in range(h):
        for x in range(w):
            px[x, y] = (x * 255 // max(1, w - 1), y * 255 // max(1, h - 1),
                        128)
    return im


def main() -> int:
    src = make_gradient()

    print("=== detect_white_border ===")
    w, h = src.size
    b = ImageOps.expand(src, border=20, fill=(255, 255, 255))
    check("四周 20px 白边精确裁回",
          detect_white_border(b, 235, 3) == (20, 20, w + 20, h + 20),
          str(detect_white_border(b, 235, 3)))
    b30 = ImageOps.expand(src, border=30, fill=(250, 250, 248))
    check("30px 近白边（250²）精确裁回",
          detect_white_border(b30, 235, 3) == (30, 30, w + 30, h + 30))
    p = ImageOps.expand(src, border=(15, 0, 0, 0), fill=(255, 255, 255))
    check("单边白边（左15）只裁左边",
          detect_white_border(p, 235, 3) == (15, 0, w + 15, h))
    tb = ImageOps.expand(src, border=(25, 25, 25, 25), fill=(255, 255, 255))
    check("四边各 25px 精确裁回",
          detect_white_border(tb, 235, 3) == (25, 25, w + 25, h + 25))
    asym = ImageOps.expand(src, border=(0, 8, 10, 0), fill=(255, 255, 255))
    boxa = detect_white_border(asym, 235, 3)
    check("不对称白边（上8右10）",
          boxa == (0, 8, asym.size[0] - 10, asym.size[1]), str(boxa))

    print("=== 防误裁 ===")
    light = Image.new("RGB", (400, 300), (240, 240, 240))
    check("全浅色图不误裁", detect_white_border(light, 235, 3) is None)
    check("无白边原图不动", detect_white_border(src, 235, 3) is None)
    fringe = ImageOps.expand(src, border=1, fill=(255, 255, 255))
    check("1px JPEG 毛边不触发", detect_white_border(fringe, 235, 3) is None)
    # 2px 毛边也过滤（min_band=3）
    fringe2 = ImageOps.expand(src, border=2, fill=(255, 255, 255))
    check("2px 毛边不触发", detect_white_border(fringe2, 235, 3) is None)

    print("=== describe_scene ===")
    cases = [
        ((10, 20, 60), "夜空"),      # 暗 + 蓝主导
        ((220, 150, 60), "日落"),    # 暖色主导 + 中高亮度
        ((120, 170, 240), "天空"),   # 高亮 + 蓝主导
        ((40, 110, 180), "海洋"),    # 亮蓝（中高亮度）
        ((60, 150, 70), "森林"),     # 绿主导
        ((150, 80, 190), "梦幻"),    # 紫主导
        ((180, 180, 180), "抽象"),   # 低饱和
    ]
    for color, expect in cases:
        got = describe_scene(make_scene(color))
        check(f"{expect} 场景识别", got == expect, f"got={got}")

    print("=== process_one ===")
    with tempfile.TemporaryDirectory() as tmp:
        # dry-run 不落盘
        bordered = ImageOps.expand(src, border=10, fill=(255, 255, 255))
        bp = os.path.join(tmp, "bordered.jpg")
        bordered.save(bp, "JPEG")
        r = process_one(bp, tmp, 235, 3, 92, dry_run=True)
        # JPEG 压缩使边缘 run 可能差 1~2px，容差断言
        ok_box = (r.box is not None and r.cropped
                  and abs(r.box[0] - 10) <= 2 and abs(r.box[1] - 10) <= 2
                  and abs(r.box[2] - (w + 10)) <= 2
                  and abs(r.box[3] - (h + 10)) <= 2)
        check("dry-run 报告裁剪", ok_box, str(r.box))
        check("dry-run 不落盘", not os.path.exists(r.dst)
              or r.dst != os.path.join(tmp, "壁纸-天空-300x200.jpg")
              and not any(f.startswith("壁纸-") for f in os.listdir(tmp)))

        # 实际处理 + 重名去重
        r2 = process_one(bp, tmp, 235, 3, 92, dry_run=False)
        check("实际处理落盘", os.path.exists(r2.dst))
        import re as _re
        check("命名含场景+分辨率",
              bool(_re.match(r"壁纸-.+-\d+x\d+\.jpg",
                             os.path.basename(r2.dst))),
              r2.name)
        r3 = process_one(bp, tmp, 235, 3, 92, dry_run=False)
        check("重名自动加序号",
              os.path.basename(r3.dst) != os.path.basename(r2.dst)
              and "-2" in os.path.basename(r3.dst),
              os.path.basename(r3.dst))

        # 无白边图也处理（只重命名）
        plain = os.path.join(tmp, "plain.jpg")
        src.save(plain, "JPEG")
        r4 = process_one(plain, tmp, 235, 3, 92, dry_run=False)
        check("无白边原样保留", not r4.cropped and os.path.exists(r4.dst))

    print(f"\nResults: {PASS}/{PASS + FAIL} passed")
    if FAIL:
        print("FAILED")
        return 1
    print("=== 壁纸处理器自测全部通过 ✓ ===")
    return 0


if __name__ == "__main__":
    sys.exit(main())
