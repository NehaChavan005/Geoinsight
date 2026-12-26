# GeoInsight Architecture

## Data flow

```mermaid
flowchart TD
    U[User: district id + month YYYY-MM]
    U --> R[API Router /api/v1/environment]

    R --> VAL[Validate district & month<br/>DistrictNotFoundError / InvalidMonthError]
    VAL --> CACHE{Cache hit?<br/>key: district+month}

    CACHE -->|yes| RES2[Return cached JSON<br/>cached: true]

    CACHE -->|no| ORCH[EnvironmentService<br/>orchestration]

    ORCH --> BND[BoundaryService<br/>get_district_boundary + get_district_geometry]

    ORCH --> ADAPTER

    subgraph ADAPTER ["processing_adapter.py — Member A integration seam"]
        NA_NDVI[call_ndvi]
        NA_RAIN[call_rainfall]
        NA_WAT[call_water]
    end

    ADAPTER --> MA
    subgraph MA ["Member A Processing Layer (app/processing/)"]
        MA_NDVI[calculate_ndvi]
        MA_RAIN[calculate_rainfall]
        MA_WAT[calculate_water]
        MA_LAY[load_layer_raster]
    end

    NA_NDVI -.->|ProcessingNotConnectedError| NULL[null + warning]
    NA_RAIN -.->|ProcessingNotConnectedError| NULL
    NA_WAT -.->|ProcessingNotConnectedError| NULL

    MA_NDVI --> RESULT[Assemble standardized response]
    MA_RAIN --> RESULT
    MA_WAT --> RESULT
    RESULT --> SETC[Store in cache — SQLite]
    SETC --> RES[Return JSON — cached: false]
    RES2 --> OUT[Web map + stats panel]
    RES --> OUT

    ORCH --> LYR[Layer service<br/>PNG rendering]
    MA_LAY -.->|ProcessingNotConnectedError| LERR[503 PROCESSING_NOT_CONNECTED]
    MA_LAY --> LYR
    LYR --> IMG[Leaflet ImageOverlay]

    RES --> INS[Insight service<br/>Ollama / template fallback]
    INS --> ICC[Insight card]
```

## Team boundary

| Member | Scope | Folder |
|--------|-------|--------|
| **Member A** | Geospatial processing, raster download, NDVI/rainfall/water algorithms | `app/processing/`, `data/` |
| **Member B** | API platform, services, caching, schemas, error handling | `app/main.py`, `app/api/`, `app/services/`, `app/cache/`, `app/models/`, `tests/` |

Member B never writes or modifies raster/geospatial code.  All processing
calls flow through `app/services/processing_adapter.py` → Member A's
functions in `app/processing/__init__.py`.

## Component responsibilities

| Component | Responsibility |
|-----------|----------------|
| `app/main.py` | FastAPI app factory, CORS, global exception handlers, route mounting |
| `app/config.py` | **Single source of truth** for the district registry, data paths and `RAINFALL_METRIC` |
| `app/exceptions.py` | Domain exceptions: `DistrictNotFoundError`, `DataNotFoundError`, `ProcessingNotConnectedError`, etc. |
| `app/models/schemas.py` | Pydantic v2 response contract (stable even with `null` indicators) |
| `app/api/v1/*` | Thin routers: validate input → delegate to service → return JSON. **No raster logic.** |
| `app/services/environment_service.py` | Orchestration: boundary + 3 indicators, partial-failure handling, cache |
| `app/services/processing_adapter.py` | **Single integration seam** between Member B and Member A |
| `app/services/*_service.py` | Per-dataset thin adapters: resolve boundary + paths → call adapter |
| `app/services/layer_service.py` | PNG rendering from arrays returned by Member A (no geospatial calc) |
| `app/processing/` | Member A: NDVI, rainfall, water algorithms, raster I/O |
| `app/cache/cache_manager.py` | SQLite cache keyed by `(district_id, month)` |

## Member A ↔ Member B contract

```
NDVI service  → processing_adapter.call_ndvi(boundary_geom, raster_dir)
                    → app.processing.calculate_ndvi(boundary_geom, raster_dir)

Rainfall svc  → processing_adapter.call_rainfall(boundary_geom, raster_dir)
                    → app.processing.calculate_rainfall(boundary_geom, raster_dir)

Water svc     → processing_adapter.call_water(boundary_geom, raster_dir, area)
                    → app.processing.calculate_water(boundary_geom, raster_dir, area)

Layer service → processing_adapter.load_layer(type, boundary_geom, raster_dir)
                    → app.processing.load_layer_raster(type, boundary_geom, raster_dir)
```

Until Member A wires the functions, the adapter raises
`ProcessingNotConnectedError` and every indicator returns `null` with a
warning — **no values are ever fabricated**.

## Generic district/month handling

- The district registry maps an id → `{display_name, state, boundary_path}`.
- Every service receives `district_id` and `month` as runtime parameters and
  resolves paths through the registry — no district-specific branches.
- Adding a district = one registry entry + boundary + dataset files.

## Missing-data / not-connected behavior

Each indicator is handled independently:

