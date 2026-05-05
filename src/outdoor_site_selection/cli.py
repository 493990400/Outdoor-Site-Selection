"""CLI entry point for outdoor site selection."""

from __future__ import annotations

import os
import sys
from datetime import datetime
from pathlib import Path

import click
import numpy as np
from dotenv import load_dotenv

from .config import PipelineConfig, apply_preset, PRESETS
from .exceptions import (
    OutdoorSiteSelectionError,
    GeocodeError,
    DemCoverageError,
    NoCandidatesError,
)
from .geocode import geocode_location, enrich_with_boundary
from .dem import ensure_dem
from .terrain import (
    compute_slope_degrees,
    compute_elevation_percentile_mask,
    compute_local_relief,
    compute_openness_mask,
)
from .filter import build_candidate_mask, extract_candidate_coords, mask_summary
from .cluster import cluster_candidates
from .rank import rank_sites
from .output import write_kml


def _print_header(text: str) -> None:
    width = 60
    click.echo()
    click.echo("=" * width)
    click.echo(f"  {text}")
    click.echo("=" * width)


def _print_site(site) -> None:
    color = "green" if site.composite_score >= 70 else "yellow" if site.composite_score >= 50 else "red"
    click.echo(
        f"  #{site.rank:2d}  "
        f"评分: {click.style(f'{site.composite_score:.0f}', fg=color, bold=True)}  |  "
        f"面积: {site.area_mu:.1f}亩  |  "
        f"高程: {site.elevation_mean_m:.0f}m  |  "
        f"坡度: {site.slope_mean_deg:.1f}°"
    )


def _parse_target_from_location(location: str) -> tuple[str, float | None]:
    """Extract target area from location string.
    E.g., '成都天府新区太平镇，10亩山顶' -> ('成都天府新区太平镇', 10.0)
    """
    import re
    pattern = r'(?:约|大约)?(\d+(?:\.\d+)?)\s*亩'
    match = re.search(pattern, location)
    if match:
        area = float(match.group(1))
        clean = re.sub(pattern, "", location).strip().rstrip("，,。.")
        clean = re.sub(r'(山顶|山腰|山谷|开阔|平坦|平缓|地势高)\s*地块?$', '', clean).strip()
        return clean, area
    return location, None


@click.group()
@click.version_option(version="0.1.0")
def main():
    """Outdoor Site Selection - 户外选址工具

    根据地形要求（高程、坡度、开阔度）在指定区域查找候选地块。
    输出 KML 文件供 Google Earth 验证。
    """
    pass


@main.command()
@click.argument("location")
@click.option("--target-area-mu", "-a", type=float, default=None,
              help="期望地块面积（亩），默认 10 亩")
@click.option("--max-slope", "-s", type=float, default=None,
              help="最大坡度（度），默认 10°")
@click.option("--elevation-percentile", "-e", type=float, default=None,
              help="高程百分位（取区域内前 N），默认 0.30（前30%）")
@click.option("--expand-km", "-x", type=float, default=None,
              help="搜索范围扩展（km），默认 5km")
@click.option("--output-dir", "-o", type=click.Path(), default="./output",
              help="KML 输出目录，默认 ./output")
@click.option("--max-candidates", "-n", type=int, default=10,
              help="最大输出候选数，默认 10")
@click.option("--preset", "-p", type=click.Choice(list(PRESETS.keys())),
              help="使用场景预设: camping/building/farming/viewpoint")
