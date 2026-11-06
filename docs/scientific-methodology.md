# Scientific methodology

This page is the numerical source of truth for the static viewability products. The
[methodology guide](methodology.md) is a staged, conceptual overview; where a diagram or shorthand
there differs from the definitions below, this page defines the implemented contract.

These products describe static observation geometry and viewability. They do not represent
observer effort, access, reporting capture, detection probability, whale occurrence, population
abundance, or ecology.

## Pair universe and notation

The durable grain is one unique `source_h3 × target_h3` pair. The area-preparation lookup is the
canonical pair universe: visibility stages may emit sparse rows, but they may not invent pairs
outside that lookup.

For a source cell `s` and target cell `t`:

- `O_s` is the ordered set of actual observer samples in the active part of `s`; `N_s = |O_s|`.
- `P_t` is the target-water population used by the land raster kernel. `M_t` is its persisted
  `target_water_pixel_count` denominator.
- `T_t` is the deterministic target-water sample set used by the water kernel; `Q_t = |T_t|`.
- `L_b(o, p)` is 1 when observer `o` can see target pixel or sample `p` on surface `b`, and 0
  otherwise. The surface is `bare` or `canopy` for land sources.
- `d(o, p)` is projected observer-to-target distance in kilometres.
- `D(d)` is the configured distance-decay function after clipping to `[0, 1]` and application of
  the hard distance cutoff.

All means below include blocked and out-of-range observer/target combinations as zero. They are
not means over only the visible combinations.

## Deterministic observer sampling

Sampling is performed inside the active land or water geometry in the configured projected CRS;
the selected coordinates are then returned in WGS84. In `fixed` mode the requested count is the
configured maximum. In `active_fraction` mode:

```text
requested = clamp(floor(max_samples × active_fraction + 0.5), min_samples, max_samples)
```

The active fraction is the cell's land fraction for a land source and water fraction for a water
source, clipped to `[0, 1]`. A missing fraction or active geometry is an error in adaptive mode.

The spatial design is deterministic:

1. Repair the polygonal geometry and sort disconnected components by descending area, then by
   rounded centroid coordinates, with normalized geometry bytes breaking any remaining tie.
2. Construct the repaired polygon or sorted multipart geometry before selecting its representative
   interior point. When centroid inclusion is enabled, use that point as the initial seed; then
   seed every disconnected component before refinement, up to the design maximum.
3. Generate a fixed interior candidate grid in projected coordinates, with candidate density
   allocated in proportion to the square root of component area.
4. Select the remaining points by maximin distance. Distances are rounded to six decimal places
   before tie-breaking, and candidate order is stable.
5. Construct the design up to the configured maximum independently of the requested count and
   return a prefix. Smaller adaptive designs are therefore nested within larger designs.

Coordinates are de-duplicated; the sampler never pads a short design with repeated points. The
actual count is recorded as `sample_points_actual`, and that actual count is the production
observer denominator. Compatibility inputs without that field use, in order,
`sample_points_requested`, `sample_points_per_source_cell`, an explicitly supplied observer count,
and finally 1; new artifacts must persist the actual count.

The current sampler is `component_aware_projected_nested_maximin_v5`. The November 4, 2026 fix
moves the initial seed after repair and component ordering, so equivalent multipart geometry
cannot change a short observer prefix merely through component order. It preserves the maximin
method, candidate grid, configured counts and sampling modes. A bounded comparison against the
previous implementation retained exactly the same coordinates in 12 ordinary cases: rectangle,
concave polygon and unequal multipart geometry, each at 1, 3, 5 and 10 samples. Those cases do not
prove universal equivalence: corrected tied-component or invalid-geometry cases can change
coordinates, and their old partitions must be invalidated. Regression tests exercise reordered
equal-area components and nested prefixes without regenerating the existing sampling fixtures.

Implementation: [`prepare/area/sampling.py`](../src/viewshed_toolkit/pipeline/prepare/area/sampling.py)
and the source-role overrides in
[`config/loader.py`](../src/viewshed_toolkit/pipeline/config/loader.py). Regression coverage:
[`test_source_sampling.py`](../tests/pipeline/test_source_sampling.py) and
[`test_numerical_audit_regressions.py`](../tests/pipeline/test_numerical_audit_regressions.py).

## Distance decay

