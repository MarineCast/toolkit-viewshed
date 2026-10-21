"""YAML loading and schema normalization for viewshed configuration.

Scientific and operational role
-------------------------------
This module owns the conversion from the compact human-layer YAML shape to the
nested viewshed runtime schema consumed by the pipeline. It intentionally does
not contain terrain, distance, or vegetation modeling logic.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from viewshed_toolkit._internal.config.common_areas import (
    bbox_from_config as common_bbox_from_config,
)
from viewshed_toolkit._internal.config.data import load_data_config
from viewshed_toolkit._internal.config.paths import resolve_config_path
from .datasets import CompositionConfig, DatasetsConfig
from .case_study import CaseStudyConfig


def load_yaml_config(config_path: str | Path, *, apply_study: bool = True) -> dict[str, Any]:
    config_path = resolve_config_path(config_path)
    raw = load_data_config(config_path, domains="HUMAN_LAYER")
    is_normalized_runtime = any(
        key in raw
        for key in (
            "region",
            "h3",
            "batch",
            "vegetation_weights",
            "vegetation_path_weights",
        )
    )
    if "viewshed" in raw and not is_normalized_runtime:
        viewshed_raw = raw["viewshed"]
        if not isinstance(viewshed_raw, dict):
            raise ValueError("Config section 'viewshed' must be a mapping.")
        raw = viewshed_raw
    if not isinstance(raw, dict):
        raise ValueError(f"Config file must parse to a dictionary: {config_path}")
    normalized = normalize_viewshed_config(raw)
    from .shared_study import apply_shared_study
    from .study import adapt_raw_config, load_study_config, selected_study_path

    if apply_study and selected_study_path() is not None:
        if "shared_study" in normalized:
            raise ValueError("Select one shared study through the CLI or the YAML profile")
        return adapt_raw_config(normalized, load_study_config())
    return apply_shared_study(normalized, config_path)
