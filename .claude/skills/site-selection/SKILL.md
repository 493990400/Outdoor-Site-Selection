---
name: site-selection
description: >-
  Find outdoor land parcels matching terrain requirements using SRTM DEM analysis.
  Use when the user asks to "find land", "select a site", "locate a campsite",
  "找块地", "选址", or any terrain-based site search with elevation/slope/openness
  criteria. Handles Chinese and English location names.
argument-hint: "<location> [--target-area <亩>] [--max-slope <度>] [--preset <场景>]"
allowed-tools: [Bash, Read]
---

# 户外选址 Skill

## 功能概述

根据用户指定的地点和地形要求（高程、坡度、开阔度），自动：
1. 地理编码：地名 → 经纬度坐标 + 边界范围
2. 获取 SRTM 30m DEM 数字高程数据
3. 计算坡度、高程百分位、局部地形起伏度
4. 筛选 + 空间聚类 → 候选地块
5. 综合评分排序
6. 输出 KML 文件（可在 Google Earth 中打开验证）

## 触发条件

用户消息中包含以下意图时触发：
- "找块地"、"选址"、"找露营地"、"找营地"、"找建房地"
- "帮我找到...的地块"、"有什么平坦的地方"
- "find land"、"select a site"、"locate a campsite"
- 描述了地形要求（高程、坡度、开阔度、面积）+ 地点

## 执行流程

### 第一步：解析用户需求

从用户自然语言中提取以下参数：
- **location**: 地点名称（城市/区/镇/村/山名）
- **target_area_mu**: 期望地块大小（亩），用户未说明则不传
- **max_slope**: 最大坡度（度），根据用语推断：
  - "非常平坦"/"完全平整" → 3°
  - "平坦"/"平缓"/"开阔" → 5°
  - "有点坡度也行"/"缓坡" → 10°
- **elevation_preference**: 
  - "山顶"/"地势高"/"最高处" → elevation_percentile=0.20
  - "山腰"/"半山" → elevation_percentile=0.50
  - 未说明 → 使用默认值（0.30）
- **preset**: 根据用途自动选择场景预设：
  - 露营/帐篷 → camping
  - 建房/盖房/宅基地 → building
  - 种植/农业/农场 → farming
  - 观景/观景台/瞭望 → viewpoint

### 第二步：运行选址流水线

```bash
cd /Users/cc/Desktop/Outdoor-Site-Selection
python -m outdoor_site_selection select "<location>" \
  [--target-area-mu <亩>] \
  [--max-slope <度>] \
  [--elevation-percentile <值>] \
  [--preset <场景>] \
  [--expand-km <扩展范围>] \
  [--output-dir ./output] \
  [--max-candidates 10]
```

**参数说明**：
| 参数 | 默认值 | 说明 |
|------|--------|------|
| `--target-area-mu` | 10 | 期望地块面积（亩） |
| `--max-slope` | 10 | 最大坡度（度） |
| `--elevation-percentile` | 0.30 | 高程前 N% 区域 |
| `--expand-km` | 5 | 搜索范围扩展（km） |
| `--preset` | - | 场景预设：camping/building/farming/viewpoint |
| `--max-candidates` | 10 | 最大输出候选数 |
| `--output-dir` | ./output | KML 输出目录 |

### 第三步：呈现结果

流水线完成后，向用户报告：
1. 找到的候选地块总数
2. Top 3 候选的关键指标（面积、高程、坡度、评分）
3. KML 文件路径
4. 下一步操作指引：在 Google Earth 中打开 KML 验证

### 第四步：交互式调整

如果用户对结果不满意：
- "坡度太大了" → 降低 `--max-slope`
- "面积太小了" → 增大 `--target-area-mu`
- "地势不够高" → 降低 `--elevation-percentile`（如 0.10）
- "太远了" → 缩小 `--expand-km`
- "没有结果" → 建议放宽限制条件

## 常见问题处理

### 无 DEM 覆盖
告知用户该区域 SRTM 数据不可用，建议扩大搜索范围或更换附近地点。

### 无候选地块
自动建议：
- 放宽坡度限制（如 10° → 15°）
- 降低高程要求（如前 30% → 前 50%）
- 扩大搜索范围（如 5km → 10km）

### 地点解析失败
建议用户使用更具体的地名，包含省/市/区/镇等层级信息。

### API Key 未配置
提醒用户：
- 注册 OpenTopography 免费 API Key：https://portal.opentopography.org/
- 在 `.env` 文件中设置 `OPENTOPOGRAPHY_API_KEY=<your_key>`

## 场景预设参考

| 场景 | 高程 | 坡度 | 最小面积 |
|------|------|------|----------|
| camping (露营地) | 前 30% | < 5° | 1 亩 |
| building (建房) | 前 20% | < 3° | 0.5 亩 |
| farming (农业) | 前 40% | < 10° | 5 亩 |
| viewpoint (观景台) | 前 10% | < 8° | 0.2 亩 |

## 输出文件

KML 文件保存在 `output/` 目录下，命名格式：
`site_selection_<地点>_<时间戳>.kml`

每个候选地块包含：
- 彩色多边形（绿色=高分，红色=低分）
- 点击查看：面积、高程、坡度、起伏度、评分
- 坐标信息
