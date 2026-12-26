# Module 1 — India-Wide Geospatial Intelligence

## Summary

Module 1 separates **geographical coverage** from **environmental data coverage**.
The registry currently exposes 36 Census 2011 state/UT records and 641 district
records. Only districts with configured environmental rasters are marked as
environmentally supported; in this project the live Assam/Kamrup setup remains
the existing environment pipeline.

## Stable hierarchy

```text
India (IND)
  └── State/UT (IN-AS, IN-DL, ...)
       └── District (IN-DIST-638, ...)
```

Stable IDs are stored in SQLite and are independent of display names. Names,
legacy IDs, and normalized aliases are also stored to disambiguate duplicate
district names and handle future renamed districts.

## Dataset source and license

Primary boundary source:

- DataMeet India Maps: <https://github.com/datameet/maps>
- Census 2011 district shapefile: `Districts/Census_2011/2011_Dist.*`
- State shapefile: `States/Admin2.*`
- Country simplified GeoJSON: `Country/india-land-simplified.geojson`

DataMeet publishes the repository under the MIT License. This only covers the
repository license; downstream use should separately verify source/derivative
requirements and should not present Census 2011 boundaries as a current official
administrative source. Dataset vintage is recorded as
`census-2011-datameet`.

Existing GeoBoundary/GeoInsight Assam and Kamrup assets remain authoritative for
the existing Assam/Kamrup workflow, while the national registry uses Census 2011
district associations for coverage and navigation.

## Database schema

The lightweight initial implementation uses `data/regions.sqlite3`.

- `regions_country`: country ID, ISO code, name, geometry, source, version.
- `regions_state`: state/UT ID, country ID, ISO code, census code, name,
  administrative type, geometry, source, version, validity.
- `regions_district`: district ID, country/state association, census code,
  name, normalized name, geometry, source, version, validity, environment flag.
- `regions_alias`: aliases for stable names and legacy IDs.

Initialize or rebuild the registry:

```bash
python app/admin/init_regions.py
```

The script makes a fresh database, repairs invalid source geometries with
`make_valid`, exports valid EPSG:4326 GeoJSON, and records the source and
dataset version.

## Spatial database evaluation

SQLite is appropriate for this repository-sized, read-heavy boundary registry
and keeps setup self-contained. It stores geometry as EPSG:4326 GeoJSON text.

For production scale, high-concurrency writes, spatial indexing, geometric
joins, proximity queries, or national aggregate pipelines, move to
**PostgreSQL/PostGIS**:

- `regions_country`, `regions_state`, `regions_district` remain the stable
  relational tables.
- Replace `geometry_json` with `geometry(Geometry,4326)` or
  `geography(Polygon,4326)`.
- Add GiST indexes and unique constraints on `(state_id, census_code)`.
- Maintain alias and revision tables for boundary changes.

## Updated architecture

```text
Leaflet frontend
  -> React API client
  -> FastAPI region routers
  -> administrative SQLite store
  -> GeoJSON Feature responses

Existing environment flow
  -> district/state resolver
  -> legacy Assam registry or regional district boundary
  -> geospatial service adapter
  -> environmental rasters
  -> SQLite environment cache
```

Geographical registry failures do not block environment endpoints. District
selection can be valid when the environmental rasters, processing month, or
data source are unavailable.

## Data quality and change handling

- Duplicate district names are disambiguated by state and stable census code.
- Renamed districts should be added as aliases and given a new versioned row
  rather than overwriting the old ID.
- Boundary revisions should create a new dataset version and supersession
  records.
- Invalid geometries are repaired during ingestion and flagged using
  `valid_geometry`.
- Census 2011 names and codes are not assumed to be current.

## Automated tests

Run:

```bash
python -m pytest -q
```

Coverage includes 36 state/UT records, 641 districts, Assam/Kamrup compatibility,
district-to-state relationships, duplicate names, missing IDs, pagination,
GeoJSON boundaries, and separation of geographical/environmental coverage.

## Practical assignments

1. Add a new state/district alias without changing its stable ID.
2. Add a new boundary dataset version and mark the old version superseded.
3. Filter the district endpoint by state and duplicate name.
4. Use `/states/{state_id}/boundary` and `/districts/{district_id}/boundary`
   to fit a Leaflet map.
5. Migrate `regions.sqlite3` geometry text to PostGIS and rerun the API tests.
