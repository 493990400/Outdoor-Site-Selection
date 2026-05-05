from __future__ import annotations

import math
import ssl
import time
from typing import Optional

import certifi
from geopy.geocoders import Nominatim

from .types import BoundingBox, GeocodeResult
from .exceptions import GeocodeError

# GCJ-02 to WGS-84 constants
_X_PI = math.pi * 3000.0 / 180.0
_A = 6378245.0
_EE = 0.006693421622965943


def _is_out_of_china(lat: float, lon: float) -> bool:
    return not (0.8293 < lon < 144.9586 and 0.8293 < lat < 55.8271)


def _gcj02_to_wgs84(lat: float, lon: float) -> tuple[float, float]:
    """Convert GCJ-02 (Amap) coordinates to WGS-84."""
    if _is_out_of_china(lat, lon):
        return lat, lon
    dlat = _transform_lat(lon - 105.0, lat - 35.0)
    dlon = _transform_lon(lon - 105.0, lat - 35.0)
    radlat = lat / 180.0 * math.pi
    magic = math.sin(radlat)
    magic = 1 - _EE * magic * magic
    sqrtmagic = math.sqrt(magic)
    dlat = (dlat * 180.0) / ((_A * (1 - _EE)) / (magic * sqrtmagic) * math.pi)
    dlon = (dlon * 180.0) / (_A / sqrtmagic * math.cos(radlat) * math.pi)
    return lat - dlat, lon - dlon


def _transform_lat(x: float, y: float) -> float:
    ret = -100.0 + 2.0 * x + 3.0 * y + 0.2 * y * y + 0.1 * x * y + 0.2 * math.sqrt(abs(x))
    ret += (20.0 * math.sin(6.0 * x * math.pi) + 20.0 * math.sin(2.0 * x * math.pi)) * 2.0 / 3.0
    ret += (20.0 * math.sin(y * math.pi) + 40.0 * math.sin(y / 3.0 * math.pi)) * 2.0 / 3.0
    ret += (160.0 * math.sin(y / 12.0 * math.pi) + 320.0 * math.sin(y * math.pi / 30.0)) * 2.0 / 3.0
    return ret


def _transform_lon(x: float, y: float) -> float:
    ret = 300.0 + x + 2.0 * y + 0.1 * x * x + 0.1 * x * y + 0.1 * math.sqrt(abs(x))
    ret += (20.0 * math.sin(6.0 * x * math.pi) + 20.0 * math.sin(2.0 * x * math.pi)) * 2.0 / 3.0
    ret += (20.0 * math.sin(x * math.pi) + 40.0 * math.sin(x / 3.0 * math.pi)) * 2.0 / 3.0
    ret += (150.0 * math.sin(x / 12.0 * math.pi) + 300.0 * math.sin(x / 30.0 * math.pi)) * 2.0 / 3.0
    return ret


def _geocode_nominatim(query: str, language: str = "zh") -> Optional[GeocodeResult]:
    """Geocode using Nominatim (OpenStreetMap)."""
    ssl_context = ssl.create_default_context(cafile=certifi.where())
    geolocator = Nominatim(
        user_agent="outdoor-site-selection/0.1",
        ssl_context=ssl_context,
    )
    try:
        location = geolocator.geocode(query, language=language, timeout=10)
        if location is None:
            return None
        raw_bbox = location.raw.get("boundingbox", [])
        if len(raw_bbox) == 4:
            south, north, west, east = map(float, raw_bbox)
        else:
            # Fallback to point bbox
            lat, lon = location.latitude, location.longitude
            d = 0.05
            south, north, west, east = lat - d, lat + d, lon - d, lon + d
        raw = location.raw
        osm_type = raw.get("osm_type")
        osm_id = int(raw["osm_id"]) if raw.get("osm_id") else None
        return GeocodeResult(
            display_name=location.address,
            bbox=BoundingBox(west=west, south=south, east=east, north=north),
            centroid=(location.longitude, location.latitude),
            source="nominatim",
            osm_type=osm_type,
            osm_id=osm_id,
        )
    except Exception:
        return None