| Situation | `/environment` | `/layers` |
|-----------|----------------|-----------|
| Raster files missing | 200 + `null` + warning `DATA_NOT_FOUND` | 503 `DATA_NOT_FOUND` |
| Processing not connected | 200 + `null` + warning `PROCESSING_NOT_CONNECTED` | 503 `PROCESSING_NOT_CONNECTED` |
| Everything works | 200 with real computed values | 200 with PNG + bounds |

Request-level failures always use standardized errors (404 unknown district,
422 bad month, 422 invalid layer type).

## Deployment env vars

| Variable | Default | Purpose |
|----------|---------|---------|
| `GEOINSIGHT_DATA_DIR` | `./data` | Root data directory |
| `GEOINSIGHT_CACHE_DB` | `{DATA_DIR}/cache.sqlite3` | SQLite cache path |
| `GEOINSIGHT_CORS_ORIGINS` | (see README) | Extra CORS origins |
| `OLLAMA_URL` | `http://127.0.0.1:11434` | Ollama base URL |
| `OLLAMA_MODEL` | `llama3.2:3b` | Insight model |

## Example sequence

```
GET /api/v1/environment?district=kamrup&month=2026-06
  → validate kamrup in registry, month matches ^\d{4}-\d{2}$
  → cache miss
  → load boundary geometry
  → adapter.call_ndvi → ProcessingNotConnectedError → warning
  → adapter.call_rainfall → ProcessingNotConnectedError → warning
  → adapter.call_water → ProcessingNotConnectedError → warning
  → assemble JSON: vegetation=null, rainfall=null, surface_water=null
  → cache under ("kamrup", "2026-06"), return cached:false

GET /api/v1/environment?district=kamrup&month=2026-06
  → cache hit, return cached:true
```

## Module 1 administrative hierarchy

```mermaid
flowchart LR
    UI[Leaflet + React selector] --> API[FastAPI regions router]
    API --> STORE[regions.sqlite3]
    STORE --> COUNTRY[India / IND]
    STORE --> STATE[36 states and UTs]
    STORE --> DISTRICT[641 Census 2011 districts]
    STATE --> STATEBOUND[State GeoJSON]
    DISTRICT --> DISTBOUND[District GeoJSON]
    UI --> ENV[Existing environmental API]
    ENV --> COVERAGE[environmental_coverage flag]
    ENV --> RASTER[Configured raster data only]
```

Stable IDs:

- Country: `IND`
- State/UT: `IN-<ISO-style code>` such as `IN-AS`
- District: `IN-DIST-<Census 2011 code>`

The region store is independent of environmental availability. A district that
has no NDVI/rainfall/water raster remains selectable and returns a valid
geographical boundary. Existing `kamrup` and Assam functionality are preserved
through legacy aliases and the existing boundary file.

## Module 2 environmental ingestion and processing

```mermaid
flowchart LR
    ACQ[Scheduled acquisition: GEE/CHIRPS/JRC] --> VAL[Dataset validation]
    VAL --> DUP[SHA-256 duplicate detection]
    VAL --> PRE[Raster pre-processing and CRS checks]
    PRE --> CLIP[District raster clipping]
    CLIP --> STAT[NDVI/rainfall/water statistics]
    PRE --> COG[Background COG creation]
    COG --> TILES[TiTiler/raster tile service]
    STAT --> CAT[Dataset provenance and environment catalog]
    CAT --> API[Environmental/FastAPI endpoints]
    API --> UI[Leaflet overlays and dashboard]
```

National processing must run through jobs rather than normal API requests.
Missing rasters and partial processing failures remain partial response states;
they are never converted into measured zero values.

## Module 3 machine-learning boundary

```mermaid
flowchart LR
    DATA[Real Assam district JSON] --> PREP[Pandas/NumPy preparation]
    PREP --> ANOM[Isolation/robust anomaly models]
    PREP --> BASE[Mean/linear baselines]
    PREP --> RF[NumPy random forest]
    ANOM --> REG[Versioned model registry]
    BASE --> REG
    RF --> REG
    REG --> MLAPI[ML FastAPI routes]
    MLAPI --> DASH[Anomaly and model-performance dashboard]
```

The current machine-learning dataset is cross-sectional. Model metrics apply
only to the June 2026 district holdout. They are not environmental forecasts
and must not be presented as national production accuracy.

## Module 4 grounded assistant architecture

```mermaid
flowchart LR
    Q[User question] --> VAL[Input and injection validation]
    VAL --> TOOLS[Read-only environmental tools]
    TOOLS --> DB[Region and environment data]
    TOOLS --> ML[Versioned ML anomaly outputs]
    TOOLS --> DOCS[Lexical documentation RAG]
    DB --> CONTEXT[Validated tool context]
    ML --> CONTEXT
    DOCS --> CONTEXT
    CONTEXT --> LLM[Ollama structured generation]
    CONTEXT --> FALLBACK[Deterministic fallback]
    LLM --> OUTPUT[Validated grounded answer]
    FALLBACK --> OUTPUT
    OUTPUT --> UI[Chat history and source references]
```

Numerical statistics and ML outputs are retrieved directly from data/APIs.
RAG retrieves methodology and documentation only. Missing data is reported as
unavailable rather than estimated or converted to zero.
