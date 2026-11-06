# Supported API

## Public package facade

The stable public API is the package root plus packaged configuration resources:

```python
from viewshed_toolkit import (
    DEFAULT_STAGES,
    STAGES,
    AppConfig,
    DistanceProfile,
    StageInvocation,
    StageSpec,
    ViewshedRequest,
    ViewshedRunResult,
    WorkflowIdentity,
    build_distance_profile,
    build_pair_distances,
    load_app_config,
    plan_components,
    process,
    run_component_stage,
    run_components,
    run_stage,
    run_viewshed,
    validate,
    validate_distance_product,
)
from viewshed_toolkit.resources import default_config_path
```

`load_app_config` reads and validates configuration without creating output directories:

```python
from viewshed_toolkit import load_app_config
from viewshed_toolkit.resources import default_config_path

config = load_app_config(default_config_path())
print(config.config_hash)
```

The main calls have distinct scopes:

| Call | Behavior |
| --- | --- |
| `load_app_config(path)` | Read-only configuration loading and normalization. |
| `plan_components(config, ...)` | Inspect a component dependency plan and local prerequisites without running stages. |
| `run_component_stage(config, stage, ...)` | Execute exactly one explicit component stage. |
| `run_components(config, ...)` | Build the selected component dependency closure and retain its products. |
| `run_stage(config, invocation)` | Execute one registered stage; writes that stage's outputs. |
| `run_viewshed(config)` | Execute every canonical stage and retain the durable static outputs. |
| `process(request)` | Execute selected stages, validate expected paths, and write a run manifest. |
| `validate(artifacts)` | Check that referenced artifact paths exist; it is not a schema or scientific validation. |

