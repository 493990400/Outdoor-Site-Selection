"""DEM data acquisition and loading.

Uses OpenTopography API with Arc ASCII Grid format to avoid GDAL/rasterio dependency.
Caches downloaded tiles locally for re-use.
"""

from __future__ import annotations

import hashlib
import time
from pathlib import Path

import numpy as np

from .types import BoundingBox
from .exceptions import DemCoverageError

_OT_BASE = "https://portal.opentopography.org/API/globaldem"

# Approximate meters per degree at the equator
_M_PER_DEG = 111320.0


class DemArray:
    """Holds a DEM array with georeferencing metadata."""

    def __init__(
        self,
        data: np.ndarray,
        transform: tuple[float, float, float, float, float, float],
        crs: str = "EPSG:4326",
        nodata: float = -9999.0,
    ):
        """
        Args:
            data: 2D elevation array (rows, cols) in meters.
            transform: GDAL-style affine transform (a, b, c, d, e, f):
                a = pixel_width (degrees)
                b = row rotation (usually 0)
                c = west (top-left x / lon)
                d = col rotation (usually 0)
                e = -pixel_height (usually negative for north-up)
                f = north (top-left y / lat)
            crs: coordinate reference system string.
            nodata: no-data value.
        """
        self.data = data
        self.transform = transform
        self.crs = crs
        self.nodata = nodata

    @property
    def height(self) -> int:
        return self.data.shape[0]

    @property
    def width(self) -> int:
        return self.data.shape[1]

    @property
    def pixel_width(self) -> float:
        """Pixel width in degrees."""
        return self.transform[0]

    @property
    def pixel_height(self) -> float:
        """Pixel height in degrees (usually negative)."""
        return self.transform[4]

    @property
    def pixel_size_m(self) -> float:
        """Approximate pixel size in meters."""
        return abs(self.pixel_width) * _M_PER_DEG

    @property
    def west(self) -> float:
        return self.transform[2]

    @property
    def north(self) -> float:
        return self.transform[5]

    @property
    def east(self) -> float:
        return self.west + self.width * self.pixel_width

    @property
    def south(self) -> float:
        return self.north + self.height * self.pixel_height

    def pixel_to_wgs84(self, row: int, col: int) -> tuple[float, float]:
        """Convert pixel (row, col) to WGS84 (lon, lat)."""
        a, b, c, d, e, f = self.transform
        lon = a * col + b * row + c
        lat = d * col + e * row + f
        return lon, lat

    def wgs84_to_pixel(self, lon: float, lat: float) -> tuple[int, int]:
        """Convert WGS84 (lon, lat) to approximate pixel (row, col)."""
        a, b, c, d, e, f = self.transform
        det = a * e - b * d
        col = int((e * (lon - c) - b * (lat - f)) / det)
        row = int((a * (lat - f) - d * (lon - c)) / det)
        return row, col

    def polygon_mask(self, polygon) -> np.ndarray:
        """
        Create a boolean mask for pixels whose center falls inside the polygon.

        Args:
            polygon: shapely Polygon or MultiPolygon in WGS84.

        Returns:
            Boolean 2D array, True for pixels inside the polygon.
        """
        from shapely.geometry import Point, Polygon, MultiPolygon
        import numpy as np

        mask = np.zeros((self.height, self.width), dtype=bool)

        if polygon.is_empty:
            return mask

        # Get polygon bounds in WGS84
        min_lon, min_lat, max_lon, max_lat = polygon.bounds

        # Convert to pixel range
        r_min, c_min = self.wgs84_to_pixel(min_lon, max_lat)  # NW corner
        r_max, c_max = self.wgs84_to_pixel(max_lon, min_lat)  # SE corner

        # Clamp to valid range
        r_min = max(0, r_min)
        c_min = max(0, c_min)
        r_max = min(self.height, r_max + 1)
        c_max = min(self.width, c_max + 1)

        # Check each pixel in the bounding box
        for row in range(r_min, r_max):
            for col in range(c_min, c_max):
                lon, lat = self.pixel_to_wgs84(row, col)
                if polygon.contains(Point(lon, lat)):
                    mask[row, col] = True

        return mask


