from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class PipelineConfig:
    """User-overridable parameters for the full pipeline."""

    # Terrain filters
    elevation_percentile: float = 0.30   # Top 30% by elevation
    slope_max_degrees: float = 10.0      # Max slope in degrees
    openness_radius_m: float = 100.0     # Radius for local relief calculation
    openness_max_relief_m: float = 25.0  # Max local relief to consider "open"

    # Clustering
    cluster_eps_m: float = 50.0          # DBSCAN epsilon (must be > pixel spacing)
    cluster_min_samples: int = 8         # Minimum cluster size in pixels

    # Area filters
    min_site_area_sqm: float = 667.0     # Minimum 1 亩
    target_area_mu: float = 10.0         # Target parcel size

    # Search
    expand_km: float = 5.0               # Expand search bbox by N km
    max_search_area_sqkm: float = 2000.0 # Cap search area

    # Output
    output_dir: str = "./output"
    max_candidates: int = 10

    # Sources
    amap_key: str | None = None
    topography_api_key: str | None = None

    def validate(self) -> list[str]:
        """Validate config and return list of warnings/errors."""
        issues = []
        if self.elevation_percentile <= 0 or self.elevation_percentile > 1:
            issues.append("elevation_percentile must be in (0, 1]")
        if self.slope_max_degrees <= 0 or self.slope_max_degrees > 45:
            issues.append("slope_max_degrees should be in (0, 45]")
        if self.openness_radius_m <= 0:
            issues.append("openness_radius_m must be positive")
        if self.cluster_eps_m <= 0:
            issues.append("cluster_eps_m must be positive")
        if self.cluster_min_samples < 3:
            issues.append("cluster_min_samples must be >= 3")
        if self.min_site_area_sqm <= 0:
            issues.append("min_site_area_sqm must be positive")
        if self.expand_km <= 0:
            issues.append("expand_km must be positive")
        return issues


# Presets for common use cases
PRESETS = {
    "camping": {
        "elevation_percentile": 0.30,
        "slope_max_degrees": 5.0,
        "min_site_area_sqm": 667.0,
        "openness_max_relief_m": 25.0,
    },
    "building": {
        "elevation_percentile": 0.20,
        "slope_max_degrees": 3.0,
        "min_site_area_sqm": 333.0,
        "openness_max_relief_m": 15.0,
    },
    "farming": {
        "elevation_percentile": 0.40,
        "slope_max_degrees": 10.0,
        "min_site_area_sqm": 3335.0,
        "openness_max_relief_m": 25.0,
    },
    "viewpoint": {
        "elevation_percentile": 0.10,
        "slope_max_degrees": 8.0,
        "min_site_area_sqm": 133.0,
        "openness_max_relief_m": 20.0,
    },
}


def apply_preset(config: PipelineConfig, preset_name: str) -> PipelineConfig:
    """Apply a named preset to the config, returning a new config."""
    preset = PRESETS.get(preset_name)
    if preset is None:
        return config
    updates = {k: v for k, v in preset.items() if hasattr(config, k)}
    return PipelineConfig(**{**config.__dict__, **updates})
