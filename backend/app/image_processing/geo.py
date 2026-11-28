"""Geospatial helpers: pixel area from CRS/transform, only when the metadata supports it."""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class GeoInfo:
    crs: str
    epsg: int | None
    is_projected: bool
    bounds: dict[str, float]           # in the dataset CRS
    bounds_wgs84: dict[str, float] | None
    width: int
    height: int
    count: int
    dtype: str
    resolution: tuple[float, float]    # CRS units per pixel (x, y)
    transform: tuple[float, float, float, float, float, float]
    working_transform: tuple[float, float, float, float, float, float]
    working_width: int
    working_height: int
    pixel_size_m: tuple[float, float] | None
    pixel_area_m2: float | None        # native-resolution pixel area, None when not derivable
    band_descriptions: list[str | None] = field(default_factory=list)
    color_interpretation: list[str] = field(default_factory=list)
    area_note: str = ""

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["resolution"] = list(self.resolution)
        d["transform"] = list(self.transform)
        d["working_transform"] = list(self.working_transform)
        d["pixel_size_m"] = list(self.pixel_size_m) if self.pixel_size_m else None
        return d


def geographic_pixel_size_m(res_x_deg: float, res_y_deg: float, lat_deg: float) -> tuple[float, float]:
    """Approximate metres per pixel for a lon/lat grid at a given latitude (WGS84 series)."""
    phi = math.radians(lat_deg)
    m_per_deg_lat = 111132.92 - 559.82 * math.cos(2 * phi) + 1.175 * math.cos(4 * phi)
    m_per_deg_lon = 111412.84 * math.cos(phi) - 93.5 * math.cos(3 * phi)
    return abs(res_x_deg) * m_per_deg_lon, abs(res_y_deg) * m_per_deg_lat


def pixel_size_from_crs(crs, res: tuple[float, float], bounds_wgs84: dict[str, float] | None):
    """Return (pixel_size_m, pixel_area_m2, note). Values are None when not derivable."""
    if crs is None:
        return None, None, "No coordinate reference system: real-world area cannot be computed."
    try:
        if crs.is_projected:
            factor = crs.linear_units_factor[1] if crs.linear_units_factor else 1.0
            sx, sy = abs(res[0]) * factor, abs(res[1]) * factor
            return (sx, sy), sx * sy, "Projected CRS: pixel size derived from the affine transform."
        if crs.is_geographic and bounds_wgs84:
            lat = (bounds_wgs84["bottom"] + bounds_wgs84["top"]) / 2
            sx, sy = geographic_pixel_size_m(res[0], res[1], lat)
            return (sx, sy), sx * sy, (
                "Geographic (lon/lat) CRS: pixel size approximated at the scene's centre latitude; "
                "treat areas as approximate."
            )
    except Exception:  # noqa: BLE001 - metadata can be malformed
        pass
    return None, None, "CRS units could not be interpreted: real-world area cannot be computed."


def area_km2(pixel_count: int, pixel_area_m2: float | None, scale: float = 1.0) -> float | None:
    """Convert a pixel count at working resolution to km². ``scale`` = working px / native px."""
    if pixel_area_m2 is None or scale <= 0:
        return None
    return pixel_count * (pixel_area_m2 / (scale * scale)) / 1e6
