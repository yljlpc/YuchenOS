#!/usr/bin/env python3
"""
generate_miui_icons.py — 生成 MIUI 风格图标
参考：MIUI 圆角方形容器 + 渐变色 + 线性图标叠加
"""
import os

OUTPUT_DIR = "/home/YCSM/WorkBuddy/2026-11-28-21-57-53/yuchenos-installer/gui/icons/ui_style"
os.makedirs(OUTPUT_DIR, exist_ok=True)

PALETTES = {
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

ICON_PATHS = {
    "welcome": '''<path d="M15 21v-8a1 1 0 0 0-1-1h-4a1 1 0 0 0-1 1v8" stroke="white" stroke-width="1.5" fill="none"/>
<path d="M3 10a2 2 0 0 1 .709-1.528l7-5.999a2 2 0 0 1 2.582 0l7 5.999A2 2 0 0 1 21 10v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" stroke="white" stroke-width="1.5" fill="none"/>''',
    
    "language": '''<circle cx="12" cy="12" r="10" stroke="white" stroke-width="1.5" fill="none"/>
<path d="M12 2a14.5 14.5 0 0 0 0 20 14.5 14.5 0 0 0 0-20" stroke="white" stroke-width="1.5" fill="none"/>
<path d="M2 12h20" stroke="white" stroke-width="1.5" fill="none"/>''',
    
    "keyboard": '''<rect x="2" y="4" width="20" height="16" rx="2" stroke="white" stroke-width="1.5" fill="none"/>
<path d="M10 8h.01M12 8h.01M14 8h.01M6 8h.01M7 16h10m-9-4h.01" stroke="white" stroke-width="1.5" fill="none"/>''',
    
    "disk": '''<rect x="2" y="4" width="20" height="14" rx="2" stroke="white" stroke-width="1.5" fill="none"/>
<circle cx="19" cy="17" r="1" fill="white"/>''',
    
    "mirror": '''<path d="M12 2v12" stroke="white" stroke-width="1.5" fill="none"/>
<path d="M8 8l4 4 4-4" stroke="white" stroke-width="1.5" fill="none"/>
<rect x="2" y="16" width="20" height="4" rx="2" stroke="white" stroke-width="1.5" fill="none"/>''',
    
    "user": '''<circle cx="12" cy="7" r="4" stroke="white" stroke-width="1.5" fill="none"/>
<path d="M5.5 21a6.5 6.5 0 0 1 13 0" stroke="white" stroke-width="1.5" fill="none"/>''',
    
    "advanced": '''<circle cx="12" cy="12" r="3" stroke="white" stroke-width="1.5" fill="none"/>
<path d="M12 1v3M12 20v3M4.22 4.22l2.12 2.12M17.66 17.66l2.12 2.12M1 12h3M20 12h3M4.22 19.78l2.12-2.12M17.66 6.34l2.12-2.12" stroke="white" stroke-width="1.5" fill="none" stroke-linecap="round"/>''',
    
    "peripheral": '''<path d="M5 12.55a11 11 0 0 1 14.08 0" stroke="white" stroke-width="1.5" fill="none"/>
<path d="M1.42 9a16 16 0 0 1 21.16 0" stroke="white" stroke-width="1.5" fill="none"/>
<path d="M8.53 16.11a6 6 0 0 1 6.95 0" stroke="white" stroke-width="1.5" fill="none"/>
<circle cx="12" cy="20" r="1" fill="white"/>''',
    
    "install": '''<path d="M8 21v-2H4q-.825 0-1.412-.587T2 17V5q0-.825.588-1.412T4 3h8v2H4v12h16v-3h2v3q0 .825-.587 1.413T20 19h-4v2zm9-7l-5-5l1.4-1.4l2.6 2.575V3h2v7.175L20.6 7.6L22 9z" stroke="white" stroke-width="1.5" fill="none"/>''',
    
    "done": '''<polyline points="20 6 9 17 4 12" stroke="white" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>''',
    
    "arrow-left": '''<path d="M19 12H5M12 19l-7-7 7-7" stroke="white" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>''',
    
    "arrow-right": '''<path d="M5 12h14M12 5l7 7-7 7" stroke="white" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'''
}


def generate_icon(name):
    palette = PALETTES[name]
    icon_data = ICON_PATHS.get(name, "")
    
    svg_lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48" width="48" height="48">',
        '  <defs>',
        f'    <linearGradient id="grad_{name}" x1="0%" y1="0%" x2="100%" y2="100%">',
        f'      <stop offset="0%" stop-color="{palette["c1"]}"/>',
        f'      <stop offset="100%" stop-color="{palette["c2"]}"/>',
        '    </linearGradient>',
        '    <filter id="shadow">',
        '      <feDropShadow dx="0" dy="2" stdDeviation="2" flood-opacity="0.15"/>',
        '    </filter>',
        '  </defs>',
        '',
        '  <rect x="4" y="4" width="40" height="40" rx="12" ry="12" ',
        f'        fill="url(#grad_{name})" filter="url(#shadow)"/>',
        '',
        '  <g transform="translate(12, 12)">',
        icon_data,
        '  </g>',
        '</svg>'
    ]
    
    return '\n'.join(svg_lines)


def main():
    print(f"生成 MIUI 风格图标到: {OUTPUT_DIR}")
    
    for name in PALETTES.keys():
        svg_content = generate_icon(name)
        filepath = os.path.join(OUTPUT_DIR, f"{name}.svg")
        
        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(svg_content)
        
        size = len(svg_content)
        print(f"✓ {name}: {size} bytes")
    
    print(f"\n共生成 {len(PALETTES)} 个图标")


if __name__ == "__main__":
    main()
