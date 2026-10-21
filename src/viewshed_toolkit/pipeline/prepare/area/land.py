from __future__ import annotations

import argparse
import logging
import urllib.request
import zipfile
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Sequence

import geopandas as gpd
from shapely.geometry import box

from viewshed_toolkit._internal.geo.geometry import (
    safe_polygonal_difference,
    safe_polygonal_intersection,
    safe_polygonal_union,
)
from viewshed_toolkit._internal.geo.h3 import (
    bbox_h3_cells,
)

from ...config import (
    DEFAULT_CONFIG,
    VIEWSHED_DATA_ROOT,
    bbox_from_config,
    get_run_version,
    land_h3_path_from_config,
    load_yaml,
    resolve_existing_or_relative_path,
    seascape_water_polygon_path,
    stable_config_hash,
    validate_land_h3_resolution,
)
from ...config.distance import load_distance_runtime
from .geometry import ensure_h3_geometry_artifact, load_h3_geometry_lookup

CRS_WGS84 = "EPSG:4326"
DEFAULT_PROJECTED_CRS = "EPSG:32610"
NATURAL_EARTH_LAND_URL = "https://naturalearth.s3.amazonaws.com/10m_physical/ne_10m_land.zip"
LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class LandCellsResult:
    land_polygon_path: Path
    land_h3_path: Path
    natural_earth_path: Path
    n_land_features: int
    n_h3_cells: int
    h3_resolution: int


def bbox_candidate_h3_cells(
    bbox_wgs84: tuple[float, float, float, float],
    resolution: int,
    neighbor_distance: int = 1,
) -> set[str]:
    return set(
        bbox_h3_cells(
            bbox_wgs84,
            resolution,
            buffer_rings=neighbor_distance,
            strict_intersection=False,
        )
    )


def _land_domain_geometry(
    bbox_polygon,
    land_union,
    water_union,
):
    # The high-resolution water polygon is the best shoreline source. Its
    # complement captures islands/spits that Natural Earth misses. Because
    # territorial water stops offshore, use Natural Earth only to identify
    # open-water components connected to the bbox edge and add those to water.
    if water_union is None or water_union.is_empty:
        return land_union

    natural_earth_water = safe_polygonal_difference(
        bbox_polygon, land_union, label="land-cell bbox minus Natural Earth land"
    )
    offshore_water = safe_polygonal_difference(
        natural_earth_water,
        water_union,
        label="land-cell open water minus canonical water",
    )
    boundary_zone = bbox_polygon.boundary.buffer(1e-9)
    water_parts = [water_union]
    if not offshore_water.is_empty:
        for geom in getattr(offshore_water, "geoms", [offshore_water]):
            if not geom.is_empty and geom.intersects(boundary_zone):
                water_parts.append(geom)

    filled_water_union = safe_polygonal_union(gpd.GeoSeries(water_parts, crs=CRS_WGS84))
    filled_water = safe_polygonal_intersection(
        filled_water_union,
        bbox_polygon,
        label="land-cell filled water clipped to bbox",
    )
    return safe_polygonal_difference(
        bbox_polygon,
        filled_water,
        label="land-cell domain as bbox minus filled water",
    )


def natural_earth_land_path(cache_dir: Path | None = None, overwrite: bool = False) -> Path:
    cache_dir = cache_dir or (VIEWSHED_DATA_ROOT / "natural_earth")
    cache_dir.mkdir(parents=True, exist_ok=True)
    shp_path = cache_dir / "ne_10m_land.shp"
    if shp_path.exists() and not overwrite:
        return shp_path

    zip_path = cache_dir / "ne_10m_land.zip"
    if overwrite or not zip_path.exists():
        urllib.request.urlretrieve(NATURAL_EARTH_LAND_URL, zip_path)

    with zipfile.ZipFile(zip_path) as zf:
        zf.extractall(cache_dir)

    if not shp_path.exists():
        raise FileNotFoundError(f"Natural Earth land shapefile was not extracted: {shp_path}")
    return shp_path


def build_land_cells_for_config(
    config_path: str | Path,
    *,
    overwrite: bool = False,
    h3_resolution: int | None = None,
) -> LandCellsResult:
    raw, config_dir = load_yaml(config_path)
    bbox_wgs84 = bbox_from_config(raw)
    resolution = int(h3_resolution or raw.get("h3", {}).get("source_resolution", 6))
    region_cfg = raw.get("region", {})
    paths_cfg = raw.get("paths", {})
    projected_crs = str(
        raw.get("viewshed", {}).get("crs_projected")
        or region_cfg.get("crs_projected")
        or DEFAULT_PROJECTED_CRS
    )
    from ...config.study import domain_polygons_from_raw

    shared = domain_polygons_from_raw(raw, projected_crs)
    source_polygon = shared[1] if shared is not None else box(*bbox_wgs84)
    bbox_wgs84 = source_polygon.bounds
    coastal_buffer_m = float(region_cfg.get("coastal_buffer_m", 6_000))
    min_land_fraction = float(region_cfg.get("min_source_cell_land_fraction", 0.01))
    max_water_fraction_raw = region_cfg.get("max_source_cell_water_fraction", 0.95)
    max_water_fraction = None if max_water_fraction_raw is None else float(max_water_fraction_raw)
    land_h3_path = land_h3_path_from_config(raw, config_dir)
    land_polygon_path = land_h3_path.with_name("_LAND_CLIP_NOT_WRITTEN.parquet")
    configured_land_path = paths_cfg.get("land_polygon_path")
    ne_path = (
        resolve_existing_or_relative_path(configured_land_path, config_dir)
        if configured_land_path
        else natural_earth_land_path(overwrite=False)
    )
    if not ne_path.exists():
        raise FileNotFoundError(f"Configured land polygon does not exist: {ne_path}")

    if "shared_study" in raw:
        if resolution != 7:
            raise ValueError("Shared land-source preparation requires native R7")
        from .study import shared_land_frame, write_shared_land_frame

        frame = shared_land_frame(raw, projected_crs=projected_crs)
        frame["run_version"] = get_run_version(raw)
        frame["config_hash"] = stable_config_hash(raw)
        if land_h3_path.exists() and not overwrite:
            existing = gpd.read_parquet(land_h3_path)
            if (
                set(existing.h3_cell) != set(frame.h3_cell)
                or "config_hash" not in existing
                or not existing.config_hash.eq(stable_config_hash(raw)).all()
                or not existing.equals(frame)
            ):
                raise ValueError(
                    "Shared land cache identity mismatch; use a fresh run or overwrite"
                )
        else:
            write_shared_land_frame(frame, land_h3_path)
        return LandCellsResult(land_polygon_path, land_h3_path, ne_path, 1, len(frame), resolution)
