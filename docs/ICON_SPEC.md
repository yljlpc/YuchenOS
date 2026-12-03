# YuchenOS 图标设计规范 v1.0

> **此规范为强制标准，所有新增图标必须遵循。**

## 核心原则

1. **统一性** — 全套图标视觉风格一致
2. **可读性** — 小尺寸下仍清晰可辨
3. **品牌识别** — 渐变色体现 YuchenOS 活力形象

## 设计规范

### 容器规格
| 属性 | 值 | 说明 |
|------|-----|------|
| 画布尺寸 | 48 × 48 px | 标准图标尺寸 |
| 背景形状 | 圆角正方形 | rx = ry = 12px (~25% 圆角比) |
| 安全区域 | 8px 内边距 | 内容不要贴边 |
| 实际内容区 | 32 × 32 px | 中心区域 |

### 颜色系统
```xml
<!-- 渐变色定义 -->
<linearGradient id="grad_[icon]" x1="0%" y1="0%" x2="100%" y2="100%">
  <stop offset="0%" stop-color="[c1]"/>
  <stop offset="100%" stop-color="[c2]"/>
</linearGradient>
```

### 图标样式
| 属性 | 值 | 说明 |
|------|-----|------|
| 颜色 | 白色 #FFFFFF | 覆盖在渐变背景上 |
| 描边宽度 | 1.5px | 保持一致的视觉重量 |
| 填充 | none | 纯线性风格 |
| 端点/连接 | round | 圆润友好的感觉 |

### 阴影效果
```xml
<filter id="shadow">
  <feDropShadow dx="0" dy="2" stdDeviation="2" flood-opacity="0.15"/>
</filter>
```

## 配色板（已锁定）

| 图标名称 | 渐变起点 (c1) | 渐变终点 (c2) | 用途 |
|----------|---------------|---------------|------|
| welcome | `#FF6B6B` 珊瑚红 | `#EE5A5A` | 欢迎页 |
| language | `#4ECDC4` 青绿 | `#44A08D` | 语言选择 |
| keyboard | `#667eea` 紫罗兰 | `#764ba2` | 键盘布局 |
| disk | `#F093FB` 粉红 | `#F5576C` | 磁盘分区 |
| mirror | `#4facfe` 天蓝 | `#00f2fe` | 软件源 |
| user | `#FA709A` 粉橘 | `#FEE140` 金黄 | 用户设置 |
| advanced | `#a18cd1` 淡紫 | `#fbc2eb` | 高级选项 |
| peripheral | `#84fab0` 薄荷绿 | `#8fd3f4` | 设备体检 |
| install | `#ffecd2` 暖杏 | `#fcb69f` | 安装执行 |
| done | `#11998e` 翠绿 | `#38ef7d` | 完成状态 |
| arrow-left | `#bdc3c7` 银灰 | `#2c3e50` 深蓝 | 返回 |
| arrow-right | `#667eea` 紫罗兰 | `#764ba2` | 前进 |

## SVG 模板

```svg
<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48" width="48" height="48">
  <defs>
    <linearGradient id="grad_[name]" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="[c1]"/>
      <stop offset="100%" stop-color="[c2]"/>
    </linearGradient>
    <filter id="shadow">
      <feDropShadow dx="0" dy="2" stdDeviation="2" flood-opacity="0.15"/>
    </filter>
  </defs>

  <!-- 圆角方形背景 -->
  <rect x="4" y="4" width="40" height="40" rx="12" ry="12"
        fill="url(#grad_[name])" filter="url(#shadow)"/>

  <!-- 图标内容（缩放后居中） -->
  <g transform="translate(12, 12)">
    [icon_paths]
  </g>
</svg>
```

## 新增图标流程

1. **确认语义**: 明确图标的功能和含义
2. **选择配色**: 从已有调色板中选择或申请新配色
3. **绘制路径**: 使用 Lucide 路径数据，调整为 24×24 视图坐标
4. **套用模板**: 填入上述 SVG 模板
5. **保存位置**: `gui/icons/ui_style/[icon_name].svg`
6. **注册映射**: 在 `gui/icon_engine.py` 的 `STAGE_ICONS` 中添加对应关系

## 禁止事项

- ❌ 不得修改现有配色和尺寸规范
- ❌ 不得使用填充图标（必须保持线性）
- ❌ 不得使用圆角超过 25% 的背景（必须保持 square-ish 风格）
- ❌ 不得引入其他设计风格（如拟物、扁平、等距等混合）

---
*规范版本: v1.0 | 生效日期: 2026-12-03*