The same configured curve is evaluated in two places: at every observer/target pixel or sample
inside the physical kernel, and at H3-centroid distance for the separately inspectable
`weight_distance` artifact. For distance `d` in kilometres, the available curves are:

```text
logistic:    D(d) = 1 / (1 + exp((d - d50) / slope))
exponential: D(d) = exp(-d / lambda)
piecewise:   D(d) = 1                              when d <= near
                    1 - (d - near) / (far - near)  when near < d < far
                    0                              when d >= far
```

When `normalize_at_zero` is enabled, the logistic curve is divided by its value at zero before
clipping. Every curve is clipped to `[0, 1]`; distances beyond the resolved hard cutoff receive
zero. The cutoff defaults to the viewshed maximum distance when it is not set separately.

`weight_distance` is evaluated at H3-centroid distance and retained with `distance_m` and
`distance_km` for inspection. The reusable pair product records the exact centroid method,
candidate coverage, H3 resolutions, role, and lineage; named profile products record normalized
effective curve parameters and preserve the complete stored pair universe. See
[distance products](distance-products.md) for their schemas and execution contract. The established
compatibility table also retains `distance_model`.

The standalone centroid weight is **not** multiplied into the static weight again because
observer-to-target distance is already integrated below. H3-level summaries cannot generally
replace the joint sample kernel: `D(mean(d))`, `mean(D(d))`, and `mean(LOS × D(d))` are distinct
quantities.

Implementation: [`weights/distance/compute.py`](../src/viewshed_toolkit/pipeline/weights/distance/compute.py)
and the equivalent raster evaluator in
[`weights/terrain/summarize.py`](../src/viewshed_toolkit/pipeline/weights/terrain/summarize.py).
Regression coverage:
[`test_distance_weight_values.py`](../tests/pipeline/test_distance_weight_values.py),
[`test_distance_products.py`](../tests/pipeline/test_distance_products.py), and
[`test_terrain_visibility_support.py`](../tests/pipeline/test_terrain_visibility_support.py).

## Land-source raster kernel

For full-pixel aggregation, the bare-earth and canopy kernels are:

```text
J_b(s,t) = [Σ(o in O_s) Σ(p in P_t) L_b(o,p)] / (N_s × M_t)

K_b(s,t) = [Σ(o in O_s) Σ(p in P_t) L_b(o,p) × D(d(o,p))]
             / (N_s × M_t)
```

`J_b` is the unweighted joint LOS fraction. `K_b` is the distance-integrated physical kernel and
is persisted as `weight_terrain` (and as `distance_weighted_los_fraction`). Thus an observer that
sees 20 of 100 target-water pixels contributes across all 100 pixels, not only across the 20
visible pixels. Multiple observers use the same target denominator and add another factor of
`N_s` to the averaging population.

`M_t` is not the number of pixels available in a batch window. It is the immutable equivalent
water-pixel count derived from the complete target H3 geometry intersected with the canonical
water polygon in the configured equal-area CRS. This makes the denominator independent of batch
extent and scheduling. A non-positive or missing denominator is an error.

With sampled raster aggregation and pixel stride `q > 1`, only every `q`th row and column is
sampled and each sampled numerator represents `q²` pixels:

```text
J_b(s,t) = q² × visible_pair_count / (N_s × M_t)
K_b(s,t) = q² × distance_weight_sum / (N_s × M_t)
```

The sampled route is an approximation and should be checked against full aggregation. Accumulated
distance sums are quantized before cross-observer reduction so completion order does not change
the result. Final support is validated and bounded to `[0, 1]`.

Two additional diagnostics answer different questions:

- `any_observer_support_fraction` is the fraction of source observers that see at least one target
  pixel.
- `union_visible_target_fraction` is the approximate fraction of canonical target-water area seen
  by at least one observer.

They are not interchangeable with `J_b` or `K_b`.

Implementation: [`weights/terrain/summarize.py`](../src/viewshed_toolkit/pipeline/weights/terrain/summarize.py),
including the domain target-water denominator, and
[`weights/terrain/pixel_index.py`](../src/viewshed_toolkit/pipeline/weights/terrain/pixel_index.py).
Regression coverage: [`test_terrain_visibility_support.py`](../tests/pipeline/test_terrain_visibility_support.py)
and [`test_aggregation_accuracy.py`](../tests/pipeline/test_aggregation_accuracy.py).

## Terrain curvature, refraction, and endpoints

