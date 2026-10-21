"""Inspectable water-target domain, using the existing H3 classification policy."""

import uuid
from pathlib import Path

from ...config import AppConfig
from ...config.distance import load_distance_runtime, load_distance_weight_config
from ...config.study import with_study_config
from ...contracts.components import cache_matches, component_root, provenance, record_product
from . import domains
from .config import _lookup_config
from .universe import _classify_bbox_cells, _physical_cell_type_frame


@with_study_config
def build_target_cells(app: AppConfig, *, overwrite: bool = False) -> Path:
    output = component_root(app) / "geometry" / "target_cells.parquet"
    inputs = {"land": app.paths.land_polygon_path, "water": app.paths.water_polygon_path}
    if "marinecast_study" in app.raw_config:
        from ...config.reporting import load_reporting_support

        support = load_reporting_support(app.raw_config, app.viewshed.crs_projected)
        inputs.update(
            reporting_mask=support.mask_path, reporting_membership=support.membership_path
        )
    contract = provenance(
        app,
        "target_cells_existing_policy_v1",
        inputs,
    )
    if not overwrite and cache_matches(output, contract):
        return output
    runtime = load_distance_runtime(app.config_path)
    settings = _lookup_config(app.raw_config, runtime, load_distance_weight_config(app.raw_config))
    polygon = domains.target_domain_polygon(runtime)
<<<<<<< HEAD
    candidates = (
        list(support.cells)
        if "marinecast_study" in app.raw_config
=======
    from ...config.shared_study import runtime_memberships

    shared = runtime_memberships(app.raw_config)
    candidates = (
        list(shared["water_reporting"]["cells"])
        if shared is not None
>>>>>>> 5d1d2b6 (Add explicit shared-study geometry and distance product support)
        else domains.bbox_h3_cells(
            tuple(polygon.bounds),
            runtime.source_resolution,
            buffer_rings=settings.bbox_buffer_rings,
            strict_intersection=False,
        )
    )
    classified = _classify_bbox_cells(runtime, settings, cells=candidates, extent="target")
    roles = _physical_cell_type_frame(classified, settings)
    allowed = []
    if settings.include_water_targets:
        allowed.append("water")
    if settings.include_mixed_as_water_targets:
        allowed.append("mixed")
    cells = roles.loc[roles["cell_type"].isin(allowed), "h3_cell"]
    if shared is not None:
        cells = list(shared["water_reporting"]["cells"])
        if set(classified.h3_cell) != set(cells):
            raise ValueError("Shared reporting targets lack physical context")
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(f".{output.name}.{uuid.uuid4().hex}.tmp")
    try:
        classified[classified["h3_cell"].isin(cells)].sort_values("h3_cell").to_parquet(temporary)
        temporary.replace(output)
        record_product(output, contract)
    finally:
        temporary.unlink(missing_ok=True)
    return output