@click.option("--amap-key", envvar="AMAP_KEY", help="高德地图 API Key")
@click.option("--topography-key", envvar="OPENTOPOGRAPHY_API_KEY", help="OpenTopography API Key")
@click.option("--verbose", "-v", is_flag=True, help="详细输出")
def select(
    location: str,
    target_area_mu: float | None,
    max_slope: float | None,
    elevation_percentile: float | None,
    expand_km: float | None,
    output_dir: str,
    max_candidates: int,
    preset: str | None,
    amap_key: str | None,
    topography_key: str | None,
    verbose: bool,
):
    """
    查找符合地形要求的候选地块。

    LOCATION: 地点名称，如 "成都天府新区太平镇"

    \b
    示例:
      outdoor-site-selection select "成都天府新区太平镇"
      outdoor-site-selection select "成都天府新区太平镇，10亩的山顶开阔地块"
      outdoor-site-selection select "北京密云水库北岸" -p camping -a 5
    """
    load_dotenv()

    # Parse target area
    clean_location = location
    if target_area_mu is None:
        clean_location, parsed_area = _parse_target_from_location(location)
        if parsed_area is not None:
            target_area_mu = parsed_area
    if target_area_mu is None:
        target_area_mu = 10.0

    # Build config
    config = PipelineConfig(
        amap_key=amap_key or os.getenv("AMAP_KEY"),
        topography_api_key=topography_key or os.getenv("OPENTOPOGRAPHY_API_KEY"),
    )

    if preset:
        config = apply_preset(config, preset)
        click.echo(f"[预设] 已应用: {preset}")

    if max_slope is not None:
        config.slope_max_degrees = max_slope
    if elevation_percentile is not None:
        config.elevation_percentile = elevation_percentile
    if expand_km is not None:
        config.expand_km = expand_km
    if output_dir is not None:
        config.output_dir = str(output_dir)
    if max_candidates is not None:
        config.max_candidates = max_candidates
    config.target_area_mu = target_area_mu

    issues = config.validate()
    if issues:
        for issue in issues:
            click.echo(click.style(f"[警告] {issue}", fg="yellow"))
        if any("must be" in i for i in issues):
            raise SystemExit(1)

    try:
        # Step 1: Geocode
        _print_header("Step 1/6: 地理编码")
        click.echo(f"  查询: {clean_location}")
        result = geocode_location(clean_location, amap_key=config.amap_key)
        # Try to fetch admin boundary
        result = enrich_with_boundary(result)
        bbox = result.bbox.expand_km(config.expand_km)
        click.echo(f"  解析: {result.display_name}")
        click.echo(f"  来源: {result.source}")
        if result.boundary is not None:
            click.echo(f"  行政区划边界: 已获取 (OSM {result.osm_type}/{result.osm_id})")
        click.echo(f"  搜索范围: [{bbox.west:.4f}, {bbox.south:.4f}] -> [{bbox.east:.4f}, {bbox.north:.4f}]")
        click.echo(f"  面积: ~{bbox.area_sqkm:.0f} km²")

        if bbox.area_sqkm > config.max_search_area_sqkm:
            click.echo(click.style(
                f"  [警告] 搜索区域过大 ({bbox.area_sqkm:.0f} km²)，建议缩小 --expand-km",
                fg="yellow"
            ))

        # Step 2: Fetch DEM
        _print_header("Step 2/6: 获取 DEM 数据")
        cache_dir = Path("data/dem_cache")
        dem_arr = ensure_dem(bbox, cache_dir, api_key=config.topography_api_key)
        dem_data = dem_arr.data
        click.echo(f"  DEM 尺寸: {dem_arr.width}×{dem_arr.height} 像素 (约 {dem_arr.pixel_size_m:.0f}m/像素)")
        click.echo(f"  高程范围: {np.nanmin(dem_data):.0f}m - {np.nanmax(dem_data):.0f}m")

        # Step 3: Terrain analysis
        _print_header("Step 3/6: 地形分析")
        click.echo("  计算坡度...")
        slope = compute_slope_degrees(dem_data, dem_arr.pixel_size_m)
        click.echo(f"  坡度范围: {np.nanmin(slope):.1f}° - {np.nanmax(slope):.1f}°")

        click.echo("  计算高程百分位掩码...")
        elev_mask = compute_elevation_percentile_mask(dem_data, config.elevation_percentile)
        elev_threshold = np.nanmin(dem_data[elev_mask]) if elev_mask.any() else 0
        click.echo(f"  高程阈值: ≥ {elev_threshold:.0f}m (前 {config.elevation_percentile*100:.0f}%)")

        click.echo(f"  计算局部起伏度 (r={config.openness_radius_m}m)...")
        local_relief = compute_local_relief(dem_data, dem_arr.pixel_size_m, config.openness_radius_m)
        openness_mask = compute_openness_mask(local_relief, config.openness_max_relief_m)

        # Step 4: Filter
        _print_header("Step 4/6: 筛选候选像素")
        candidate_mask = build_candidate_mask(
            dem_data, slope, openness_mask, elev_mask, config
        )
        summary = mask_summary(candidate_mask, dem_data, slope)
        click.echo(f"  有效像素: {summary['total_valid_pixels']:,}")
        click.echo(f"  候选像素: {summary['candidate_pixels']:,} ({summary['coverage_pct']:.1f}%)")

        if summary["candidate_pixels"] == 0:
            raise NoCandidatesError(
                "未找到符合条件的像素。请尝试：\n"
                f"  - 增大坡度限制 (当前: {config.slope_max_degrees}°)\n"
                f"  - 降低高程要求 (当前: 前 {config.elevation_percentile*100:.0f}%)\n"
                f"  - 扩大搜索范围 (当前: {config.expand_km}km)"
            )

        # Apply admin boundary mask if available
        if result.boundary is not None:
            boundary_mask = dem_arr.polygon_mask(result.boundary)
            before = int(candidate_mask.sum())
            candidate_mask = candidate_mask & boundary_mask
            after = int(candidate_mask.sum())
            click.echo(f"  行政边界裁剪: {before:,} → {after:,} 像素 (-{(before-after)/max(before,1)*100:.0f}%)")
            if after == 0:
                raise NoCandidatesError(
                    "行政边界裁剪后无候选像素。请尝试扩大搜索范围或确认地点边界正确。"
                )

        coords = extract_candidate_coords(candidate_mask)
        click.echo(f"  提取 {len(coords):,} 个候选像素坐标")

        # Step 5: Cluster
        _print_header("Step 5/6: 空间聚类")
        sites = cluster_candidates(
            coords, dem_arr.transform, dem_arr.pixel_size_m,
            dem_data, slope, local_relief, config,
        )
        click.echo(f"  找到 {len(sites)} 个候选地块")

        if not sites:
            raise NoCandidatesError(
                "聚类后未找到足够大的候选地块。请尝试：\n"
                f"  - 降低最小面积 (当前: {config.min_site_area_sqm:.0f}m² = {config.min_site_area_sqm/667:.1f}亩)\n"
                f"  - 放宽聚类参数"
            )

        # Step 6: Rank and output
        _print_header("Step 6/6: 评分与输出")
        sites = rank_sites(sites, target_area_mu=config.target_area_mu)

        click.echo()
        click.echo(f"  {'─' * 56}")
        click.echo(f"  排名结果 (目标面积: {config.target_area_mu:.0f}亩)")
        click.echo(f"  {'─' * 56}")
        for site in sites[:min(len(sites), config.max_candidates)]:
            _print_site(site)

        # Generate KML
        output_dir_path = Path(config.output_dir)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        slug = clean_location.replace("/", "_").replace(" ", "_")[:30]
        kml_path = output_dir_path / f"site_selection_{slug}_{timestamp}.kml"
        kml_path = write_kml(
            sites, clean_location, kml_path,
            max_candidates=config.max_candidates,
            boundary=result.boundary,
        )

        click.echo()
        click.echo(f"  {'─' * 56}")
        click.echo(click.style(f"  KML 文件已生成: {kml_path.absolute()}", fg="green", bold=True))
        click.echo(f"  共 {min(len(sites), config.max_candidates)} 个候选地块")
        click.echo()
        click.echo("  下一步：")
        click.echo("    1. 在 Google Earth 中打开 KML 文件")
        click.echo("    2. 切换到 3D 视图验证候选地块")
        click.echo("    3. 如无满意结果，调整参数重试")

    except GeocodeError as e:
        click.echo(click.style(f"\n错误: {e}", fg="red"))
        click.echo("建议：请使用更具体的地名，或尝试不同的表述方式。")
        raise SystemExit(1)

    except DemCoverageError as e:
        click.echo(click.style(f"\n错误: {e}", fg="red"))
        click.echo("建议：")
        click.echo("  1. 确认已设置 OPENTOPOGRAPHY_API_KEY")
        click.echo("  2. 免费注册: https://portal.opentopography.org/")
        raise SystemExit(1)

    except NoCandidatesError as e:
        click.echo(click.style(f"\n{e}", fg="yellow"))
        raise SystemExit(1)

    except OutdoorSiteSelectionError as e:
        click.echo(click.style(f"\n错误: {e}", fg="red"))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