Raster LOS uses the GDAL curvature convention. At projected distance `r` metres from an observer,
the equivalent corrected terrain height is:

```text
height_corrected(r) = height_dem(r) - c × r² / (2R)
```

where `c` is `curvature_coefficient` and `R` is `earth_radius_m`. A coefficient of zero is the
configured flat-Earth case. GDAL receives the coefficient directly; the alternate raster backend
applies the equation explicitly.

Observer height is added above repaired bare-earth ground at the source sample. Target height is
added above the endpoint surface. Only pixels in an explicitly supplied, qualified
`paths.marine_water_mask_path` receive `sea_level_m`, including marine DEM voids. The marine mask
must be binary, aligned to the projected DEM, and a subset of canonical water. With no marine
mask, the DEM is preserved. The canonical all-water mask still defines target support and canopy
exclusion; it does not imply sea level.

Finite lake and river DEM heights remain unchanged, including river gradients. Inland DEM voids
remain missing before the existing endpoint repair below; they are never filled with sea level
from a generic water label. No per-lake constant or river smoothing is inferred. Preserving source
DEM heights does not establish surveyed lake levels, tidal datum accuracy, or hydrologic consistency.
Canonical raster-stack v4 and the water-elevation algorithm invalidate previous land endpoint,
partition and component results; qualified geometry-only water masks can still be reused.

Endpoint repair is deterministic and independent of the observer batch:

1. Prefer the value at the exact source-raster cell containing the endpoint-grid centre.
2. If that source cell is void, use the median of its immediate 3×3 neighbourhood only when at
   least three finite values exist.
3. Leave any unresolved endpoint for the configured DEM-gap policy. An unresolved observer
   endpoint fails rather than being replaced by a barrier.

The experimental xrspatial route resolves a cropped window's coordinates against the parent
grid with zero relative tolerance and a `1e-7` coordinate-unit absolute tolerance; a missing or
ambiguous match fails. With the required metre CRS, this avoids treating adjacent cells as equal
merely because their absolute UTM coordinates are large. This corrects the window alignment
edge case; it does not establish numerical parity between xrspatial and GDAL.

Implementation: [`weights/terrain/los.py`](../src/viewshed_toolkit/pipeline/weights/terrain/los.py)
and [`prepare/elevation/terrain.py`](../src/viewshed_toolkit/pipeline/prepare/elevation/terrain.py).
Regression coverage: [`test_gdal_inprocess_viewshed.py`](../tests/pipeline/test_gdal_inprocess_viewshed.py),
[`test_open_water_kernel.py`](../tests/pipeline/test_open_water_kernel.py), and
[`test_raster_cache_fingerprints.py`](../tests/pipeline/test_raster_cache_fingerprints.py).

## Canopy surface and observer clearance

Land sources are evaluated on matched surfaces:

```text
bare surface:   endpoint DEM
canopy surface: endpoint DEM + max(CHM, 0) on DEM-defined land
water pixels:   endpoint DEM on both surfaces
```

The CHM is aligned exactly to the endpoint DEM using the configured resampling method. Heights
below `minimum_canopy_height_m` are set to zero. Before each canopy LOS call, a private surface
overlays bare-earth endpoint elevation at the observer pixel and at grid-cell centres within
`observer_canopy_clearance_radius_m` of that observer. This makes eye height relative to ground
and prevents the observer's own canopy cell from trapping the ray. The shared canopy base is not
mutated, so one observer's clearance cannot affect another observer.

This grounded-canopy implementation uses GDAL. Canopy with `backend: xrspatial` is explicitly
unsupported and rejected before LOS, including programmatically created canopy variants and
paired land runs. A dependency-resolved land canopy build rejects the combination before
acquisition. The toolkit does not substitute a canopy-top observer or another physical method.

Let `K_bare` and `K_canopy` be the distance-integrated kernels above. The conditional canopy
factor and final land weight are:

```text
C(s,t) = min(K_canopy, K_bare) / K_bare   when K_bare > 0
C(s,t) = 1                               when K_bare = 0

K_static(s,t) = K_bare × C
```

The minimum prevents numerical or surface anomalies from making canopy improve bare-earth
support. `C = 1` for a terrain-blocked pair is a neutral factor with
`canopy_support=terrain_blocked_neutral`, not evidence of clear canopy. `canopy_los_raw` retains
`K_canopy` as an intermediate diagnostic; `weight_vegetation` is `C`, not a final static product.

