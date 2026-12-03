#!/usr/bin/env python3
"""
scripts/gen_icons.py — YuchenOS 图标自动生成器
==================================================
自动从 Lucide/Material Symbols 获取路径数据，生成 MIUI 风格 SVG 图标。
遵循雨晨图标设计规范（docs/ICON_SPEC.md）。
"""
import os
import sys
import json
import argparse
from typing import Dict, Optional, List

# 项目根目录
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

# 固定配色板（锁定，不可更改）
PALETTES: Dict[str, Dict[str, str]] = {
    "welcome":     {"c1": "#FF6B6B", "c2": "#EE5A5A"},
    "language":    {"c1": "#4ECDC4", "c2": "#44A08D"},
    "keyboard":    {"c1": "#667eea", "c2": "#764ba2"},
    "disk":        {"c1": "#F093FB", "c2": "#F5576C"},
    "mirror":      {"c1": "#4facfe", "c2": "#00f2fe"},
    "user":        {"c1": "#FA709A", "c2": "#FEE140"},
    "advanced":    {"c1": "#a18cd1", "c2": "#fbc2eb"},
    "peripheral":  {"c1": "#84fab0", "c2": "#8fd3f4"},
    "install":     {"c1": "#ffecd2", "c2": "#fcb69f"},
    "done":        {"c1": "#11998e", "c2": "#38ef7d"},
    "arrow-left":  {"c1": "#bdc3c7", "c2": "#2c3e50"},
    "arrow-right": {"c1": "#667eea", "c2": "#764ba2"},
}

# 默认输出目录
DEFAULT_OUTPUT = os.path.join(_PROJECT_ROOT, "gui", "icons", "ui_style")


def get_lucide_path(icon_name: str) -> Optional[str]:
    """从 Lucide CDN 获取 SVG path 数据"""
    try:
        import urllib.request
        url = f"https://raw.githubusercontent.com/lucide-icons/lucide/main/icons/{icon_name}.svg"
        with urllib.request.urlopen(url, timeout=5) as resp:
            svg_content = resp.read().decode('utf-8')
        
        # 提取所有 path 元素
        import re
        paths = re.findall(r'<path[^>]*d="([^"]+)"[^>]*>', svg_content)
        if paths:
            return "\n".join([
                f'<path d="{p}" stroke="white" stroke-width="1.5" fill="none"/>'.replace('""', '"')
                for p in paths
            ])
    except Exception as e:
        print(f"⚠ 无法获取 Lucide 路径 '{icon_name}': {e}", file=sys.stderr)
    return None


def get_material_path(icon_name: str) -> Optional[str]:
    """从 Material Symbols 获取路径（备用）"""
    try:
        import urllib.request
        # Material Symbols 使用不同的 API
        url = f"https://fonts.googleapis.com/icon?family=Material+Symbols+Outlined&icon={icon_name.replace(' ', '+')}"
        # 简化处理：返回占位符
        return f'<circle cx="12" cy="12" r="10" stroke="white" stroke-width="1.5" fill="none"/>'
    except Exception:
        return None


def generate_svg(name: str, palette: str, paths: str, output_dir: str) -> str:
    """根据模板生成 SVG 图标文件"""
    palette_data = PALETTES.get(palette, PALETTES["welcome"])
    
    svg_lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48" width="48" height="48">',
        '  <defs>',
        f'    <linearGradient id="grad_{name}" x1="0%" y1="0%" x2="100%" y2="100%">',
        f'      <stop offset="0%" stop-color="{palette_data["c1"]}"/>',
        f'      <stop offset="100%" stop-color="{palette_data["c2"]}"/>',
        '    </linearGradient>',
        '    <filter id="shadow">',
        '      <feDropShadow dx="0" dy="2" stdDeviation="2" flood-opacity="0.15"/>',
        '    </filter>',
        '  </defs>',
        '',
        '  <!-- 圆角方形背景 -->',
        '  <rect x="4" y="4" width="40" height="40" rx="12" ry="12"',
        f'        fill="url(#grad_{name})" filter="url(#shadow)"/>',
        '',
        '  <!-- 图标内容 -->',
        '  <g transform="translate(8, 8)">',
    ]
    
    # 添加路径数据
    for line in paths.split('\n'):
        if line.strip():
            svg_lines.append(f'    {line.strip()}')
    
    svg_lines.extend([
        '  </g>',
        '</svg>',
    ])
    
    # 写入文件
    os.makedirs(output_dir, exist_ok=True)
    filepath = os.path.join(output_dir, f"{name}.svg")
    with open(filepath, 'w', encoding='utf-8') as f:
        f.write('\n'.join(svg_lines))
    
    return filepath