def _geocode_amap(query: str, api_key: str) -> Optional[GeocodeResult]:
    """Geocode using Amap (高德地图) API."""
    import requests
    url = "https://restapi.amap.com/v3/geocode/geo"
    params = {
        "key": api_key,
        "address": query,
        "output": "JSON",
    }
    try:
        resp = requests.get(url, params=params, timeout=10)
        data = resp.json()
        if data.get("status") != "1" or not data.get("geocodes"):
            return None
        geo = data["geocodes"][0]
        lon_str, lat_str = geo["location"].split(",")
        lon, lat = float(lon_str), float(lat_str)
        # Convert GCJ-02 to WGS-84
        wgs_lat, wgs_lon = _gcj02_to_wgs84(lat, lon)
        d = 0.05
        return GeocodeResult(
            display_name=geo.get("formatted_address", query),
            bbox=BoundingBox(
                west=wgs_lon - d, south=wgs_lat - d,
                east=wgs_lon + d, north=wgs_lat + d,
            ),
            centroid=(wgs_lon, wgs_lat),
            source="amap",
        )
    except Exception:
        return None


def geocode_location(
    query: str,
    *,
    amap_key: str | None = None,
    language: str = "zh",
) -> GeocodeResult:
    """
    Geocode a location name to a WGS84 bounding box.

    Tries Amap first (if key provided), falls back to Nominatim.
    Strips trailing tokens on failure for broader search.
    """
    # Try Amap first for Chinese locations
    if amap_key:
        result = _geocode_amap(query, amap_key)
        if result is not None:
            return result

    # Try Nominatim
    result = _geocode_nominatim(query, language)
    if result is not None:
        return result

    # Retry with parent geography (strip last token)
    tokens = [t for t in query.replace(",", " ").replace("，", " ").split() if t]
    if len(tokens) > 1:
        for i in range(len(tokens) - 1, 0, -1):
            shorter = " ".join(tokens[:i])
            result = _geocode_nominatim(shorter, language)
            if result is not None:
                return result

    raise GeocodeError(f"Could not geocode location: {query}")


def _make_session():
    """Create a requests session with certifi SSL context."""
    import requests
    session = requests.Session()
    session.verify = certifi.where()
    session.headers["User-Agent"] = "outdoor-site-selection/0.1"
    return session


def fetch_admin_boundary(osm_type: str, osm_id: int) -> object | None:
    """
    Fetch the full administrative boundary polygon from OSM via Nominatim.

    Args:
        osm_type: OSM type ('relation' or 'way').
        osm_id: OSM ID.

    Returns:
        Shapely geometry (Polygon or MultiPolygon), or None if not found.
    """
    from shapely.geometry import shape as shapely_shape

    prefix = "R" if osm_type == "relation" else "W"
    url = "https://nominatim.openstreetmap.org/lookup"
    params = {
        "osm_ids": f"{prefix}{osm_id}",
        "format": "geojson",
        "polygon_geojson": 1,
        "accept-language": "zh",
    }

    try:
        session = _make_session()
        resp = session.get(url, params=params, timeout=30)
        data = resp.json()
        features = data.get("features", [])
        if not features:
            return None
        geom = features[0].get("geometry")
        if geom is None:
            return None
        return shapely_shape(geom)
    except Exception:
        return None


def enrich_with_boundary(result: GeocodeResult) -> GeocodeResult:
    """
    Try to fetch the admin boundary for a geocode result.
    Returns a new GeocodeResult with the boundary field populated.
    """
    if result.osm_type and result.osm_id:
        boundary = fetch_admin_boundary(result.osm_type, result.osm_id)
        if boundary is not None:
            result.boundary = boundary
    return result