def _parse_arc_ascii(content: str) -> DemArray:
    """Parse Arc ASCII Grid format into a DemArray.

    Format specification:
    ncols <int>
    nrows <int>
    xllcorner <float>
    yllcorner <float>
    cellsize <float>
    [NODATA_value <float>]
    <space-separated elevation values, row-major>
    """
    lines = content.strip().splitlines()
    header = {}
    data_start = 0

    for i, line in enumerate(lines):
        line = line.strip().lower()
        if line.startswith("ncols"):
            header["ncols"] = int(line.split()[-1])
        elif line.startswith("nrows"):
            header["nrows"] = int(line.split()[-1])
        elif line.startswith("xllcorner"):
            header["xllcorner"] = float(line.split()[-1])
        elif line.startswith("yllcorner"):
            header["yllcorner"] = float(line.split()[-1])
        elif line.startswith("cellsize"):
            header["cellsize"] = float(line.split()[-1])
        elif line.startswith("nodata"):
            header["nodata_value"] = float(line.split()[-1])
        else:
            data_start = i
            break

    cellsize = header.get("cellsize", 0.00027777777777778)
    ncols = header["ncols"]
    nrows = header["nrows"]
    nodata = header.get("nodata_value", -9999.0)

    # Parse elevation values
    values = []
    for line in lines[data_start:]:
        for token in line.strip().split():
            values.append(float(token))

    data = np.array(values, dtype=np.float32).reshape(nrows, ncols)
    data = np.where(data == nodata, np.nan, data)

    # Build GDAL-style affine transform
    # a=pixel_width, b=0, c=xllcorner, d=0, e=-cellsize, f=yllcorner+cellsize*(nrows)
    top = header["yllcorner"] + cellsize * nrows
    transform = (cellsize, 0.0, header["xllcorner"], 0.0, -cellsize, top)

    return DemArray(data=data, transform=transform, nodata=np.nan)


def _download_ascii(bbox: BoundingBox, api_key: str) -> str:
    """Download DEM as Arc ASCII Grid from OpenTopography."""
    import requests

    params = {
        "demtype": "SRTMGL1",
        "west": bbox.west,
        "south": bbox.south,
        "east": bbox.east,
        "north": bbox.north,
        "outputFormat": "AAIGrid",
        "API_Key": api_key,
    }

    for attempt in range(3):
        try:
            resp = requests.get(_OT_BASE, params=params, timeout=120)
            if resp.status_code == 200:
                text = resp.text
                # Check it looks like an ASCII grid
                if text.strip().lower().startswith("ncols"):
                    return text
                else:
                    raise DemCoverageError(
                        f"OpenTopography returned unexpected data: {text[:200]}"
                    )
            elif resp.status_code == 429:
                time.sleep(2 ** attempt)
            else:
                raise DemCoverageError(
                    f"OpenTopography HTTP {resp.status_code}: {resp.text[:300]}"
                )
        except requests.RequestException as e:
            if attempt == 2:
                raise DemCoverageError(f"Download failed after 3 attempts: {e}")
            time.sleep(2 ** attempt)

    raise DemCoverageError("Download failed after 3 retries")


def _bbox_cache_key(bbox: BoundingBox) -> str:
    """Generate a cache filename from a bounding box."""
    raw = f"{bbox.west:.4f}_{bbox.south:.4f}_{bbox.east:.4f}_{bbox.north:.4f}"
    return hashlib.md5(raw.encode()).hexdigest() + ".asc"


def ensure_dem(
    bbox: BoundingBox,
    cache_dir: Path,
    *,
    api_key: str | None = None,
) -> DemArray:
    """
    Ensure DEM data covers the bounding box.
    Downloads from OpenTopography if not cached, loads from cache otherwise.

    Returns a DemArray object with elevation data and georeferencing.
    """
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_key = _bbox_cache_key(bbox)
    cache_path = cache_dir / cache_key

    if not cache_path.exists():
        if api_key is None:
            raise DemCoverageError(
                "No cached DEM data and no OpenTopography API key.\n"
                "  - Register for free: https://portal.opentopography.org/\n"
                "  - Set OPENTOPOGRAPHY_API_KEY in .env or pass --topography-key"
            )
        ascii_content = _download_ascii(bbox, api_key)
        cache_path.write_text(ascii_content, encoding="utf-8")

    content = cache_path.read_text(encoding="utf-8")
    return _parse_arc_ascii(content)
