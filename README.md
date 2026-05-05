# Outdoor Site Selection · 户外选址工具

根据地形要求（高程、坡度、开阔度）在指定区域自动查找候选地块，输出 KML 文件供 Google Earth 验证。

**核心思路**：用 SRTM 30m DEM 数字高程数据做栅格计算，替代人工"读等高线图"。

## 快速开始

```bash
# 1. 克隆并安装
git clone <repo-url>
cd Outdoor-Site-Selection
pip install -e .

# 2. 注册免费 API Key
#    https://portal.opentopography.org/ （免费注册，秒批）
cp .env.example .env
# 编辑 .env，填入 OPENTOPOGRAPHY_API_KEY=<你的key>

# 3. 运行
python -m outdoor_site_selection select "成都天府新区太平镇"
```

## Claude Code Skill 用法

本项目包含一个 Claude Code Skill（`.claude/skills/site-selection/SKILL.md`），安装后在 Claude Code 中直接用自然语言交互：

```
选址成都天府新区太平镇，10亩左右的山顶开阔地块
找北京密云水库北岸适合露营的平坦地块
```

Skill 会自动解析你的需求、匹配场景预设、运行分析并呈现结果。

### Skill 触发条件

- 中文："找块地"、"选址"、"找露营地"、"找建房地"
- 英文："find land"、"select a site"、"locate a campsite"
- 描述地形要求 + 地点的消息

## 命令行用法

```bash
# 基础用法
python -m outdoor_site_selection select "成都天府新区太平镇"

# 指定参数
python -m outdoor_site_selection select "成都天府新区太平镇" \
  --target-area-mu 10 \      # 期望地块面积（亩）
  --max-slope 5 \             # 最大坡度（度）
  --elevation-percentile 0.20 # 高程取前20%

# 使用场景预设
python -m outdoor_site_selection select "北京密云水库北岸" \
  --preset camping \          # 露营场景
  --output-dir ./output

# 查看所有选项
python -m outdoor_site_selection select --help
```

## 参数说明

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `--target-area-mu`, `-a` | 10 | 期望地块面积（亩） |
| `--max-slope`, `-s` | 10 | 最大坡度（度），越小越平坦 |
| `--elevation-percentile`, `-e` | 0.15 | 高程百分位，0.10=取前10%最高处 |
| `--expand-km`, `-x` | 5 | 搜索范围扩展（km） |
| `--preset`, `-p` | - | 场景预设 |
| `--max-candidates`, `-n` | 10 | 最大输出候选数 |
| `--output-dir`, `-o` | ./output | KML 输出目录 |

## 场景预设

| 场景 | 高程 | 坡度 | 最小面积 | 适用 |
|------|------|------|----------|------|
| `camping` | 前 30% | < 5° | 1 亩 | 帐篷露营地 |
| `building` | 前 20% | < 3° | 0.5 亩 | 建房/宅基地 |
| `farming` | 前 40% | < 10° | 5 亩 | 农业种植 |
| `viewpoint` | 前 10% | < 8° | 0.2 亩 | 观景台/瞭望点 |

## 工作流程

```
地名 → 地理编码 → DEM获取 → 地形分析 → 像素筛选 → 空间聚类 → 评分排序 → KML输出
```

1. **地理编码**：地名 → 经纬度 + 行政区划边界（OSM Nominatim）
2. **DEM 获取**：SRTM 30m 数据（OpenTopography API，本地缓存）
3. **地形分析**：坡度 + 高程百分位 + 局部地形起伏度
4. **像素筛选**：多条件布尔掩码（高程 × 坡度 × 开阔度 × 行政边界）
5. **空间聚类**：DBSCAN 聚类 → 候选多边形
6. **综合评分**：高程 40% + 面积 25% + 开阔度 20% + 坡度 15%
7. **KML 输出**：带样式多边形，可在 Google Earth 中打开验证

## 地形分析原理

| 人读等高线图的判断 | 程序等价操作 |
|---|---|
| "等高线稀疏、间距宽" | 坡度 < 阈值（numpy.gradient） |
| "这里是制高点" | 高程 > 区域分位值 |
| "四周开阔无遮挡" | 局部地形起伏度（窗口内 max-min） |
| "等高线封闭区域" | DBSCAN 空间聚类 |

## 输出说明

KML 文件在 `output/` 目录下，命名格式：`site_selection_<地点>_<时间戳>.kml`

每个候选地块包含：
- 彩色线框多边形（绿→黄→红 = 优→劣）
- 点击查看详细指标：面积、高程、坡度、起伏度、评分
- 行政区划边界参考线

**建议在 Google Earth 中打开 KML，切换到 3D 视图验证候选地块的实际地形。**

## 依赖

- Python ≥ 3.10
- 纯 Python 依赖（无需 GDAL/rasterio 等系统库）：
  - numpy, scipy, scikit-learn（数值计算）
  - shapely（几何处理）
  - geopy（地理编码）
  - click（CLI）
  - requests, python-dotenv, certifi

## 环境变量

| 变量 | 必需 | 说明 |
|------|------|------|
| `OPENTOPOGRAPHY_API_KEY` | 是 | OpenTopography API Key（[免费注册](https://portal.opentopography.org/)） |
| `AMAP_KEY` | 否 | 高德地图 API Key，提升中文地名解析精度 |

## 限制与注意事项

- SRTM 30m 分辨率对小于 1 亩的地块精度有限
- 中国西部山区地形陡峭，可能需要放宽坡度和开阔度参数
- 局部地形起伏度是开阔度代理指标，非完整视域分析（Viewshed），无法替代"视野遮挡"的判断
- 结果仅供初步筛选，需人工现场踏勘确认

## License

MIT
