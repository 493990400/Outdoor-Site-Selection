"""Spatial clustering of candidate pixels into candidate sites."""

from __future__ import annotations

import warnings

import numpy as np
from sklearn.cluster import DBSCAN
from shapely.geometry import Polygon, Point
from shapely.ops import unary_union

from .types import CandidateSite
from .config import PipelineConfig

_M_PER_DEG = 111320.0


def _pixel_coords_to_meters(
    coords: np.ndarray,
    transform: tuple,
) -> np.ndarray:
    """
    Convert (row, col) pixel coordinates to (x, y) in local meters.

    Args:
        coords: (N, 2) array of (row, col).
        transform: (a, b, c, d, e, f) affine transform.

    Returns:
        (N, 2) array of (x, y) in meters.
    """
    a, b, c, d, e, f = transform
    pixel_width_deg = abs(a)
    pixel_height_deg = abs(e)

    # Convert to approximate meters
    # Row: col * a + row * b + c → x
    # col * d + row * e + f → y
    top_left_x = c
    top_left_y = f

    x = top_left_x + coords[:, 1] * pixel_width_deg * _M_PER_DEG
    y = top_left_y - coords[:, 0] * pixel_height_deg * _M_PER_DEG

    return np.column_stack([x, y])


def _meters_to_wgs84(
    x: float,
    y: float,
    transform: tuple,
) -> tuple[float, float]:
    """Convert local meter coordinates back to WGS84 (lon, lat)."""
    a, b, c, d, e, f = transform
    pixel_width_deg = abs(a)
    pixel_height_deg = abs(e)

    top_left_x = c
    top_left_y = f

    col = (x - top_left_x) / (pixel_width_deg * _M_PER_DEG)
    row = (top_left_y - y) / (pixel_height_deg * _M_PER_DEG)

    lon = a * col + b * row + c
    lat = d * col + e * row + f
    return lon, lat


def _build_cluster_polygon(
    xy_points: np.ndarray,
    grid_spacing_m: float,
) -> Polygon | None:
    """Build a polygon from clustered points using buffer + convex hull."""
    if len(xy_points) < 3:
        return None

    try:
        buffered = unary_union([
            Point(p).buffer(grid_spacing_m * 0.8) for p in xy_points
        ])
        hull = buffered.convex_hull
        if hull.is_empty or hull.area <= 0:
            return None
        # Smooth: buffer out then in
        smoothed = hull.buffer(grid_spacing_m * 0.5).buffer(-grid_spacing_m * 0.3)
        if smoothed.is_empty or smoothed.area <= 0:
            return hull
        return smoothed
    except Exception:
        return None


def _polygon_to_wgs84(polygon: Polygon, transform: tuple) -> Polygon:
    """Convert a polygon from local meter coords to WGS84."""
    wgs_coords = []
    for px, py in polygon.exterior.coords:
        lon, lat = _meters_to_wgs84(px, py, transform)
        wgs_coords.append((lon, lat))
    return Polygon(wgs_coords)


def cluster_candidates(
    coords: np.ndarray,
    transform: tuple,
    pixel_size_m: float,
    dem: np.ndarray,
    slope: np.ndarray,
    local_relief: np.ndarray,
    config: PipelineConfig,
) -> list[CandidateSite]:
    """
    Cluster candidate pixels into candidate sites.

    Args:
        coords: (N, 2) array of (row, col) pixel coordinates.
        transform: (a, b, c, d, e, f) affine transform.
        pixel_size_m: approximate pixel size in meters.
        dem: elevation array.
        slope: slope array in degrees.
        local_relief: local relief array.
        config: pipeline configuration.

    Returns:
        List of CandidateSite objects.
    """
    if len(coords) < config.cluster_min_samples:
        return []

    xy = _pixel_coords_to_meters(coords, transform)

    # Ensure eps > pixel spacing (1.5x covers diagonal neighbors)
    eps = max(config.cluster_eps_m, pixel_size_m * 1.5)

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        clustering = DBSCAN(
            eps=eps,
            min_samples=config.cluster_min_samples,
            metric="euclidean",
        ).fit(xy)

    labels = clustering.labels_
    sites = []
    unique_labels = set(labels) - {-1}

    for label in unique_labels:
        cluster_mask = labels == label
        cluster_xy = xy[cluster_mask]
        cluster_pixel_coords = coords[cluster_mask]

        if len(cluster_xy) < 3:
            continue

        polygon = _build_cluster_polygon(cluster_xy, pixel_size_m)
        if polygon is None:
            continue

        wgs_polygon = _polygon_to_wgs84(polygon, transform)

        area_sqm = polygon.area
        area_mu = area_sqm / 667.0

        if area_sqm < config.min_site_area_sqm:
            continue

        # Extract stats
        rows = cluster_pixel_coords[:, 0]
        cols = cluster_pixel_coords[:, 1]
        c_dem = dem[rows, cols]
        c_slope = slope[rows, cols]
        c_relief = local_relief[rows, cols]

        valid = ~np.isnan(c_dem) & ~np.isnan(c_slope) & ~np.isnan(c_relief)
        if not valid.any():
            continue

        sites.append(CandidateSite(
            id=0,  # Will be reassigned by rank
            geometry=wgs_polygon,
            area_sqm=round(area_sqm, 1),
            area_mu=round(area_mu, 2),
            elevation_mean_m=round(float(np.nanmean(c_dem[valid])), 1),
            elevation_std_m=round(float(np.nanstd(c_dem[valid])), 1),
            slope_mean_deg=round(float(np.nanmean(c_slope[valid])), 2),
            openness_mean=round(float(np.nanmean(c_relief[valid])), 2),
            composite_score=0.0,
            rank=0,
            centroid=_meters_to_wgs84(
                float(cluster_xy[:, 0].mean()),
                float(cluster_xy[:, 1].mean()),
                transform,
            ),
        ))

    sites.sort(key=lambda s: s.area_sqm, reverse=True)
    return sites
