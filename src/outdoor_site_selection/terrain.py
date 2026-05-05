"""Terrain analysis: slope, elevation percentile, local relief (openness proxy)."""

from __future__ import annotations

import numpy as np
from scipy import ndimage


def compute_slope_degrees(
    dem: np.ndarray,
    pixel_size_m: float,
    z_factor: float = 1.0,
) -> np.ndarray:
    """
    Compute slope in degrees using numpy gradient.

    Args:
        dem: 2D elevation array in meters (NaN = nodata).
        pixel_size_m: pixel size in meters.
        z_factor: vertical exaggeration (default 1.0).

    Returns:
        2D array of slope in degrees.
    """
    dz_dy, dz_dx = np.gradient(dem)
    dz_dx = dz_dx / pixel_size_m
    dz_dy = dz_dy / pixel_size_m

    slope_rad = np.arctan(np.sqrt(dz_dx ** 2 + dz_dy ** 2) * z_factor)
    return np.degrees(slope_rad)


def compute_elevation_percentile_mask(
    dem: np.ndarray,
    percentile: float,
) -> np.ndarray:
    """
    Boolean mask for pixels in the top `percentile` of elevation.

    Args:
        dem: 2D elevation array.
        percentile: fraction of highest pixels (e.g., 0.30 = top 30%).

    Returns:
        Boolean mask.
    """
    if percentile >= 1.0:
        return np.ones_like(dem, dtype=bool)
    if percentile <= 0.0:
        return np.zeros_like(dem, dtype=bool)

    threshold = np.nanpercentile(dem, (1.0 - percentile) * 100)
    return dem >= threshold


def _make_circular_footprint(radius_px: int) -> np.ndarray:
    """Create a circular boolean footprint."""
    y, x = np.ogrid[-radius_px:radius_px + 1, -radius_px:radius_px + 1]
    return x ** 2 + y ** 2 <= radius_px ** 2


def compute_local_relief(
    dem: np.ndarray,
    pixel_size_m: float,
    radius_m: float,
) -> np.ndarray:
    """
    Compute local relief (max - min) in a circular window.

    Low relief = flat and open terrain.
    High relief = rough/steep terrain.

    Args:
        dem: 2D elevation array.
        pixel_size_m: pixel size in meters.
        radius_m: analysis window radius in meters.

    Returns:
        2D array of local relief in meters.
    """
    radius_px = max(1, int(radius_m / pixel_size_m))
    footprint = _make_circular_footprint(radius_px)

    max_elev = ndimage.maximum_filter(dem, footprint=footprint)
    min_elev = ndimage.minimum_filter(dem, footprint=footprint)

    return max_elev - min_elev


def compute_openness_mask(
    local_relief: np.ndarray,
    max_relief_m: float,
) -> np.ndarray:
    """
    Convert local relief to a boolean openness mask.

    Args:
        local_relief: local relief array in meters.
        max_relief_m: maximum relief to consider "open".

    Returns:
        Boolean mask where True = open area.
    """
    mask = local_relief <= max_relief_m
    mask = mask & ~np.isnan(local_relief)
    return mask
