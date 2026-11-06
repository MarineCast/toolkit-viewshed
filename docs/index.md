# Documentation

Viewshed Toolkit exposes a small supported API over a staged geospatial pipeline.

- [Project overview](../README.md): installation, repository layout, case-study scope, and checks.
- [Supported API](api.md): stable imports, stage-level imports, and execution behavior.
- [Methodology](methodology.md): scientific model, artifact grain, and interpretation limits.
- [San Juan Islands demo](san-juan-demo.md): small real-data example, reproducible commands,
  documentation figures and interactive map.
- [Completed regional viewshed](reports/full-regional-run-2026-11-05.md): validated land and
  water products, retained-input runtime and the `Data/Viewshed` delivery.
- [Salish Sea case study](salish-sea-case-study.md): regional acquisition, components, and report.
- [Historical OrcaCast snapshot](reports/case-study-salish-sea.md): preserved copied-kernel evidence.
- [Historical OrcaCast resources](reports/orcacast-history.md): pinned source tree and artifact
  restoration instructions.
- [Historical validation status](reports/validation.md): migration-era checks and their limits.
- [Historical repository organization](reports/repository-organization.md): migration-era source
  boundaries and deferred maintainability work.

Implementation modules are grouped by phase under `viewshed_toolkit.pipeline`: `prepare`,
`weights`, `finalize`, and `visualization`, with `api`, `cli`, `config`, `contracts`, and
`diagnostics` supporting those phases. Shared persistence, geometry, raster, and configuration
primitives live under the private `viewshed_toolkit._internal` namespace.

## Explicit component workflow

- [Architecture](architecture.md)
- [Configuration](configuration.md)
- [Acquisition](data-acquisition.md)
- [Pipelines](pipelines.md)
- [Scientific methodology](scientific-methodology.md)
- [Distance products](distance-products.md): reusable pair distances and attenuation profiles.
- [Performance](performance.md)
- [2026-11-04 correctness and runtime audit](reports/audit-2026-11-04.md): reproduced defects,
  bounded measurements, and proposed improvements; no regional runtime claim.
- [2026-11-04 implemented fixes and validation](reports/implementation-2026-11-04.md): cache safety,
  bounded execution, preserved resolution/sampling, and measured component optimizations.
- [Salish Sea case study](salish-sea-case-study.md)
- [Refactor validation](reports/productionization.md)

- [Regional input collection and pixel coverage](reports/coverage-collection-2026-11-04.md):
  qualified terrain timing, unresolved canopy gaps and regional collection requirements.

- [Canopy gap reconciliation and paired benchmark](reports/canopy-resolution-2026-11-04.md):
  water/land distinction, mixed-source canopy, unchanged sampling and verified native timings.

- [Observer/water reconciliation and eight-cell benchmark](reports/source-reconciliation-2026-11-04.md):
  validated native source support, unchanged sampling policy, all eight cells and current timings.

- [Regional US/Canadian input qualification and representative paired benchmark (2026-11-04)](reports/regional-qualification-2026-11-04.md)

- [Inland-water elevation correction and unchanged-cohort paired benchmark (2026-11-04)](reports/inland-water-elevation-2026-11-04.md)

- [Bounded workflow runtime and reusable-cache validation (2026-11-05)](reports/workflow-runtime-2026-11-04.md)
