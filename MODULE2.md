# Module 2 - Environmental Intelligence and Satellite Data Processing

## Indicator status

| Indicator | Status | Unit / temporal coverage | Data source |
|---|---|---|---|
| Sentinel-2 NDVI | Implemented for available B4/B8 composites | Unitless -1 to 1; monthly composite | Sentinel-2 L2A |
| CHIRPS rainfall | Implemented monthly/period zonal statistics | mm; calendar month or period | CHIRPS daily |
| JRC surface water | Implemented historical occurrence and change | percent, km2; 1984-2021 | JRC GSW v1.4 |
| Rainfall anomaly | API calculation only; no climatology generated | mm and percent; real baseline required | CHIRPS plus climatology |
| Land Surface Temperature | Planned/not acquired | K or deg C; product-dependent | MODIS or Landsat |
| Land Use/Land Cover | Planned/not acquired | class/km2; product-dependent | Licensed classification source |
| Vegetation-loss detection | Planned; requires comparable periods | NDVI change/class | Sentinel-2 |
| Water-body change | Implemented for two real occurrence rasters | gain/loss area in km2 | JRC GSW |
| Air quality | Planned/not acquired | ug/m3 or AQI; source-dependent | CPCB/Sentinel-5P only when licensed |

No fake satellite statistics are generated. Missing datasets remain missing.
Zero is only used for a calculated pixel count or a real measured period total.

## Existing Phase A improvements

Sentinel-2 processing now:

- Validates red and NIR positive finite values.
- Rejects nodata and non-finite pixels.
- Applies QA60 cloud/cirrus masking.
- Applies SCL classes for cloud shadow, cloud, cirrus, and snow/ice.
- Computes `NDVI = (B8-B4)/(B8+B4)`.
- Returns valid pixel count with the mean NDVI.

Google Earth Engine acquisition applies the QA60 and SCL masks before building
the median monthly composite.

CHIRPS processing:

- Uses zonal mean of a monthly-total raster.
- Rejects missing rasters instead of converting them to zero.
- Supports period totals and period mean from explicit monthly rasters.
- Supports anomaly calculation only with caller-supplied current and climatology
  values.

JRC processing:

- Uses occurrence threshold >= 50 percent by default.
- Uses projected pixel area or a 30 m fallback.
- Compares two valid rasters for gain, loss, unchanged water, and net change.
- Never compares rasters with different temporal coverage as if they were the
  same observation period.

## Temporal and provenance metadata

Every catalog record stores:

- Indicator and source.
- Acquisition date.
- Processing date.
- Spatial resolution.
- Temporal start/end.
- Methodology.
- Units.
- Raster path.
- SHA-256 duplicate fingerprint.
- Raster CRS, bounds, dimensions, nodata, and dtype.

The catalog is initialized with:

```bash
python -m app.initialize_environment_catalog
```

## Dataset engineering

[app/data_engineering.py](app/data_engineering.py) provides:

- SQLite dataset and job catalog.
- SHA-256 duplicate detection.
- Raster metadata and validation.
- Job enqueueing and attempt tracking.
- Completed/failed processing status.
- Rasterio Cloud Optimized GeoTIFF conversion hook.

COG conversion must be run as a background/offline task. It uses:

- Internal tiled layout.
- 512x512 blocks.
- DEFLATE compression.
- Raster overviews.

The existing pipeline is intentionally not synchronous inside API requests.
For national workloads, use a task queue such as Celery/RQ/Arq or Azure
Container Apps Jobs. Large district rasters should be clipped during background
processing and cached or exposed through COG/TiTiler.

## Raster API

| Endpoint | Purpose |
|---|---|
| `GET /api/v1/environmental/datasets` | Dataset catalog |
| `GET /api/v1/environmental/datasets/{dataset_id}` | Dataset provenance |
| `GET /api/v1/environmental/availability` | Real + not-acquired indicator availability |
| `GET /api/v1/environmental/raster-metadata?path=...` | Raster validation metadata |
| `GET /api/v1/environmental/statistics/rainfall-period` | Explicit monthly CHIRPS period statistics |
| `GET /api/v1/environmental/historical/rainfall-anomaly` | Current-vs-real-climatology anomaly |
| `GET /api/v1/environmental/historical/water` | Two-raster JRC water change |

Raster metadata paths are restricted to the repository `data/` directory.

## TiTiler and tile delivery evaluation

The existing PNG overlay endpoint is suitable for a single demo but downloads
the complete processed overlay into the API response. It should not be used for
national-scale interactive tiles.

Recommended production design:

1. Generate and validate Cloud Optimized GeoTIFFs in background jobs.
2. Put COGs in object storage.
3. Deploy TiTiler for `{z}/{x}/{y}` raster tiles, metadata, statistics, and
   Web Mercator reprojection.
4. Use `/raster-metadata` only for dataset metadata, not tile delivery.
5. Add authentication, caching, and signed storage URLs as needed.

## Phase B implementation boundary

Land Surface Temperature, LULC, vegetation-loss, and air quality are not
invented or represented as measured values. Their acquisition, licensing,
temporal coverage, units, and processing methodology must be reviewed and
added by data jobs before the APIs expose measured results.

## Practical exercises

1. Change QA60/SCL masks and verify the NDVI mean never includes cloud pixels.
2. Supply two JRC rasters and verify gain/loss pixel counts.
3. Supply three valid monthly CHIRPS rasters and compute a quarter total.
4. Add a real climatology raster and calculate an anomaly by district.
5. Register a duplicate raster and verify the SHA-256 duplicate check.
6. Generate a COG in a background job and serve it through TiTiler.

## Revision notes

- NDVI is unitless: values outside -1 to 1 are invalid.
- CHIRPS rainfall is in mm and a monthly mean is a depth, not a sum of pixels.
- JRC occurrence through 2021 is historical and is not a June 2026 observation.
- Missing and zero are different states.
- A new indicator is unavailable until real data and provenance exist.