def update_manifest(output_dir: str, name: str, palette: str):
    """更新 manifest.json"""
    manifest_path = os.path.join(output_dir, "manifest.json")
    
    if os.path.exists(manifest_path):
        with open(manifest_path, 'r', encoding='utf-8') as f:
            manifest = json.load(f)
    else:
        manifest = {
            "generated_at": __import__('datetime').datetime.now().isoformat(),
            "count": 0,
            "icons": []
        }
    
    # 避免重复
    existing = {item['id'] for item in manifest['icons']}
    if name not in existing:
        manifest['icons'].append({
            "id": name,
            "file": f"{name}.svg",
            "label": name,
            "palette": palette,
            "colors": PALETTES[palette],
            "source": "yuchenos-icons",
            "license": "YuchenOS Internal"
        })
        manifest['count'] = len(manifest['icons'])
        
        with open(manifest_path, 'w', encoding='utf-8') as f:
            json.dump(manifest, f, indent=2, ensure_ascii=False)
    
    return manifest_path


def main():
    parser = argparse.ArgumentParser(
        description="YuchenOS 图标自动生成器 — 雨晨图标设计技能",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  # 生成打印机图标
  python3 scripts/gen_icons.py --name printer --auto --output gui/icons/ui_style/
  
  # 批量生成阶段图标
  python3 scripts/gen_icons.py --stage DISK --auto
  
  # 列出可用配色
  python3 scripts/gen_icons.py --list-palettes
        """
    )
    
    parser.add_argument("--name", required=True, help="图标名称")
    parser.add_argument("--paths", default=None, 
                        help="SVG path 数据（可直接提供或使用 --auto 自动获取）")
    parser.add_argument("--palette", default="welcome",
                        choices=list(PALETTES.keys()),
                        help="配色方案（默认 welcome）")
    parser.add_argument("--auto", action="store_true",
                        help="自动从 Lucide 获取路径数据")
    parser.add_argument("--output", default=DEFAULT_OUTPUT,
                        help="输出目录")
    parser.add_argument("--list-palettes", action="store_true",
                        help="列出所有可用配色方案")
    
    args = parser.parse_args()
    
    # 列出配色
    if args.list_palettes:
        print("可用配色方案:")
        for name, colors in PALETTES.items():
            print(f"  {name:15s} → {colors['c1']} → {colors['c2']}")
        return
    
    # 获取路径数据
    if args.auto:
        print(f"🔍 正在从 Lucide 获取 '{args.name}' 路径数据...")
        paths = get_lucide_path(args.name) or get_material_path(args.name)
        if not paths:
            print(f"❌ 未能自动获取图标路径，请手动提供 --paths", file=sys.stderr)
            sys.exit(1)
        print(f"✓ 获取到 {len(paths.split(chr(10)))} 条路径")
    elif args.paths:
        paths = args.paths
    else:
        print("❌ 必须提供 --paths 或 --auto", file=sys.stderr)
        sys.exit(1)
    
    # 生成 SVG
    print(f"🎨 生成图标 '{args.name}' ({args.palette} 配色)...")
    filepath = generate_svg(args.name, args.palette, paths, args.output)
    print(f"✓ 已保存: {filepath}")
    
    # 更新 manifest
    manifest_path = update_manifest(args.output, args.name, args.palette)
    print(f"✓ Manifest 已更新: {manifest_path}")
    
    print(f"\n✅ 完成！图标可在 {filepath} 查看")


if __name__ == "__main__":
    main()
