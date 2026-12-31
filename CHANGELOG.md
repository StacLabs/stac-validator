# STAC Validator Change Log

All notable changes to this project will be documented in this file.

The format is (loosely) based on [Keep a Changelog](http://keepachangelog.com/) and this project adheres to [Semantic Versioning](http://semver.org/).

## Unreleased

### Fixed

- `stac-validator validate --item-collection` and `--collections` now exit with code 1 when an item or collection is invalid, or when fetching a page fails. They always exited with 0. `StacValidate.valid` now covers all the items or collections, not only the last one

## [v4.9.1] - 2026-12-03

### Security

- Removed `pre-commit` and `pytest-mypy` from the `dev` extra so `uv.lock` no longer pins `filelock` — no patched release exists for Python 3.10 (CVE-2026-112940, Dependabot alert). `pre-commit` still runs via `uvx` (CI/Makefile), and `make test` now calls `uv run mypy` directly instead of `pytest --mypy`

### Fixed

- **`start_datetime`/`end_datetime` Range Comparison**: `FastValidator._validate_datetime_range` now parses both timestamps as RFC 3339 and compares them chronologically instead of lexicographically, so inverted ranges are caught when the timestamps use different UTC offsets (e.g. `start` at `00:00:00-05:00` vs `end` at `01:00:00Z`) or fractional seconds of different widths. Leap seconds (`:60`) sort correctly — after `:59` of the same minute and before the next minute — and unparseable values are left to schema validation instead of being string-compared. [#327](https://github.com/stac-utils/stac-validator/pull/327)
- **Dependabot Python Updates**: the Python ecosystem switched from `pip` to `uv` — `pip` cannot update `uv.lock`, so any Dependabot PR editing `pyproject.toml` would fail CI on `uv sync --locked`, and security fix PRs for pins that only exist in the lockfile (e.g. the `filelock` CVE above) could not be generated at all. Added `docker` ecosystem entries for the root and `server/` Dockerfiles, whose base images were untracked.

## [v4.9.0] - 2026-11-30

### Security

- Pinned all GitHub Actions `uses:` references to full commit SHAs (zizmor `unpinned-uses`, #275); the existing Dependabot `github-actions` config keeps pinned digests updated going forward

### Added

- **Schema Prefetch**: `prefetch_schemas()` and the `stac-validator prefetch <files>` command write every schema that validating the given STAC objects needs to the disk cache (`STAC_VALIDATOR_CACHE_DIR`), so a container built with a filled cache validates without network access. They record the URIs the validator build requests, including nested refs and RAM-cache hits, and fail on a download error, a base schema that needs the `jsonschema` fallback, two URIs in one run sharing a cache file, or an unusable `STAC_VALIDATOR_CACHE_DIR`.

### Changed

- Development tooling converted to `uv` (mirroring stac-check): `uv.lock` added, CI workflows use `astral-sh/setup-uv` + `uv sync --locked`, publishing uses `uv build`/`uv publish`, and both Dockerfiles install from the lockfile via `uv sync`
- `requires-python` bumped from `>=3.8` to `>=3.10` — dev dependencies (e.g. `mypy`) already required it and the CI matrix only tests 3.10–3.13
- Removed `tox.ini`/`tox/Dockerfile-tox` and pip-based Makefile targets; `make` targets now wrap `uv`/`uvx`

## [v4.8.0] - 2026-11-29

### Added

- **`SchemaFetchTransientError`**: `fetch_schema` raises this `RuntimeError` subclass when a schema can't be downloaded for a transient reason (timeout, connection error, a body cut off or corrupted in transfer, HTTP 408, 429 or 5xx, or exhausted retries), so callers can tell "schema unavailable, retry later" from an invalid record. A 404 or other 4xx still raises a plain `RuntimeError`.

### Changed

- **Schema Downloads Retry Once**: `fetch_schema` now uses its own `SCHEMA_HTTP_SESSION`, which retries a failed download once instead of three times, so a schema host that accepts connections but never answers stalls each schema URI for about 20 s instead of about 40 s. Crawler requests through `HTTP_SESSION` keep three retries. Auth, TLS or proxy settings for schema hosts now belong on `SCHEMA_HTTP_SESSION`; those set on `HTTP_SESSION` no longer apply to schema downloads.

### Fixed

- **Schema Outages No Longer Cache a Reduced Validator**: during a transient schema outage, `get_validator` used to skip the unreachable extension as "compiler incompatibility", or fall back to a partial or `jsonschema` base validator, and cache the result for the process lifetime. It now raises `SchemaFetchTransientError` and caches nothing, so the next call builds the full validator once the host is back. The `jsonschema` fallback, which resolves refs while validating, raises the same error on a lazy fetch failure. Extensions that 404 or don't compile are still skipped with a warning.

## [v4.7.1] - 2026-11-28

### Fixed

- API collection prefetch no longer fetches `rel=items` pages when the items would fall outside `max_depth` and never be validated — on a `--max-depth 2` walk this saves one request per collection (hundreds on large APIs under rate limits)
- API collection/catalog prefetch no longer refetches and revalidates a member URL that was already visited — e.g. a collection repeated across paginated index pages or reached earlier through a `child`/`item` link — avoiding duplicate `message` entries and wasted requests
- `visited` dedup now compares canonicalized URLs — lowercased scheme/host, default port stripped, `..` segments resolved, duplicate and trailing slashes collapsed — so a resource reachable under different spellings (e.g. an index member URL vs. a `child` link containing `..`) is fetched and validated once. Reported `path` values are the canonical form
- Under a result `limit`, API prefetch no longer eagerly fetches `rel=items` pages for every index member — items pages yield a variable number of results, so the batch would fetch pages for collections the limit never reaches. Items now load on demand inside each validated collection's own link loop. `limit` bounds the number of validated results, not the number of requests
- Paginated `catalogs` index endpoints no longer silently drop members after the first page — page advancement only read the `collections` key, so `catalogs`-keyed pages ended the walk early

## [v4.7.0] - 2026-11-27

### Added

- **FastValidator Configuration Options**: `FastValidator` now accepts `max_depth` (cap recursion before children are fetched), `headers` and `timeout` (applied to remote resource fetches), `session` (custom `requests.Session` instead of the module-global one), and `keep_documents` (opt-in `loaded_objects` map of result path → loaded document).
- **`fast` CLI Options**: `--max-depth` and `--header` flags for `stac-validator fast`.
- **`catalogs`/`collections` Index Endpoint Traversal**: API mode now follows `rel="catalogs"` and `rel="collections"` links, extracting `{id}`-bearing members the same way `rel="data"` collections lists are handled, so catalogs-extension trees are reachable.
- **API Detection Warning in Recursive Mode**: `run_recursive()` now warns when the root document looks like a STAC API (`conformsTo`), since only `child`/`item` links are traversed there; use `--api`/`run_api()` to traverse API links.
- **Pagination Cap and Truncation Reporting**: `FastValidator` accepts `max_pages` (pages followed per paginated endpoint, counting the first; `0` follows every page, default 1000), exposed in the CLI as `--max-pages`. Endpoints cut short by the cap are recorded on `truncated_endpoints` as `(endpoint path, pages consumed)` and `run_api()` prints a warning listing them so partial results are never silent.

### Changed

- **`quiet` Silences Validation Summaries**: `run_recursive()` and `run_api()` no longer print the summary and invalid-objects report when `quiet` is set; `valid` and `message` are unaffected. Root-load error output is also quiet-gated.

### Fixed

- **Pre-1.0 Type Inference**: documents without a `type` member (STAC <1.0) now infer `collection` (when `extent` is present) or `catalog` instead of reporting `stac_type: "unknown"`. A bare `license` field does not imply `collection`, so pre-1.0 catalogs with licenses classify correctly.
- **Prefetch Ignored Result Limit**: the collections prefetch no longer fetches `items` pages when the `limit` budget is already consumed by the collections being prefetched.
- **Prefetch Errors Silently Swallowed**: `items`-page prefetch failures are now logged via `logger.warning` instead of dropped; the link loop still retries and reports failures as before.
- **Session Shared Across Prefetch Threads**: parallel prefetch workers now use per-thread `requests.Session` replicas instead of sharing the module-global session, which is not documented thread-safe.
- **Non-Object Root Documents**: `run()`, `run_recursive()`, and `run_api()` now return a structured failure when the root document parses to a non-object JSON value instead of raising an attribute error.
- **Root Load Failures Produce Structured Results**: `run()`, `run_recursive()`, and `run_api()` now append a structured error result (`error_message`, `stac_type`, `stac_version`) to `message` when the root document cannot be loaded, instead of only printing to stdout and leaving `message` empty.
- **Remote Link Resolution Corrupting URLs**: `FastValidator` no longer mangles absolute URL bases (e.g., `https:/host/...`) when resolving relative `href`s; `http(s)` documents now resolve links with `urljoin`.
- **`rel="next"` Pagination Never Followed**: API mode now follows `next` links in `items`/`collections` responses and on regular nodes, with a per-endpoint page cap and `visited` dedup, instead of silently validating page 1 only.
- **Duplicate Results Across API Pages**: items appearing on multiple pages of an items endpoint are now validated once, deduplicated by collection-scoped item id.
- **Non-Object Linked Resources**: a linked resource that parses to a non-object JSON value (array/scalar) now produces a clear failure result instead of a mislabeled "Failed to load" error.
- **`loaded_objects` Root Key Mismatch**: `run_recursive()` and `run_api()` now also index the root document under the result path (absolute for local files), so `loaded_objects[result["path"]]` resolves for the root as well as children.

## [v4.6.4] - 2026-11-26

### Fixed

- **Recursive Validation Aborts on Invalid Items**: `recursive_validator` no longer aborts the whole walk when a linked `item` fails validation. Item failures are now recorded per-item with the same structured error shape used for `child` links, and remaining links are still validated.
- **Item Validity Ignored in Recursive Result**: recursive validation now folds `item` link results into the overall `valid` outcome alongside `child` results, so an invalid linked item correctly fails the run.

## [v4.6.3] - 2026-11-25

### Changed

- **PyPI Rename Alias**: Releases now also publish a `stac-validator` stub distribution that depends on `stac-valid`, so `pip install stac-validator` installs the renamed package automatically.

## [v4.6.2] - 2026-11-25

### Fixed

- **Concurrent Validator Compilation**: `get_validator()` now builds each (type, version, extensions) key once. Concurrent callers for the same uncached key wait for that build and share its validator or its error, instead of each recompiling it, which stalled cold multi-threaded servers.

## [v4.6.1] - 2026-09-04

### Fixed

- **Multi-Extension Composition Errors**: Fixed false-positive validation errors when multiple extensions are composed together by unconditionally stripping `unevaluatedProperties: false` from extension schemas. Modern STAC extensions (e.g., `projection/v2.0.0`, `eo/v2.0.0`) use Draft 2020-12 `unevaluatedProperties: false` which causes sibling extension fields to be incorrectly flagged as unevaluated when multiple extensions are active.
- **Branch Unroller for allOf-Nested oneOf**: Enhanced `compile_unrolled_schema()` to detect and unroll `oneOf`/`anyOf` branches nested inside `allOf` arrays (e.g., Projection v2.0.0 schema structure), preventing generic "must be valid exactly by one definition (0 matches found)" errors.
- **Branch Validator Fallback**: Updated extension validation logic to use branch validator when primary validator fails, allowing accurate error reporting for composition-related failures while accepting valid items that pass branch validation.

## [v4.6.0] - 2026-09-03

### Added

- **Multi-Error Pass**: Accumulated error reporting now captures and reports all validation failures across all active extensions on a single item in one pass.
- **RFC 6901 JSON Pointers**: Added JSON Pointer path translation (`parse_json_pointer()`) to format field failures into standard JSON paths (e.g., `$.properties.eo:cloud_cover`).
- **Resilient Extension Compilation**: Introduced multi-tier schema patching to compile 100% of community extension schemas (including `file/v2.1.0`, `product/v1.0.0`, and `storage/v2.0.0`) without requiring compiler skips.

### Changed

- **Clean Error Attribution**: Refactored error formatting to explicitly cite the failing schema source and field location (e.g., `[Extension: eo/v2.0.0] Field '$.properties.eo:cloud_cover': must be number`).
- **Composite Schema Unrolling**: Pre-compiles `oneOf`/`anyOf` subschema branches independently to preserve C-speed execution while surfacing exact field failures.

### Fixed

- **Swallowed Error Paths**: Fixed generic `$` root errors caused by `fastjsonschema`'s internal branch handling in composite extension schemas.
- **Single-Error Short-Circuiting**: Fixed batch execution halting on the first field failure per item. [#308](https://github.com/stac-utils/stac-validator/pull/308)

## [v4.5.2] - 2026-08-05

### Fixed

- Fixed timeout issue when validating STAC Collections with many extensions by implementing three-tier base schema compilation strategy: standard patching → aggressive patching → cached jsonschema fallback with proper RefResolver. [#307](https://github.com/stac-utils/stac-validator/pull/307)

## [v4.5.1] - 2026-07-30

### Changed

- rebuilt the fastjsonschema compilation pipeline with in-memory schema patching to flawlessly compile complex extensions (e.g., file, storage) at ~1ms speeds, bypassing upstream compiler bugs. 

### Added 

- Added standard Python logging to expose cache and network events to FastAPI backend integrations.

## [v4.5.0] - 2026-07-30

### Added

- Added an opt-in `validate_geometry` flag to `FastValidator`. When enabled, it performs pure-Python spatial checks to ensure coordinates fall within global WGS84 bounds and detects improper antimeridian crossings in Polygons/MultiPolygons.
- Added a strict 5000-vertex limit to the new geometry validation rings. This acts as a safeguard to prevent CPU exhaustion or thread lockups when processing excessively complex coastal or generated polygons.
- Added pure-Python checks to `FastValidator` that ensure an item's `start_datetime` is never strictly after its `end_datetime`. [#304](https://github.com/stac-utils/stac-validator/pull/304)

### Changed

- Completely refactored the fallback logic in `fast_validator` to remove the heavy `python-jsonschema` dependency block. If the dynamic `allOf` schema compiler fails (often caused by internal reference collisions in the `storage` or `file` extensions), the validator now gracefully compiles the base schema and compatible extensions individually, cleanly skipping incompatible extensions to maintain blazing-fast API ingestion speeds. [#304](https://github.com/stac-utils/stac-validator/pull/304)

### Fixed

- Fixed a fatal `KeyError: 'definitions'` crash in `fast_validator` caused by complex STAC extensions attempting to resolve local `$ref` pointers (like `#/definitions/links`) against an empty synthetic root. [#304](https://github.com/stac-utils/stac-validator/pull/304)

## [v4.4.0] - 2026-05-11

### Added

- support for --recursive option for `fast` command to validate static STAC catalogs. [#294](https://github.com/stac-utils/stac-validator/pull/294)
- support for --api option for `fast` command to validate STAC API endpoints. [#294](https://github.com/stac-utils/stac-validator/pull/294)
- support for --limit option for `fast` command to cap the number of STAC objects validated. [#294](https://github.com/stac-utils/stac-validator/pull/294)
- Added `run_dict` method to `FastValidator` for direct in-memory dictionary validation without file/network loading. [#294](https://github.com/stac-utils/stac-validator/pull/294)


## [v4.3.0] - 2026-05-08

### Added

- **STAC-Valid API & Containerization:** Added a FastAPI-based server for high-speed remote validation, an optimized `uv`-based Dockerfile, and a GitHub Actions workflow for automatic image publication to GHCR. [#293](https://github.com/stac-utils/stac-validator/pull/293)

## [v4.2.2] - 2026-04-29

### Added

- Added message output for fast validator command [#292](https://github.com/stac-utils/stac-validator/pull/292)

### Removed

- Deprecation warnings for `stac-validator` installation [#292](https://github.com/stac-utils/stac-validator/pull/292)

## [v4.2.1] - 2026-04-27

### Added

- Deprecation warning for `stac-validator` command, directing users to use `stac-valid` instead [#290](https://github.com/stac-utils/stac-validator/pull/290)

## [v4.2.0] - 2026-04-27

### Added

- **High-Speed Validation Engine:** Added new `stac-validator fast` command for ultra-high performance validation using `fastjsonschema`.
  - Up to 50x faster execution per object compared to standard `jsonschema` validation.
  - **Persistent Schema Caching:** Local disk-based schema cache in `local_schemas/.schemas` to support offline validation and eliminate network latency.
  - **Dynamic Multi-Level Caching:** Implements RAM -> Disk -> Network fetch hierarchy for JSON schemas.
  - **Robust Fallback:** Automated fallback to standard `jsonschema` for complex schemas that fail to compile under `fastjsonschema` (e.g., Item Assets extension).
  - **Intelligent Output:** New summary report including execution metrics (setup time vs. execution time) and consolidated error breakdowns.
  - Added `--verbose` (`-v`) and `--quiet` (`-q`) support to the `fast` command for configurable output density. [#276](https://github.com/stac-utils/stac-validator/pull/276)
- Added dependabot updates [#276](https://github.com/stac-utils/stac-validator/pull/276)

### Changed

- Renamed project in pyproject.toml from `stac-validator` to `stac-valid` [#276](https://github.com/stac-utils/stac-validator/pull/276)

## [v4.1.0] - 2026-04-01

### Added

- Added benchmark_validation.py script for comparing batch vs legacy validation performance [#274](https://github.com/stac-utils/stac-validator/pull/274)
- Added `--batch-size` option to `batch` command for configurable chunk processing (default: 2000) [#274](https://github.com/stac-utils/stac-validator/pull/274)

### Changed

- Implemented compiled validator caching using `@functools.lru_cache` to avoid recompiling JSON schemas [#274](https://github.com/stac-utils/stac-validator/pull/274)

- Implemented direct dictionary passing to worker processes via pickle instead of temp file I/O [#274](https://github.com/stac-utils/stac-validator/pull/274)

- Implemented pre-warming of schema cache before forking worker processes via Copy-on-Write [#274](https://github.com/stac-utils/stac-validator/pull/274)

- Allow both `--feature-collection` and `--item-collection` in `batch` and `validate` command interface [#274](https://github.com/stac-utils/stac-validator/pull/274)

- Updated batch command output format to match validate command, including all fields: version, path, schema, error_type, error_message, failed_schema, recommendation [#274](https://github.com/stac-utils/stac-validator/pull/274)

- Unified validator cache control with `--schema-cache-size` option to control both fetch/parse and compiled validator caching [#274](https://github.com/stac-utils/stac-validator/pull/274)

- Added input validation for `--batch-size` option (minimum value: 1) [#274](https://github.com/stac-utils/stac-validator/pull/274)

### Fixed

- Fixed batch command error grouping to work with new validation message format [#274](https://github.com/stac-utils/stac-validator/pull/274)

- Fixed validator cache to respect runtime `--schema-cache-size` changes via dynamic cache builder [#274](https://github.com/stac-utils/stac-validator/pull/274)

## [v4.0.1] - 2026-03-31

### Updated

- Added special message about collection link missing from STAC items [#272](https://github.com/stac-utils/stac-validator/pull/272)

### Fixed

- Fixed concurrency issue with using set schema size from core validator [#272](https://github.com/stac-utils/stac-validator/pull/272)

## [v4.0.0] - 2026-03-30

### Added

- **Batch Validation with Multiprocessing:** New `stac-validator batch` command for concurrent validation of multiple STAC files using all available CPU cores. Provides 10-100x performance improvement over single-threaded validation.
  - Auto-detection of available CPU cores with Docker/container awareness via `os.sched_getaffinity()`
  - Per-worker schema caching with LRU eviction for optimal memory usage (configurable via `--schema-cache-size`, default 16 schemas per worker)
  - Optional `--cores` flag for manual core specification (supports negative values to reserve cores for OS)
  - Optional `--feature-collection` flag to validate GeoJSON FeatureCollections by extracting and validating each feature individually
  - Optional `--schema-cache-size` flag to configure schema cache size per worker or disable caching entirely
  - Progress bar with `tqdm` (can be disabled with `--no-progress`)
  - JSON output with validation summary statistics

- **Python API for Batch Validation:** New functions in `stac_validator.batch_validator` module
  - `validate_concurrently()` - Validate files with multiprocessing
  - `validate_dicts()` - Validate list of STAC item dictionaries (handles temp files internally)
  - `get_optimal_worker_count()` - Auto-detect CPU cores with Docker awareness

- **Comprehensive Test Suite:** 16 new tests covering batch validation
  - 12 batch validator tests (worker count, concurrency, FeatureCollections, dict validation)
  - 4 CLI sys_exit tests (new subcommand structure)

- **Documentation:**
  - First-class README section on batch validation with architecture, usage, and examples
  - Batch Validation as top-level section in Table of Contents
  - Python API examples for `validate_concurrently()` and `validate_dicts()`

### Changed

- **CLI Structure:** Refactored CLI to use explicit subcommands for clarity
  - Old style: `stac-validator <file>` → New style: `stac-validator validate <file>`
  - New batch command: `stac-validator batch <files> [options]`
  - Updated all tests to use new subcommand structure
  - Updated help text to document both validate and batch commands

## [v3.11.0] - 2026-03-27

### Added 

- Added a new CLI option --schema-cache-size to control the in-memory schema cache size at runtime.
- Added support for setting schema cache size to 0 to disable schema caching for low-memory environments.

### Changed 

- Refactored schema caching to support runtime cache reconfiguration while preserving cache inspection and clearing behavior.
- Added test coverage for:
  - runtime schema cache size reconfiguration
  - zero-size cache behavior
  - negative cache size validation
  - CLI acceptance of --schema-cache-size


## [v3.10.2] - 2025-11-16

### Fixed
- Added validation for STAC version format to provide clear error messages when stac_version field is missing, empty, or incorrectly formatted (e.g., "1.1" instead of "1.1.0"). [#268](https://github.com/stac-utils/stac-validator/pull/268)

### Changed
- Migrated from `setup.py` to modern `pyproject.toml` packaging (PEP 621), removing legacy `requirements-dev.txt` file. [#268](https://github.com/stac-utils/stac-validator/pull/268)

## [v3.10.1] - 2025-07-26

### Fixed
- Reverted path cleaning changes that removed `./` prefix from relative paths, which was causing compatibility issues with tools like stac-check. The validator now correctly preserves the `./` prefix for relative paths in the current directory. [#266](https://github.com/stac-utils/stac-validator/pull/266)

## [v3.10.0] - 2025-07-20

### Added
- Added detailed recursive validation summary showing validation counts by STAC object type (Catalog, Collection, etc.) [#265](https://github.com/stac-utils/stac-validator/pull/265)
- Added validation duration timing that shows total processing time in a human-readable format [#265](https://github.com/stac-utils/stac-validator/pull/265)
- Added support for pydantic validation in recursive mode with proper schema reporting [#265](https://github.com/stac-utils/stac-validator/pull/265)

### Changed
- Standardized summary output formatting across all validation modes for consistency [#265](https://github.com/stac-utils/stac-validator/pull/265)

## [v3.9.3] - 2025-06-28

### Changed
- Improved path resolution in recursive validation to handle relative paths more reliably, especially in GitHub repository structures [#264](https://github.com/stac-utils/stac-validator/pull/264)

### Fixed
- Fixed issue where validator would get confused by repository structure when validating catalogs with relative paths [#264](https://github.com/stac-utils/stac-validator/pull/264)
- Cleaned up path output by removing unnecessary `./` components from displayed paths [#264](https://github.com/stac-utils/stac-validator/pull/264)

### Removed

## [v3.9.2] - 2025-06-18

### Fixed
- Fixed missing item id in the url path with --item-collection output [#263](https://github.com/stac-utils/stac-validator/pull/263)

## [v3.9.1] - 2025-06-13

### Added
- `failed_schema` field to error messages for easier error handling [#260](https://github.com/stac-utils/stac-validator/pull/260)
- `recommendation` field to --verbose mode [#260](https://github.com/stac-utils/stac-validator/pull/260)

## [v3.9.0] - 2025-06-13

### Added
- Added separate `recommendation` field in error messages when running in non-verbose mode [#257](https://github.com/stac-utils/stac-validator/pull/257)
- Verbose error messages for JSONSchemaValidationErrors [#257](https://github.com/stac-utils/stac-validator/pull/257)

### Changed
- Changed --verbose for recursive mode to --trace-recursive to make way for more comprehensive error messaging [#257](https://github.com/stac-utils/stac-validator/pull/257)

## [v3.8.1] - 2025-06-04

### Fixed
- Fixed the pydantic extra dependency in setup.py to properly install stac-pydantic when using `pip install stac-validator[pydantic]` [#254](https://github.com/stac-utils/stac-validator/pull/254)

## [v3.8.0] - 2025-06-03

### Added

- Added `--schema-config` option to specify a YAML or JSON configuration file that maps remote schema URLs to local file paths, making it easier to validate against multiple local schemas, allowing offline validation and improved performance [#253](https://github.com/stac-utils/stac-validator/pull/253)

## [v3.7.0] - 2025-05-30

### Added

- Added a comprehensive Table of Contents to README.md [#247](https://github.com/stac-utils/stac-validator/pull/247)
- Added Sponsors and Supporters section to README.md with organizational logos and acknowledgments [#247](https://github.com/stac-utils/stac-validator/pull/247)
- Added `--pydantic` option for validating STAC objects using stac-pydantic models, providing enhanced type checking and validation [#249](https://github.com/stac-utils/stac-validator/pull/249)
- Added optional dependency for stac-pydantic that can be installed with `pip install stac-validator[pydantic]` [#249](https://github.com/stac-utils/stac-validator/pull/249)
- Added GitHub Actions workflow for automatically building and deploying documentation to GitHub Pages [#250](https://github.com/stac-utils/stac-validator/pull/250)

### Changed

- Reformatted and restructured the README.md for improved readability and organization [#247](https://github.com/stac-utils/stac-validator/pull/247)
- Migrated documentation from Read the Docs to GitHub Pages for better integration with the repository [#250](https://github.com/stac-utils/stac-validator/pull/250)
- Updated documentation system to use Sphinx with MyST parser for improved Markdown support [#250](https://github.com/stac-utils/stac-validator/pull/250)
- Enhanced documentation to include content directly from README.md for consistency [#250](https://github.com/stac-utils/stac-validator/pull/250)

## [v3.6.0] - 2025-03-25

### Added

- If a validation error occurs in recursive mode only show the invalid items unless verbose mode is on. [#243](https://github.com/stac-utils/stac-validator/pull/243)
- Added ability to validate extensions of Collections [#243](https://github.com/stac-utils/stac-validator/pull/243)
- Improve error reporting through use of [best_match](https://python-jsonschema.readthedocs.io/en/stable/errors/#best-match-and-relevance) [#243](https://github.com/stac-utils/stac-validator/pull/243)
- Add `schema-map` option similar to [stac-node-validator SchemaMap](https://github.com/stac-utils/stac-node-validator?tab=readme-ov-file#usage) to allow validation against local copies of schemas. [#243](https://github.com/stac-utils/stac-validator/pull/243)

## [v3.5.0] - 2025-01-10

### Added

- Added publish.yml to automatically publish new releases to PyPI [#236](https://github.com/stac-utils/stac-validator/pull/236)
- Configure whether to open URLs when validating assets [#238](https://github.com/stac-utils/stac-validator/pull/238)
- Allow to provide HTTP headers [#239](https://github.com/stac-utils/stac-validator/pull/239)

### Changed

- Switched to the referencing library for dynamic JSON schema validation and reference resolution [#241](https://github.com/stac-utils/stac-validator/pull/241)

## [v3.4.0] - 2024-10-08

### Added

- Added ability to validate response from a /collections endpoint [#220](https://github.com/stac-utils/stac-validator/issues/220)
- Added mypy to pre-commit config ([#229](https://github.com/stac-utils/stac-validator/pull/224))
- Support for stac spec version 1.1.0 [#235](https://github.com/stac-utils/stac-validator/pull/235)

## [v3.3.2] - 2023-11-17

### Added

- Docstrings ([#224](https://github.com/stac-utils/stac-validator/pull/224))

### Changed

- Development dependencies removed from runtime dependency list
  ([#228](https://github.com/stac-utils/stac-check/pull/109))
- Remove jsonschema RefResolver ([#228](https://github.com/stac-utils/stac-check/pull/109)

## [v3.3.1] - 2022-12-16

### Fixed

- Moved --verbose messaging for --recursive as --verbose was printing out the wrong messages https://github.com/stac-utils/stac-validator/pull/222

## [v3.3.0] - 2022-11-28

### Added

- Added --item-collection to validate local and remote item collections https://github.com/stac-utils/stac-validator/pull/219
- Added --pages to validate additional items retrieved via pagination links https://github.com/stac-utils/stac-validator/pull/219

## [v3.2.0] - 2022-09-20

### Added

- Added ability to check local schemas in item extensions https://github.com/stac-utils/stac-validator/pull/215
- Added an example on validating a dictionary https://github.com/stac-utils/stac-validator/pull/215

### Changed

- Changed 'ValidationError' error type to 'JSONSchemaValidationError' https://github.com/stac-utils/stac-validator/pull/213

## [v3.1.0] - 2022-04-28

### Added

- Added update stac version message to cli output https://github.com/stac-utils/stac-validator/pull/211

### Fixed

- Reordered exception handlers to avoid unreachable code https://github.com/stac-utils/stac-validator/pull/203/
- Details about invalid items are shown in the message when in recursive mode https://github.com/stac-utils/stac-validator/pull/202/
- Dockerfile - change cli command from stac_validator to stac-validator https://github.com/stac-utils/stac-validator/pull/201/
- Items with no assets key can still be valid https://github.com/stac-utils/stac-validator/pull/206
- Top-level `is_valid` flag for recursive JSONSchema exceptions https://github.com/stac-utils/stac-validator/pull/208

### Removed

- Stac-check linting as it creates a circular dependency https://github.com/stac-utils/stac-validator/pull/209
- Remove v0.7.0 test data and v0.7.0 local tests https://github.com/stac-utils/stac-validator/pull/210
- Removed pystac from dependencies https://github.com/stac-utils/stac-validator/pull/210

## [v3.0.0] - 2022-03-11

### Added

- A note about full recursion to the `--max-depth` help text

### Fixed

- Item messages are now included even if `max_depth is None`
- Exit with non-zero code when validation fails

### Removed

- References to Python 3.6

## [v2.5.0] - 2022-03-10

### Changed

- Split the `--recursive` option into a `--recursive` flag and a `--max-depth` option
- Renamed the entry point from `stac_validator` to `stac-validator`

## [v2.4.3] - 2022-03-10

### Changed

- Add schema caching

## [v2.4.2] - 2022-03-02

### Changed

- Loosen pystac version dependency

## [v2.4.1] - 2022-03-02

### Changed

- Loosen stac-check version dependency

## [v2.4.0] - 2022-02-02

### Added

- Linting option in cli to display stac-check generated information

## [v2.3.0] - 2021-08-31 - 2021-11-28

### Added

- Added --links option to validate links on format and a valid response
- Added --assets option to validate assets on format and and a valid response
- Added test_links.py
- Added v1.0.0 STAC examples from radiant earth github
- Added v1.0.0 examples to tests

### Changed

- Upgraded pystac to 1.1.0 from 0.5.6
- Moved tests for cli options out of test_stac_validator into individual files
- Moved utilities to utilities.py
- Moved backend to validate.py

## [v2.2.0] - 2021-05-25

### Added

- Added Support for STAC 1.0.0
- Added more tests for STAC 1.0.0-rc.4
- Option to pass stac dictionary into validator in python with new stac_dict method

### Changed

- Moved std out to cli so that it doesn't display in pure python applications
- Added Pypi badges to readme

## [v2.1.0] - 2021-05-06

### Added

- Added more tests for STAC 1.0.0-rc.3
- Added basic support for rc.4
- Add system exit code to CLI. see #144

### Changed

- Modified how Lambda CDK is built

## [v2.0.0] - 2021-04-28

### Added

- Stac versions from 0.8.0 --> 1.0.0-rc.3 are now supported.
- Version is detected automatically.
- Default validation attempts to validate a core Stac object as well as any extensions.
- Recursion which was previously handled by Pystac is now done natively with both a depth option to limit the time it takes to validate and a verbose option to display output as individual objects are being validated one by one.
- Added AWS CDK deployment example.
- Added FastAPI routing to CDK deployment.

### Changed

- Pystac is now only being used to identify stac objects. Jsonschema is being used for all other validation.
- The cli library was changed from Docopt to Click.
- Custom validation was updated to allow for local schemas.

### Removed

- The force, legacy, version, and update methods were removed.
- stac versions where a `stac_version` field is not present are
  no longer supported.

## [v1.0.1] - 2020-09-01

### Added

- The ability (--update) to update a STAC object. This is based on migrate from pystac. It doesn't always work. Frequently it does. Presently it tries to update to version 1.0.0-beta.2
- A function to display what has changed via --update. This is represented in the logs as diff.
- A --force option. This updates the stac_version to v0.9.0 and adds an id field as older STAC versions seem to be missing this sometimes. This seems to be especially effective with objects as old as 0.6.0 and 0.6.1
- An option (--version) to specify and set a specific version to validate against.
- The --extension option. This uses pystac validation to validate against various extension schemas.
- The ExtensionError, as inputing a bad value for extension caused validation in pystac to be bypassed.
- The VersionError, as inputing a bad value for version was causing validation in pystac to be bypassed as well.
- The --recursive option. This uses validate_all from pystac to recursively search the links from a catalog or collection.
- The ability (--core) to validate against the core only. This is provided by pystac.
- (--legacy). This validates agains schemas from v0.4.0 to v1.0.0-beta.1 Legacy must be accompanied by --version.
- valid_versions for --legacy are: 'v0.4.0', 'v0.4.1', 'v0.5.0', 'v0.5.1', 'v0.5.2', 'v0.6.0', 'v0.6.0-rc1',
  'v0.6.0-rc2', 'v0.6.1', 'v0.6.2', 'v0.7.0', 'v0.8.0', 'v0.8.0-rc1', 'v0.8.1', 'v0.9.0',
  'v0.9.0-rc1', 'v0.9.0-rc2', and 'v1.0.0-beta.1'
- (--custom). Validate against a custom schema
- Tests to explore new functionality.

### Changed

- Updated core validation to use validation from pystac instead of jsonchema.
- With the newest version - 1.0.0-beta.2 - items will run through jsonchema validation before the PySTAC validation. The reason for this is that jsonschema will give more informative error messages. This should be addressed better in the future. This is not the case with the --recursive option as time can be a concern here with larger collections.
- Logging. Various additions were made here depending on the options selected. This was done to help assist people to update their STAC collections.

[Unreleased]: https://github.com/sparkgeo/stac-validator/compare/v4.9.1..main
[v4.9.1]: https://github.com/sparkgeo/stac-validator/compare/v4.9.0..v4.9.1
[v4.9.0]: https://github.com/sparkgeo/stac-validator/compare/v4.8.0..v4.9.0
[v4.8.0]: https://github.com/sparkgeo/stac-validator/compare/v4.7.1..v4.8.0
[v4.7.1]: https://github.com/sparkgeo/stac-validator/compare/v4.7.0..v4.7.1
[v4.7.0]: https://github.com/sparkgeo/stac-validator/compare/v4.6.4..v4.7.0
[v4.6.4]: https://github.com/sparkgeo/stac-validator/compare/v4.6.3..v4.6.4
[v4.6.3]: https://github.com/sparkgeo/stac-validator/compare/v4.6.2..v4.6.3
[v4.6.2]: https://github.com/sparkgeo/stac-validator/compare/v4.6.1..v4.6.2
[v4.6.1]: https://github.com/sparkgeo/stac-validator/compare/v4.6.0..v4.6.1
[v4.6.0]: https://github.com/sparkgeo/stac-validator/compare/v4.5.2..v4.6.0
[v4.5.2]: https://github.com/sparkgeo/stac-validator/compare/v4.5.1..v4.5.2
[v4.5.1]: https://github.com/sparkgeo/stac-validator/compare/v4.5.0..v4.5.1
[v4.5.0]: https://github.com/sparkgeo/stac-validator/compare/v4.4.0..v4.5.0
[v4.4.0]: https://github.com/sparkgeo/stac-validator/compare/v4.3.0..v4.4.0
[v4.3.0]: https://github.com/sparkgeo/stac-validator/compare/v4.2.2..v4.3.0
[v4.2.2]: https://github.com/sparkgeo/stac-validator/compare/v4.2.1..v4.2.2
[v4.2.1]: https://github.com/sparkgeo/stac-validator/compare/v4.2.0..v4.2.1
[v4.2.0]: https://github.com/sparkgeo/stac-validator/compare/v4.1.0..v4.2.0
[v4.1.0]: https://github.com/sparkgeo/stac-validator/compare/v4.0.1..v4.1.0
[v4.0.1]: https://github.com/sparkgeo/stac-validator/compare/v4.0.0..v4.0.1
[v4.0.0]: https://github.com/sparkgeo/stac-validator/compare/v3.11.0..v4.0.0
[v3.11.0]: https://github.com/sparkgeo/stac-validator/compare/v3.10.2..v3.11.0
[v3.10.2]: https://github.com/sparkgeo/stac-validator/compare/v3.10.1..v3.10.2
[v3.10.1]: https://github.com/sparkgeo/stac-validator/compare/v3.10.0..v3.10.1
[v3.10.0]: https://github.com/sparkgeo/stac-validator/compare/v3.9.3..v3.10.0
[v3.9.3]: https://github.com/sparkgeo/stac-validator/compare/v3.9.2..v3.9.3
[v3.9.2]: https://github.com/sparkgeo/stac-validator/compare/v3.9.1..v3.9.2
[v3.9.1]: https://github.com/sparkgeo/stac-validator/compare/v3.9.0..v3.9.1
[v3.9.0]: https://github.com/sparkgeo/stac-validator/compare/v3.8.1..v3.9.0
[v3.8.1]: https://github.com/sparkgeo/stac-validator/compare/v3.8.0..v3.8.1
[v3.8.0]: https://github.com/sparkgeo/stac-validator/compare/v3.7.0..v3.8.0
[v3.7.0]: https://github.com/sparkgeo/stac-validator/compare/v3.6.0..v3.7.0
[v3.6.0]: https://github.com/sparkgeo/stac-validator/compare/v3.5.0..v3.6.0
[v3.5.0]: https://github.com/sparkgeo/stac-validator/compare/v3.4.0..v3.5.0
[v3.4.0]: https://github.com/sparkgeo/stac-validator/compare/v3.3.2..v3.4.0
[v3.3.2]: https://github.com/sparkgeo/stac-validator/compare/v3.3.1..v3.3.2
[v3.3.1]: https://github.com/sparkgeo/stac-validator/compare/v3.3.0..v3.3.1
[v3.3.0]: https://github.com/sparkgeo/stac-validator/compare/v3.2.0..v3.3.0
[v3.2.0]: https://github.com/sparkgeo/stac-validator/compare/v3.1.0..v3.2.0
[v3.1.0]: https://github.com/sparkgeo/stac-validator/compare/v3.0.0..v3.1.0
[v3.0.0]: https://github.com/sparkgeo/stac-validator/compare/v2.5.0..v3.0.0
[v2.5.0]: https://github.com/sparkgeo/stac-validator/compare/v2.4.3..v2.5.0
[v2.4.3]: https://github.com/sparkgeo/stac-validator/compare/v2.3.0..v2.4.0
[v2.4.2]: https://github.com/sparkgeo/stac-validator/compare/v2.4.1..v2.4.2
[v2.4.1]: https://github.com/sparkgeo/stac-validator/compare/v2.4.0..v2.4.1
[v2.4.0]: https://github.com/sparkgeo/stac-validator/compare/v2.3.0..v2.4.0
[v2.3.0]: https://github.com/sparkgeo/stac-validator/compare/v2.2.0..v2.3.0
[v2.2.0]: https://github.com/sparkgeo/stac-validator/compare/v2.1.0..v2.2.0
[v2.1.0]: https://github.com/sparkgeo/stac-validator/compare/v2.0.0..v2.1.0
[v2.0.0]: https://github.com/sparkgeo/stac-validator/compare/v1.0.1..v2.0.0
[v1.0.1]: https://github.com/sparkgeo/stac-validator/compare/v0.5.0..v1.0.1
[v0.5.0]: https://github.com/sparkgeo/stac-validator/compare/v0.1.3..v0.5.0
[v0.1.3]: https://github.com/sparkgeo/stac-validator/compare/v0.1.1..v0.1.3
[v0.1.1]: https://github.com/sparkgeo/stac-validator/compare/v0.1.0..v0.1.1
[v0.1.0]: https://github.com/sparkgeo/stac-validator/releases/tag/v0.1.0