Implementation: [`prepare/elevation/canopy.py`](../src/viewshed_toolkit/pipeline/prepare/elevation/canopy.py),
[`weights/canopy_visibility.py`](../src/viewshed_toolkit/pipeline/weights/canopy_visibility.py),
and [`weights/components.py`](../src/viewshed_toolkit/pipeline/weights/components.py). Regression
coverage: [`test_canopy_surface.py`](../tests/pipeline/test_canopy_surface.py),
[`test_gdal_inprocess_viewshed.py`](../tests/pipeline/test_gdal_inprocess_viewshed.py), and
[`test_terrain_factor_composition.py`](../tests/pipeline/test_terrain_factor_composition.py).

## Water-source opaque-land kernel

Water sources use the fixed `water_viewing.source_samples_per_cell` source-role policy and
deterministic interior target-water samples, not the land raster population. For every source
observer and target sample, the kernel blocks the straight segment if it intersects canonical
mapped land or is within the configured exact planar land-clearance distance. See
[projected land blockers](#projected-land-blockers-and-repeat-preparation) for index, projection
repair, and zero-length ray semantics. It also tests the configured two-ended refracted horizon:

```text
R_effective = R / c
horizon(h)  = sqrt(2 × R_effective × h + h²)
maximum geometric range = horizon(observer_height) + horizon(target_height)
```

For `c <= 0`, the flat-Earth configuration has no geometric horizon. The horizon and opaque-land
tests are applied to each observer/target sample pair. Conservative cell-level prefilters may
skip work only when they prove the complete target is beyond the horizon; they do not declare
visibility.

The configured `viewshed.max_distance_m` is also applied to each observer/target sample pair:
distance **equal to** that maximum is eligible; greater distance contributes zero. A finite
geometric horizon remains a separate test requiring distance strictly below the horizon. The
distance-decay cutoff is independent and can further reduce the weighted numerator. Increasing
that cutoff cannot extend LOS beyond the configured maximum range. Cell-centroid filtering alone
cannot enforce these sample-level bounds.

Blocked and out-of-range samples remain in `N_s × Q_t`; neither numerator is renormalized over
only the surviving samples. The November 4, 2026 correction is versioned as
`water_land_mask_sample_kernel_v2`. It changes affected short-range or extended-horizon cases;
the bounded counterexample does not establish an error in the canonical small-craft configuration,
whose horizon is shorter than its 30 km maximum range.

The water denominators are exact for the sampled design:

```text
J_water(s,t) = [Σ(o in O_s) Σ(p in T_t) L(o,p)] / (N_s × Q_t)

K_water(s,t) = [Σ(o in O_s) Σ(p in T_t) L(o,p) × D(d(o,p))]
                 / (N_s × Q_t)
```

The water terrain weight is `K_water`. Its canopy factor is explicitly 1 with
`canopy_support=not_applicable`; that is a policy state, not measured canopy transparency.

Implementation: the water kernel and horizon in
[`weights/terrain/gdal.py`](../src/viewshed_toolkit/pipeline/weights/terrain/gdal.py), with the
shared sampler in [`prepare/area/sampling.py`](../src/viewshed_toolkit/pipeline/prepare/area/sampling.py).
Regression coverage: [`test_open_water_kernel.py`](../tests/pipeline/test_open_water_kernel.py).

## Raster gaps, sparse rows, and missing artifacts

“Missing is not zero” applies to artifacts, pair coverage, and unknown model state. It does not
forbid an explicitly configured scientific assumption about nodata pixels inside an otherwise
validated raster. These cases are intentionally different:

| Case | Meaning | Numerical treatment |
| --- | --- | --- |
| Missing or stale component artifact, incomplete source completion, missing canonical pair, or invalid provenance | The workflow cannot establish the model result | Fail; never substitute zero or a neutral factor |
| Absent row in a complete, successfully validated sparse LOS partition | The modeled pair had no visible support | Densify against the canonical pair universe and assign terrain support zero |
| Missing optional unweighted LOS diagnostic | The backend did not provide that diagnostic | Preserve null; do not report zero |
| Water canopy component | Canopy is outside the water-source model | Assign neutral 1 and record `canopy_support=not_applicable` |
| CHM nodata over DEM-defined land with policy `error` | Canopy obstruction is unknown | Fail |
| CHM nodata over DEM-defined land with policy `zero` | The configuration assumes no canopy height at those pixels | Use zero CHM and record/hash the policy; this is an assumption, not observed zero |
| Remaining non-observer DEM nodata with policy `error` | Terrain elevation is unknown | Fail |
| Remaining non-observer DEM nodata with policy `opaque_barrier` | Unknown terrain must not create false visibility | Replace it with the configured high barrier for LOS and record/hash the policy; this is conservative obstruction, not a known elevation |

Sparse-to-zero conversion is allowed only after every expected source has exactly one successful
completion record and observed sparse rows have valid non-null weights and unique keys. A failed
source, absent partition, duplicate key, null observed weight, stale hash, or pair-universe
mismatch prevents densification and composition. An empty but validated canonical universe stays
empty.

The canonical Salish Sea configuration deliberately chooses `canopy_nodata_policy: zero` and
`dem_nodata_policy: opaque_barrier`. Those regional assumptions are documented in the
[Salish Sea case study](salish-sea-case-study.md); they are not universal defaults to apply to
other regions without scientific justification.

Implementation: nodata policies in
[`prepare/elevation/terrain.py`](../src/viewshed_toolkit/pipeline/prepare/elevation/terrain.py) and
[`prepare/elevation/canopy.py`](../src/viewshed_toolkit/pipeline/prepare/elevation/canopy.py);
sparse completion and densification in
[`weights/components.py`](../src/viewshed_toolkit/pipeline/weights/components.py); pair validation
and composition in [`finalize/`](../src/viewshed_toolkit/pipeline/finalize/). Regression coverage:
[`test_raster_cache_fingerprints.py`](../tests/pipeline/test_raster_cache_fingerprints.py),
[`test_static_pair_universe.py`](../tests/pipeline/test_static_pair_universe.py),
[`test_terrain_factor_composition.py`](../tests/pipeline/test_terrain_factor_composition.py), and
[`test_component_workflow.py`](../tests/pipeline/test_component_workflow.py).

## Reproducibility boundary

Sampling algorithm versions, observer designs, source fingerprints, grid identity, configuration
hashes, and scientific hashes are part of cache and provenance validity. Integrated-model distance
changes invalidate the integrated terrain calculation even though the centroid-distance artifact
is not an upstream input to that calculation. Standalone profile changes invalidate only their
content-addressed profile outputs and do not alter integrated LOS. Separate component execution
and paired execution use the same LOS and sampling implementations; fixture parity is tested at
absolute tolerance `1e-7`.
Those fixtures establish software regression parity, not regional ecological or field-observation
validity.

Land partition identity includes the canonical source-target lookup's content signature, so a
new target cannot be filled as zero by reusing an older incomplete partition. Sampling, water
kernel and backend alignment versions participate in reuse checks. Worker count is excluded
from terrain partition identity because fixed-point sums and observer bitwise unions preserve
completion-order independence; configuration changes to scientific sampling or support still
invalidate reuse. A synthetic native coastal rebuild with one and four workers produced exactly
matching component tables, and a worker-only change reused partitions without invoking LOS.
This is bounded software evidence, not a regional runtime or coverage result.

The current regional parameter values and version names live in
[`configs/salish_sea.yaml`](../configs/salish_sea.yaml). The code and regression links above are
the authoritative owners for algorithm details and edge-case behavior.

Distance-free LOS and late composition from persisted sample-level LOS are possible future model
designs. They are not implemented by the standalone centroid products and would require a new
scientific contract and validation evidence.

## Source coverage and mixed canopy inputs

A published canopy product can deliberately mask built-up land; nodata must not be inferred to
mean no trees. Independent hydrography can establish nominal open-water support, while mapped
swamp/marsh may still carry canopy. Supplementary heights require explicit source availability,
units, alignment, dates and missingness checks. Preserve valid primary heights, record exactly
which land pixels are supplemented, and keep known water/not-applicable distinct from a modeled
zero canopy height. A composite with multiple source dates is not a uniform-year observation.
The [bounded canopy reconciliation](reports/canopy-resolution-2026-11-04.md) records one implemented
benchmark recipe and its limits; it is not an adopted global source policy or field validation.

### Regional domain conversion and geometry caches (2026-11-04)

A projected raster domain is densified at no more than 1 km before geographic conversion;
transforming only four corners can exclude water from large regional grids. Canonical raster
stack v3 and land partition/component identity bind that algorithm. H3 geometry v2 intersects
unchanged native cells with vector water using prepared containment/disjoint tests and padded
local clips; invalid fast clips fall back to exact overlay. The target denominator remains the
complete native H3 water intersection measured in EPSG:6933, rather than a raster pixel area.
Tiny floating-point overlay differences require rebuilding old geometry/partitions, whose
identity includes the geometry algorithm version for both roles. Work tiling does not change
resolution, full-pixel aggregation, observer sampling, or missingness rules. Source and field
qualifications for the expanded DEM/canopy recipe are recorded in the
[regional qualification report](reports/regional-qualification-2026-11-04.md).

Regional input qualification adds a 60 m **preparation/QA guard** to cover inscribed 31 km buffer
arc approximation error, clipped to the existing raster grid. This changes acquired/checked support,
not LOS radius, analysis resolution, aggregation stride or observer policy. Water-only H3 area
preparation uses the same supplied water intersection without constructing an unused land
complement; the existing land-derived fallback remains available. A height-only DEM update may
reuse a water mask only with matching grid/domain/source identities and verified mask bytes;
its endpoint terrain is always rebuilt. Source availability and repeatability do not validate
field heights or uniform canopy vintage. The subsequent
[inland-water correction](reports/inland-water-elevation-2026-11-04.md) replaces the earlier
blanket water flattening with explicit marine-only sea-level assignment and reruns the paired
benchmark on the same source geometries and observer samples.

### Reusing domains without changing support (2026-11-04)

Regional shoreline fill retains its existing rule: add only Natural-Earth offshore-water
components touching the domain boundary to the supplied canonical water, then take the land
complement. Preparation now evaluates the equivalent set identity
`A \ (W union O) = (A \ W) \ O`. Selected offshore components are assembled as a disjoint
MultiPolygon and subtracted together, avoiding a regional dissolve and repeated subtractions.
No vertex simplification, coordinate rounding, raster resampling or sampling change is applied.
Water partition identity binds the domain geometry algorithm version.

Clipped vector unions and resulting domains can reuse exact WKB with matching source-byte,
extent, GEOS, algorithm and output-checksum contracts. A cache does not establish source accuracy.
See [cache retention](configuration.md#cache-retention-and-cleanup) for lifecycle behavior.

### Projected land blockers and repeat preparation

Regional water-source blockers retain the mapped land model and configured coastal clearance.
The WGS84 domain is projected without simplification. Projection can introduce self-intersections
in otherwise valid geographic polygons; invalid projected components are repaired with Shapely's
native **linework** `make_valid`, then validated before use. Original vector files are never
rewritten. The repair receipt records validity reasons and before/after component-area sums;
these are topology diagnostics, not surveyed area accuracy.

Prepared land components are indexed with an STRtree. A ray is blocked when it intersects
land, or when its exact planar Euclidean distance to the indexed land boundary is at most the
configured clearance (default 30 m). Boundary line chunks partition the original segments exactly;
they add no coastline vertices and require no regional polygon buffer or dissolve. Original land
intersections also handle rays wholly inside a land component. Overlapping components are combined
by Boolean OR, never by summing support. Exact zero-length rays (a source sample equal to its
target sample) use a valid Point predicate: repeated-coordinate LineStrings are invalid and can
be missed by GEOS STRtree `dwithin`. The point conversion preserves the represented ray exactly;
no epsilon, sample displacement or sampling reduction is introduced.

This replaces the former 16-quadrant-segment polygon-buffer approximation to the same clearance.
At 30 m its circular-arc chord deficit can reach `30 * (1 - cos(pi/64))`, about **0.0361 m**.
Exact-distance tests can therefore change decisions near the former buffered boundary; native
buffer simplification and rounding also cease to define the clearance test.
This is a versioned numerical improvement; resolution, sampling and the configured clearance do
not change. Projection and boundary-index receipts bind source geometry bytes, CRS, clearance,
algorithm/library versions and full cached-output checksums. Changed or corrupt caches rebuild.
An initial native projection repair may be expensive; validated retained results avoid repeating it.

Static-map water-mask caching preserves the existing pixel-centre rasterization, grid and
`all_touched=False` policy. Cache identity includes actual polygon content, CRS, transform,
shape, algorithm and library versions; persisted TIFF checksums and grid metadata are verified
before reuse. Map caching changes neither LOS resolution nor observer sampling.
