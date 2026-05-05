"""KML generation for candidate sites and search area."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from .types import CandidateSite


def _format_area_mu(area_mu: float) -> str:
    if area_mu >= 15:
        return f"{area_mu:.1f}亩"
    return f"{area_mu:.2f}亩"


def _site_description(site: CandidateSite) -> str:
    return f"""<![CDATA[
    <div style="font-family: sans-serif; padding: 8px;">
      <h3 style="margin: 0 0 8px 0;">#{site.rank} - {_format_area_mu(site.area_mu)} - 评分 {site.composite_score:.0f}</h3>
      <table style="border-collapse: collapse; width: 100%;">
        <tr><td style="padding: 4px 8px; color: #666;">面积</td><td style="padding: 4px 8px;"><b>{site.area_mu:.2f} 亩</b> ({site.area_sqm:.0f} m²)</td></tr>
        <tr><td style="padding: 4px 8px; color: #666;">平均高程</td><td style="padding: 4px 8px;"><b>{site.elevation_mean_m:.1f} m</b></td></tr>
        <tr><td style="padding: 4px 8px; color: #666;">高程标准差</td><td style="padding: 4px 8px;">{site.elevation_std_m:.1f} m</td></tr>
        <tr><td style="padding: 4px 8px; color: #666;">平均坡度</td><td style="padding: 4px 8px;"><b>{site.slope_mean_deg:.2f}°</b></td></tr>
        <tr><td style="padding: 4px 8px; color: #666;">局部起伏度</td><td style="padding: 4px 8px;">{site.openness_mean:.1f} m</td></tr>
        <tr><td style="padding: 4px 8px; color: #666;">评分</td><td style="padding: 4px 8px;"><b>{site.composite_score:.0f}/100</b></td></tr>
        <tr><td style="padding: 4px 8px; color: #666;">中心坐标</td><td style="padding: 4px 8px;">{site.centroid[0]:.5f}, {site.centroid[1]:.5f}</td></tr>
      </table>
    </div>
    ]]>"""


def _polygon_to_kml_coords(polygon) -> str:
    """Convert a shapely Polygon to KML coordinate string (lon,lat,0)."""
    coords = []
    for lon, lat in polygon.exterior.coords:
        coords.append(f"{lon},{lat},0")
    return "\n              ".join(coords)


def _boundary_to_kml_coords(boundary) -> str:
    """Convert a shapely boundary (Polygon or MultiPolygon) to KML coordinates."""
    from shapely.geometry import Polygon, MultiPolygon

    if boundary.geom_type == "Polygon":
        return _polygon_to_kml_coords(boundary)
    elif boundary.geom_type == "MultiPolygon":
        # Use the largest polygon
        largest = max(boundary.geoms, key=lambda g: g.area)
        return _polygon_to_kml_coords(largest)
    return ""


def _line_color_for_rank(rank: int, total: int) -> str:
    """Gradient color from green (best) to red (worst)."""
    ratio = (rank - 1) / max(total - 1, 1) if total > 1 else 0
    # Green (00ff00) → Yellow (ffff00) → Red (ff0000)
    if ratio <= 0.5:
        # Green to Yellow
        g = 255
        r = int(255 * (ratio * 2))
        b = 0
    else:
        # Yellow to Red
        r = 255
        g = int(255 * (1 - (ratio - 0.5) * 2))
        b = 0
    # KML color format: aabbggrr
    return f"ff{b:02x}{g:02x}{r:02x}"


def write_kml(
    sites: list[CandidateSite],
    location_name: str,
    output_path: Path,
    *,
    max_candidates: int = 10,
    boundary=None,  # shapely geometry for admin boundary
) -> Path:
    """
    Generate a KML file with candidate sites and optional admin boundary.
    Sites are displayed as outline-only polygons with color gradient.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)

    top_sites = sites[:max_candidates]
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")

    lines = []

    # XML header
    lines.extend([
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<kml xmlns="http://www.opengis.net/kml/2.2">',
        '  <Document>',
        f'    <name>选址结果: {location_name}</name>',
        f'    <description>生成时间: {timestamp} | 共 {len(sites)} 个候选地块，显示前 {len(top_sites)} 个</description>',
    ])

    # Admin boundary style
    lines.append('''    <Style id="adminBoundary">
      <LineStyle>
        <color>ff4488ff</color>
        <width>3</width>
      </LineStyle>
      <PolyStyle>
        <fill>0</fill>
      </PolyStyle>
    </Style>''')

    # Candidate site styles (one per rank for color gradient)
    total = len(top_sites)
    for site in top_sites:
        color = _line_color_for_rank(site.rank, total)
        lines.append(f'''    <Style id="siteStyle{site.rank}">
      <LineStyle>
        <color>{color}</color>
        <width>2.5</width>
      </LineStyle>
      <PolyStyle>
        <fill>0</fill>
      </PolyStyle>
      <BalloonStyle>
        <text>$[description]</text>
      </BalloonStyle>
    </Style>''')

    # Admin boundary (if available)
    if boundary is not None:
        coords_str = _boundary_to_kml_coords(boundary)
        if coords_str:
            lines.append('''    <Placemark>
      <name>搜索区域: {0}</name>
      <description>OSM 行政区划边界</description>
      <styleUrl>#adminBoundary</styleUrl>
      <Polygon>
        <extrude>0</extrude>
        <altitudeMode>clampToGround</altitudeMode>
        <outerBoundaryIs>
          <LinearRing>
            <coordinates>
              {1}
            </coordinates>
          </LinearRing>
        </outerBoundaryIs>
      </Polygon>
    </Placemark>'''.format(location_name, coords_str))

    # Candidate sites
    lines.append('    <Folder>')
    lines.append(f'      <name>候选地块 ({len(top_sites)})</name>')

    for site in top_sites:
        geom = site.geometry
        if geom.geom_type == "MultiPolygon":
            geom = max(geom.geoms, key=lambda g: g.area)

        coords_str = _polygon_to_kml_coords(geom)

        lines.append(f'''      <Placemark>
        <name>#{site.rank} - {_format_area_mu(site.area_mu)} - 评分{site.composite_score:.0f}</name>
        <description>{_site_description(site)}</description>
        <styleUrl>#siteStyle{site.rank}</styleUrl>
        <ExtendedData>
          <Data name="rank"><value>{site.rank}</value></Data>
          <Data name="area_sqm"><value>{site.area_sqm}</value></Data>
          <Data name="area_mu"><value>{site.area_mu}</value></Data>
          <Data name="elevation_mean_m"><value>{site.elevation_mean_m}</value></Data>
          <Data name="elevation_std_m"><value>{site.elevation_std_m}</value></Data>
          <Data name="slope_mean_deg"><value>{site.slope_mean_deg}</value></Data>
          <Data name="openness_mean_m"><value>{site.openness_mean}</value></Data>
          <Data name="composite_score"><value>{site.composite_score}</value></Data>
          <Data name="centroid"><value>{site.centroid[0]},{site.centroid[1]}</value></Data>
        </ExtendedData>
        <Polygon>
          <extrude>0</extrude>
          <altitudeMode>clampToGround</altitudeMode>
          <outerBoundaryIs>
            <LinearRing>
              <coordinates>
              {coords_str}
              </coordinates>
            </LinearRing>
          </outerBoundaryIs>
        </Polygon>
      </Placemark>''')

    lines.append('    </Folder>')
    lines.append('  </Document>')
    lines.append('</kml>')

    output_path.write_text("\n".join(lines), encoding="utf-8")
    return output_path
