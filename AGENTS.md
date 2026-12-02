# AGENTS.md

## Overview & Runtime

This pipeline fetches SASE and CDN provider locations, writes GeoJSON to `output/<provider_name>.json`, and posts payloads to the `sasecloudmap` Worker API.

Run all Python commands through `uv` (`uv run ...`).

## Provider Scripts & Shared Utilities

`provider_data/utils/provider_discovery.py` discovers every non-underscore `.py` file in `provider_data/` except `run_all.py` and `__init__.py` (including scripts without a `_geojson` suffix, such as `catonetworks.py`).

Each provider script must keep this contract:

- Assign a literal string `provider_name` (parsed via AST by `provider_discovery.py`; cannot start with `_`, and may differ from the script stem, e.g., `cisco_umbrella_geojson.py` -> `cisco`, `fortinet_geojson.py` -> `fortisase`).
- Define `friendly_name` (non-empty string) and `app_type` (list of site keys: `"sase"`, `"cdn"`, or both).
- Support CLI flags `--refresh` (fetch source and write `output/<provider_name>.json`), `--dev` (post local output to `DEV_HOSTNAME`), and `--prod` (copy current dev API data to `PROD_HOSTNAME`).

Use the shared utilities in `provider_data/utils/` instead of hand-rolling I/O or networking:

- `output.py` (`write_geojson_output`): required for atomic writes and empty-output rejection. Keep empty-output checks intact in both `output.py` and `post_data.py`.
- `post_data.py` (`write_and_post`): posts `{friendlyName, appType, data}` to dev/prod Worker endpoints.
- `base.py` (`convert_to_geojson`, `location_from_nominatim_result`): converts `[lat, lon]` input records to GeoJSON `[lon, lat]` points and forwards optional `countryCode` and `siteCode`. Caveat: `fortinet_geojson.py` defines its own `convert_to_geojson` whose input is already `[lon, lat]`.
- `http_config.py` (`**http_request_kwargs()`): pass on all `httpx` requests so local corporate CA env vars work.
- `geocoding.py` (`nominatim_get`): use for all Nominatim requests (sets required `User-Agent` and retries CI proxy `403` allowlist races); keep `time.sleep(1)` between calls.
- `city_locations.py` (`geocode_city`): offline GeoNames city/state resolution for published CDN city lists; fails loudly on unresolvable labels.
- `browser_rendering.py` (`extract_markdown`, `extract_json`): Cloudflare Browser Rendering wrapper for JS-rendered docs.

Import hygiene: prefer `provider_data.utils.*` imports in new code (older scripts using `utils.*` depend on `provider_data/` being on `sys.path`, which scraper tests handle via `import_provider_module`). Call `load_dotenv()` inside functions, never at module import time.

## GeoJSON & Cross-App Contract

Generated output must be a non-empty GeoJSON `FeatureCollection` of `Point` features in `[longitude, latitude]` order and stay backward-compatible with cached KV data during rollouts.

Feature properties:

- `city` (required): human-readable display label (fall back to site code only when source city is blank).
- `countryCode` (optional): uppercase ISO-2 code used as a safety guard for 50 km coordinate clustering in `../sasecloudmap/src/tableData.js`.
- `siteCode` (optional): provider site/POP/IATA code; required on Cloudflare for route lookup in `../sasecloudmap/src/connectionRoute.js`.

Match locations deterministically by coordinates and `countryCode` in the frontend; avoid LLM normalization, broad alias tables, or fuzzy string matching as the primary key.

When changing GeoJSON properties, `app_type`, or Worker POST payloads, inspect `../sasecloudmap/src/index.ts`, `../sasecloudmap/src/connectionRoute.js`, and `../sasecloudmap/src/tableData.js`, and update tests in both apps.

## Workflows & Snapshots

- `.github/workflows/update_dev_unified.yaml`: runs providers serially (`max-parallel: 1`, `shared-proxy-endpoint`), updates the Cloudflare Gateway proxy allowlist (`update_proxy_endpoint.py`), scopes `HTTPS_PROXY` only to `--refresh`, validates GeoJSON (`tests/test_geojson.py`) and R2 snapshot drift (`validate_snapshot.py`, 10% threshold), deploys eligible providers to dev, then runs `finalize_dev_update.py` to upload a new R2 snapshot (carrying forward prior data for blocked/failed providers) and update the dev sitemap.
- `.github/workflows/update_main.yaml`: manual workflow promoting dev data to prod without the proxy. Leave prod workflow behavior untouched unless explicitly asked.
- Update `tests/test_workflow_ci.py` whenever workflow steps, proxy scoping, or snapshot finalization change.

## Commands & Guardrails

```shell
uv sync --all-extras --dev
uv run provider_data/<script>.py --refresh
uv run provider_data/run_all.py --refresh --fail-on-any-failure
uv run pytest tests/ -q
uv run ruff check .
uv run ruff format --check .
```

- `run_all.py` runs `--refresh` single-threaded to respect geocoder throttling, accepts `--provider <stem_or_provider_name>`, deletes partial output on failed refresh, and exits `0` on partial failures unless `--fail-on-any-failure` or `--fail-fast` is passed.
- After a provider source or parser change, reproduce with the single provider script first, then run targeted tests and `uv run pytest tests/test_geojson.py -q` (which validates any `output/*.json` files on disk).
- Treat `output/` as generated artifacts; fix data issues in provider scripts or `provider_data/utils/` unless asked for a one-off local file.
- Run `--dev` only when the task requires updating staging; run `--prod` or live remote utilities (`generate_sitemap.py`, `upload_to_r2.py`, `update_proxy_endpoint.py`) only when explicitly requested.
- See `README.md` for corporate proxy CA env vars, Browser Rendering token/model defaults, and CDN location-source notes.