Both `run_viewshed` and a complete `process` request clean disposable scratch after successful
stage execution. The default `run.cleanup_policy: retain_reusable` keeps configured sources,
prepared raster/geometry caches, LOS checkpoints and working factor tables for validated reuse.
`compact` requests the earlier compact-output cleanup while still protecting configured source
inputs. Cleanup remains confined to the configured output root and follows durable-output
validation. See [cache retention](configuration.md#cache-retention-and-cleanup).

## Running selected stages

`StageInvocation` is the typed, parser-free way to call one stage:

```python
from viewshed_toolkit import StageInvocation, load_app_config, run_stage

config = load_app_config("configs/salish_sea.yaml")
result = run_stage(
    config,
    StageInvocation(
        "build-distance-weights",
        source_type="land",
        overwrite=False,
    ),
)
```

The canonical stage order is:

1. `download-data`
2. `build-land-cells`
3. `prepare-source-target-lookup`
4. `build-distance-weights` for land and water
5. `build-dual-surface-canopy-weights`
6. `terrain-weight` for water
7. `build-vegetation-path-weights` for water
8. `finalize-viewshed-lookups`
9. `export-static-maps`

`STAGES` and `DEFAULT_STAGES` expose these canonical stage names. Some stages expand into separate
land and water invocations through the registry.

For resumable, manifest-backed orchestration:

```python
from pathlib import Path

from viewshed_toolkit import ViewshedRequest, process

result = process(
    ViewshedRequest(
        config=Path("configs/salish_sea.yaml"),
        stages=("build-land-cells",),
        run_id="land-cells-local",
        resume=True,
    )
)
```

`ViewshedRequest` accepts an optional `WorkflowIdentity`. Without one, the service reads the
configuration's `provenance` section and otherwise uses toolkit-generic defaults.

Resume requires a complete manifest with matching configuration, maintained scientific algorithm
versions, stage identity, current local input fingerprints, and full output checksums. A failed or
partial manifest is not a resumable completed run. Changed input fingerprints, invalid/missing
outputs, and older manifests without current fingerprints fail before stage execution.
Recovery requires explicit `run_stage(..., StageInvocation(..., overwrite=True))` calls for the
affected stages, followed by a **new run ID**. `force=True` cannot
bypass these checks or make existing scientific stage caches current. For a complete workflow,
the recorded input snapshot reflects its intentional post-success cleanup. These local checks do
not establish freshness at remote providers. Algorithm identity uses maintained producer version
constants, not automatic source-code hashing; numerical changes must update the relevant versions.
See [caching and failures](pipelines.md#caching-and-failures).

## Canonical advanced imports

Advanced code should import directly from the module that owns the implementation:

```python
from viewshed_toolkit.pipeline.prepare.area.observers import build_observers_from_sample_points
from viewshed_toolkit.pipeline.visualization.data import aggregate_target_weight_sums
from viewshed_toolkit.pipeline.weights.terrain.runner import run_source_cells
```

The old pass-through modules are intentionally absent:

```text
viewshed_toolkit.aggregation
viewshed_toolkit.observers
viewshed_toolkit.raster
viewshed_toolkit.terrain
viewshed_toolkit.validation
viewshed_toolkit.viewshed
viewshed_toolkit.visualization
```

Only the package-root facade is covered by the public compatibility contract. The
`viewshed_toolkit.pipeline` tree is available for advanced stage-level use, while anything under
`viewshed_toolkit._internal` is private implementation support.

## Command line

The following entry points are equivalent:

```bash
viewshed-toolkit --help
python -m viewshed_toolkit --help
```

Use `<command> --help` to inspect a stage without running it. CLI commands are presentation layers
over the same canonical stage functions; registered compatibility command names may appear in
`--help`, but they are not additional Python APIs.

## Standalone distance-product API

The package root exports a small typed interface for raster-free distance reuse:

```python
from viewshed_toolkit import (
    DistanceProfile,
    build_distance_profile,
    build_pair_distances,
    validate_distance_product,
)

pair_path = build_pair_distances("configs/salish_sea.yaml", source_type="land")
profile_path = build_distance_profile(
    pair_path,
    DistanceProfile(
        "sensitivity-5km",
        selected_model="exponential",
        exponential_lambda_km=5.0,
        hard_cutoff_km=20.0,
    ),
)
record = validate_distance_product(profile_path)
```

`build_pair_distances` consumes the validated canonical pair lookup and vector provenance.
`build_distance_profile` consumes only a validated pair-distance Parquet artifact and its sidecar.
`validate_distance_product` checks either product without a complete static workflow. The CLI
equivalents are `build-pair-distances`, `build-distance-profile`, and
`validate-distance-product`; see [distance products](distance-products.md).

The profile object is deliberately separate from the integrated `distance_weight` configuration.
Creating a profile cannot change terrain/canopy LOS. `run_components(..., target="distance")`
continues to build the raw product and the default compatibility `distance_weights.parquet`.

## Explicit component API

The package root exports the component planner and execution APIs:

```python
from viewshed_toolkit import load_app_config, plan_components, run_component_stage, run_components

app = load_app_config("configs/salish_sea.yaml")
plan = plan_components(app, target="static", source_type="land", run_id="land-components")
print(plan["ready"], plan["stages"], plan["issues"])

run_component_stage(app, "download-dem")       # acquisition only
run_component_stage(app, "prepare-dem")        # existing downloaded inputs only
run_component_stage(app, "build-dem-weights")  # prepared DEM and pair lookup required

outputs = run_components(app, target="static", source_type="land", run_id="land-components")
```

All three accept a config path or `AppConfig`. `run_component_stage` returns the stage's output path;
`run_components` returns a stage-name-to-path mapping and writes a durable run manifest with
status, checksums, and sampled performance metrics. Valid build targets are `dem`, `chm`,
`distance`, `static`, and `all`. `static` includes finalization and validation; `all` adds factor
maps. `overwrite=True` explicitly rebuilds requested stages. Dependencies follow `source_type`:
water builds omit raster acquisition/preparation, and land builds share preparation when both
surface components need computation.

`plan_components` accepts keyword arguments `target="all"`, `source_type="land"`,
`run_id="components"`, and `overwrite=False`. It returns a read-only report containing `ready`,
ordered `stages`, `issues`, input
metadata, planned acquisition, backend capabilities, output roots, run identity/conflicts, cache
presence, and resource/workload metadata. The CLI equivalent is `build ... --dry-run`; it exits
with status 1 when the report is not ready. `overwrite=True` affects the reported manifest-conflict
decision but performs no writes in the planner.

Configuration loading retains mandatory shared-study identity/checksum validation. After loading,
planning does not hash input contents or scan raster/geometry rows. Existing caches are explicitly
`present_but_unverified`; readable headers and raster envelopes do not establish valid-data
coverage or scientific correctness. Provider freshness/network access and a regional ETA are not
checked. The normal build validates cache contracts and outputs before reuse.

Advanced provider implementations use `pipeline.providers.RasterProvider`, `Asset`,
`DownloadResult`, and `register_provider`. Dataset settings use `pipeline.config.datasets`.
Provider registration must precede loading a configuration that names the new provider.

The component API has no implicit cleanup. Its final tables and maps use a separate namespace;
the original public `process` and `run_viewshed` retain their paired promotion and configured
post-success cleanup contract above.
See [pipeline stages](pipelines.md) for exact dependencies and [configuration](configuration.md)
for the intentionally preserved scientific model.

## Explicit coastal shared study

```python
from viewshed_toolkit import load_study_config, load_study_membership

reporting = load_study_membership("/path/to/study.v1.json", role="water_reporting")
land = load_study_membership("/path/to/study.v1.json", role="land_source")
water = load_study_membership("/path/to/study.v1.json", role="water_source")
```

Each reader validates the packaged schema, production status, exact mask/manifest bytes and
sorted native R7 IDs. Source roles require a separately pinned owner extent and matching LOS/AOI
policy. No sibling package, workspace validator import or bbox fallback is used.

Add `shared_study: {config_path: path/to/study.v1.json}` to a Viewshed YAML profile to use these
roles in source-cell, target-cell and canonical pair-universe preparation. The path resolves from
that YAML file. The physical land/water context is checksum-bound to the selected manifest;
conflicting configured context paths and mismatched R7/LOS settings fail. Configuration loading
remains read-only. Reporting targets use the exact registry; land and water sources use their
separate memberships and can share a mixed H3 cell. The source planning bbox covers the explicit
owner extent. Terrain, canopy, LOS and distance formulas retain their existing contracts.

Shared identity, source memberships and source extent enter runtime/cache provenance. Prepared
land geometry retains positive source-land support and validates its cache against current input
identity and content. A regional registry does not establish complete native DEM/CHM coverage or
validate a regional viewability-weight rebuild.
