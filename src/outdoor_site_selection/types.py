from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass
class BoundingBox:
    """WGS84 bounding box."""
    west: float
    south: float
    east: float
    north: float

    @property
    def center_lat(self) -> float:
        return (self.north + self.south) / 2

    @property
    def center_lon(self) -> float:
        return (self.west + self.east) / 2

    @property
    def width_km(self) -> float:
        return (self.east - self.west) * 111.32 * abs(math.cos(math.radians(self.center_lat)))

    @property
    def height_km(self) -> float:
        return (self.north - self.south) * 111.32

    @property
    def area_sqkm(self) -> float:
        return self.width_km * self.height_km

    def expand_km(self, km: float) -> "BoundingBox":
        lat_delta = km / 111.32
        lon_delta = km / (111.32 * abs(math.cos(math.radians(self.center_lat))))
        return BoundingBox(
            west=self.west - lon_delta,
            south=self.south - lat_delta,
            east=self.east + lon_delta,
            north=self.north + lat_delta,
        )


@dataclass
class GeocodeResult:
    display_name: str
    bbox: BoundingBox
    centroid: tuple[float, float]  # (lon, lat)
    source: str  # "nominatim" | "amap"
    boundary: object | None = None  # shapely Polygon/geometry (WGS84), or None
    osm_id: int | None = None
    osm_type: str | None = None


@dataclass
class CandidateSite:
    id: int
    geometry: object  # shapely Polygon
    area_sqm: float
    area_mu: float
    elevation_mean_m: float
    elevation_std_m: float
    slope_mean_deg: float
    openness_mean: float
    composite_score: float
    rank: int
    centroid: tuple[float, float]  # (lon, lat)
