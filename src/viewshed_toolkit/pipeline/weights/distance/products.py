"""First-class H3 pair-distance and reusable attenuation-profile products."""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

import h3
import numpy as np
import polars as pl

from viewshed_toolkit._internal.artifacts import checksum_path

from ...config import AppConfig, load_app_config, load_metadata_sidecar
from ...config.distance import (
    DistanceWeightConfig,
    load_distance_runtime,
    load_distance_weight_config,
)
from ...config.study import with_study_config
from ...contracts.artifacts import final_artifact_paths_from_raw
from ...contracts.components import PAIR_KEYS, fingerprint
from ...contracts.distance import (
    DISTANCE_METHOD,
    DISTANCE_PRODUCT_SCHEMA_VERSION,
    DISTANCE_PROFILE_ALGORITHM_VERSION,
    DISTANCE_PROFILE_SCHEMA,
    PAIR_DISTANCE_ALGORITHM_VERSION,
    PAIR_DISTANCE_SCHEMA,
    distance_product_cache_matches,
    distance_profile_path,
    normalize_profile_id,
    normalize_source_type,
    package_version,
    pair_distance_path,
    read_distance_product_record,
    write_distance_product,
)
from ...contracts.pairs import LOOKUP_ALGORITHM_VERSION, SOURCE_TARGET_LOOKUP_SCHEMA
from .compute import distance_weight_values

PAIR_PRODUCT_KEYS = ["source_type", *PAIR_KEYS]
PAIR_SCIENTIFIC_FIELDS = (
    "schema_version",
    "schema",
    "algorithm_version",
    "source_type",
    "source_h3_resolution",
    "target_h3_resolution",
    "distance_method",
    "units",
    "candidate_policy",
    "pair_content_identity",
)


def _target_resolution(app: AppConfig) -> int:
    return int(app.h3.target_resolution or app.h3.source_resolution)


def _pair_content_identity(frame: pl.DataFrame) -> str:
    """Hash canonical values independent of Polars row-hash API/version and row order."""
    digest = hashlib.sha256()
    digest.update(b"pair_values_jsonl_v2\n")
    canonical = frame.select([*PAIR_PRODUCT_KEYS, "distance_m", "distance_km"]).sort(
        PAIR_PRODUCT_KEYS
    )
    for row in canonical.iter_rows():
        digest.update(
            json.dumps(row, ensure_ascii=True, allow_nan=False, separators=(",", ":")).encode(
                "ascii"
            )
        )
        digest.update(b"\n")
