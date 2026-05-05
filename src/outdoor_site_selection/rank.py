from __future__ import annotations

import math

from .types import CandidateSite


def _min_max_normalize(values: list[float]) -> list[float]:
    """Normalize a list of values to [0, 1] range. Returns all 0.5 if all equal."""
    vmin, vmax = min(values), max(values)
    if vmax == vmin:
        return [0.5] * len(values)
    return [(v - vmin) / (vmax - vmin) for v in values]


def _inverted_normalize(values: list[float]) -> list[float]:
    """Normalize such that SMALLER values get HIGHER scores."""
    norm = _min_max_normalize(values)
    return [1.0 - v for v in norm]


def _area_score(area_sqm: float, target_mu: float) -> float:
    """
    Score area: peaks at target, penalizes too-small and too-large.
    Uses a Gaussian-like curve centered on target.
    """
    area_mu = area_sqm / 667.0
    if area_mu <= 0:
        return 0.0
    # Sigma: allow factor of 2 in either direction
    sigma = max(target_mu * 0.5, 1.0)
    ratio = area_mu / max(target_mu, 0.1)
    # Score drops off as we deviate from 1.0 ratio
    if ratio <= 1.0:
        return ratio ** 0.5  # Penalize too small less harshly
    else:
        # Penalize too large
        return max(0.0, 2.0 - ratio) if ratio <= 2.0 else 0.0


def rank_sites(
    sites: list[CandidateSite],
    target_area_mu: float = 10.0,
) -> list[CandidateSite]:
    """
    Compute composite scores and rank candidates.

    Weights:
    - 40% elevation (higher = better)
    - 25% area (closer to target = better)
    - 20% openness (lower local relief = higher openness = better)
    - 15% slope (lower = better)
    """
    if not sites:
        return sites

    n = len(sites)

    # Collect metrics
    elevations = [s.elevation_mean_m for s in sites]
    slopes = [s.slope_mean_deg for s in sites]
    openness = [s.openness_mean for s in sites]
    areas = [s.area_sqm for s in sites]

    # Normalize each metric
    elev_norm = _min_max_normalize(elevations)          # Higher = better
    area_norm = [_area_score(a, target_area_mu) for a in areas]  # Closer to target = better
    open_norm = _inverted_normalize(openness)            # Lower relief = better
    slope_norm = _inverted_normalize(slopes)             # Lower slope = better

    # Composite score
    for i, site in enumerate(sites):
        score = (
            elev_norm[i] * 0.40
            + area_norm[i] * 0.25
            + open_norm[i] * 0.20
            + slope_norm[i] * 0.15
        ) * 100.0
        site.composite_score = round(score, 1)

    # Sort by score descending
    sites.sort(key=lambda s: s.composite_score, reverse=True)

    # Assign ranks
    for rank, site in enumerate(sites, 1):
        site.rank = rank
        site.id = rank  # Re-id by rank for cleaner output

    return sites
