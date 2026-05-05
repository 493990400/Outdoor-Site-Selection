from __future__ import annotations

import numpy as np

from .config import PipelineConfig


def build_candidate_mask(
    dem: np.ndarray,
    slope: np.ndarray,
    openness_mask: np.ndarray,
    elevation_percentile_mask: np.ndarray,
    config: PipelineConfig,
) -> np.ndarray:
    """
    Build a boolean mask of pixels that satisfy ALL criteria:
    - High elevation (top percentile)
    - Low slope
    - Open (low local relief)
    - Not nodata

    Returns boolean array where True = candidate pixel.
    """
    # All three criteria must be met
    mask = elevation_percentile_mask & (slope <= config.slope_max_degrees) & openness_mask

    # Ensure nodata areas are excluded
    mask = mask & ~np.isnan(dem)
    mask = mask & ~np.isnan(slope)

    return mask


def extract_candidate_coords(
    mask: np.ndarray,
) -> np.ndarray:
    """
    Extract (row, col) pixel coordinates of all True entries in the mask.

    Returns (N, 2) int array of (row, col) coordinates.
    """
    rows, cols = np.where(mask)
    return np.column_stack([rows, cols])


def mask_summary(mask: np.ndarray, dem: np.ndarray, slope: np.ndarray) -> dict:
    """Return summary statistics for the candidate mask."""
    total_pixels = int((~np.isnan(dem)).sum())
    candidate_pixels = int(mask.sum())
    coverage = candidate_pixels / total_pixels * 100 if total_pixels > 0 else 0

    return {
        "total_valid_pixels": total_pixels,
        "candidate_pixels": candidate_pixels,
        "coverage_pct": round(coverage, 2),
        "mean_elevation_candidates": float(dem[mask].mean()) if candidate_pixels > 0 else 0,
        "mean_slope_candidates": float(slope[mask].mean()) if candidate_pixels > 0 else 0,
    }
