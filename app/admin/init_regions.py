"""Initialize the administrative region database from Census 2011 boundaries.

Source: DataMeet India Maps
https://github.com/datameet/maps
License: MIT (repository level)
Dataset vintage: Census 2011 boundaries and codes.

Run:
    python app/admin/init_regions.py
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import geopandas as gpd
from shapely.geometry import mapping
from shapely.ops import unary_union

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
DOWNLOAD_DIR = DATA_DIR / "admin_download"
DB_PATH = DATA_DIR / "regions.sqlite3"
REGISTRY_PATH = DATA_DIR / "regions.json"

STATE_CODES = {
    "Andaman & Nicobar": ("AN", "UT"),
    "Andhra Pradesh": ("AP", "STATE"),
    "Arunachal Pradesh": ("AR", "STATE"),
    "Assam": ("AS", "STATE"),
    "Bihar": ("BR", "STATE"),
    "Chandigarh": ("CH", "UT"),
    "Chhattisgarh": ("CT", "STATE"),
    "Dadra and Nagar Haveli and Daman and Diu": ("DH", "UT"),
    "Delhi": ("DL", "UT"),
    "Goa": ("GA", "STATE"),
    "Gujarat": ("GJ", "STATE"),
    "Haryana": ("HR", "STATE"),
    "Himachal Pradesh": ("HP", "STATE"),
    "Jammu & Kashmir": ("JK", "UT"),
    "Jharkhand": ("JH", "STATE"),
    "Karnataka": ("KA", "STATE"),
    "Kerala": ("KL", "STATE"),
    "Ladakh": ("LA", "UT"),
    "Lakshadweep": ("LD", "UT"),
    "Madhya Pradesh": ("MP", "STATE"),
    "Maharashtra": ("MH", "STATE"),
    "Manipur": ("MN", "STATE"),
    "Meghalaya": ("ML", "STATE"),
    "Mizoram": ("MZ", "STATE"),
    "Nagaland": ("NL", "STATE"),
    "Odisha": ("OD", "STATE"),
    "Puducherry": ("PY", "UT"),
    "Punjab": ("PB", "STATE"),
    "Rajasthan": ("RJ", "STATE"),
    "Sikkim": ("SK", "STATE"),
    "Tamil Nadu": ("TN", "STATE"),
    "Telangana": ("TG", "STATE"),
    "Tripura": ("TR", "STATE"),
    "Uttar Pradesh": ("UP", "STATE"),
    "Uttarakhand": ("UK", "STATE"),
    "West Bengal": ("WB", "STATE"),
}

DISTRICT_STATE_ALIASES = {
    "Andaman & Nicobar Island": "Andaman & Nicobar",
    "Arunanchal Pradesh": "Arunachal Pradesh",
    "Dadara & Nagar Havelli": "Dadra and Nagar Haveli and Daman and Diu",
    "Daman & Diu": "Dadra and Nagar Haveli and Daman and Diu",
    "NCT of Delhi": "Delhi",
}

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS regions_country (
    id TEXT PRIMARY KEY,
    iso_code TEXT NOT NULL,
    name TEXT NOT NULL,
    geometry_json TEXT NOT NULL,
    source TEXT NOT NULL,
    dataset_version TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS regions_state (
    id TEXT PRIMARY KEY,
    country_id TEXT NOT NULL REFERENCES regions_country(id),
    iso_code TEXT,
    census_code TEXT,
    name TEXT NOT NULL,
    administrative_type TEXT NOT NULL,
    geometry_json TEXT,
    source TEXT NOT NULL,
    dataset_version TEXT NOT NULL,
    valid_geometry INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS regions_district (
    id TEXT PRIMARY KEY,
    country_id TEXT NOT NULL REFERENCES regions_country(id),
    state_id TEXT NOT NULL REFERENCES regions_state(id),
    census_code TEXT,
    name TEXT NOT NULL,
    normalized_name TEXT NOT NULL,
    geometry_json TEXT,
    source TEXT NOT NULL,
    dataset_version TEXT NOT NULL,
    valid_geometry INTEGER NOT NULL DEFAULT 1,
    environmental_coverage INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS regions_alias (
    alias TEXT PRIMARY KEY,
    region_type TEXT NOT NULL,
    region_id TEXT NOT NULL,
    source TEXT,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_district_state ON regions_district(state_id);
CREATE INDEX IF NOT EXISTS idx_district_normalized ON regions_district(normalized_name);
CREATE INDEX IF NOT EXISTS idx_alias_region ON regions_alias(region_type, region_id);
"""


def _slug(value: str) -> str:
    import re
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


def _district_id(census_code, state_code: str) -> str:
    code = str(census_code).strip()
    return f"IN-DIST-{code}" if code else f"IN-{state_code}-{_slug('district')}"


def main() -> None:
    states = gpd.read_file(DOWNLOAD_DIR / "Admin2.shp").to_crs("EPSG:4326")
    districts = gpd.read_file(DOWNLOAD_DIR / "2011_Dist.shp").to_crs("EPSG:4326")

    states["geometry"] = states.geometry.make_valid()
    districts["geometry"] = districts.geometry.make_valid()
    districts["ST_NM"] = districts["ST_NM"].replace(DISTRICT_STATE_ALIASES)

    if states["ST_NM"].duplicated().any():
        raise ValueError("Duplicate state names in Census 2011 boundary source")

    missing = set(districts["ST_NM"].dropna()) - set(STATE_CODES)
    if missing:
        raise ValueError(f"District source contains unmapped states: {sorted(missing)}")

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if DB_PATH.exists():
        DB_PATH.unlink()

    conn = sqlite3.connect(DB_PATH)
    conn.executescript(SCHEMA_SQL)
    now = "2026-12-26"

    country_geometry = json.loads(
        (DATA_DIR / "india.geojson").read_text(encoding="utf-8")
    )

    country = country_geometry
    if country.get("type") == "Feature":
        country = {
            "type": "Feature",
            "properties": {"name": "India"},
            "geometry": country["geometry"],
        }
    conn.execute(
        "INSERT INTO regions_country VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            "IND",
            "IN",
            "India",
            json.dumps(country),
            "DataMeet India Maps",
            "census-2011-datameet",
            now,
        ),
    )

    registry = {
        "country": {"id": "IND", "name": "India", "iso_code": "IN"},
        "states": [],
        "districts": [],
    }

    for state_row in states.itertuples(index=False):
        name = getattr(state_row, "ST_NM")
        code, administrative_type = STATE_CODES[name]
        state_id = f"IN-{code}"
        state_geometry = mapping(getattr(state_row, "geometry"))
        conn.execute(
            "INSERT INTO regions_state VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                state_id,
                "IND",
                code,
                str(getattr(state_row, "ST_NM", "")),
                name,
                administrative_type,
                json.dumps({"type": "Feature", "properties": {"name": name}, "geometry": state_geometry}),
                "DataMeet India Maps - Census 2011",
                "census-2011-datameet",
                1,
                now,
            ),
        )
        conn.execute(
            "INSERT OR REPLACE INTO regions_alias VALUES (?, ?, ?, ?, ?)",
            (_slug(name), "state", state_id, "normalized-name", now),
        )
        registry["states"].append(
            {
                "id": state_id,
                "iso_code": code,
                "name": name,
                "administrative_type": administrative_type,
                "district_count": int((districts["ST_NM"] == name).sum()),
            }
        )

    for district_row in districts.itertuples(index=False):
        name = getattr(district_row, "DISTRICT")
        state_name = getattr(district_row, "ST_NM")
        census_code = getattr(district_row, "censuscode")
        code, _ = STATE_CODES[state_name]
        state_id = f"IN-{code}"
        district_id = _district_id(census_code, code)
        normalized = _slug(name)
        geometry = getattr(district_row, "geometry")
        valid = bool(geometry.is_valid)
        feature = {"type": "Feature", "properties": {"district": name, "state": state_name}, "geometry": mapping(geometry)}

        conn.execute(
            "INSERT OR REPLACE INTO regions_district VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                district_id,
                "IND",
                state_id,
                str(census_code),
                name,
                normalized,
                json.dumps(feature),
                "DataMeet India Maps - Census 2011",
                "census-2011-datameet",
                int(valid),
                int(state_name == "Assam"),
                now,
            ),
        )
        conn.execute(
            "INSERT OR REPLACE INTO regions_alias VALUES (?, ?, ?, ?, ?)",
            (f"{normalized}-{_slug(state_name)}", "district", district_id, "normalized-name-state", now),
        )
        if state_name == "Assam" and name == "Kamrup":
            conn.execute(
                "INSERT OR REPLACE INTO regions_alias VALUES (?, ?, ?, ?, ?)",
                ("kamrup", "district", district_id, "legacy-id", now),
            )
        registry["districts"].append(
            {
                "id": district_id,
                "census_code": str(census_code),
                "name": name,
                "state_id": state_id,
                "state_name": state_name,
                "environmental_coverage": state_name == "Assam",
            }
        )

    conn.commit()
    conn.close()
    REGISTRY_PATH.write_text(json.dumps(registry, indent=2), encoding="utf-8")
    print(
        f"Created {DB_PATH}: {len(states)} states/UTs, "
        f"{len(districts)} districts"
    )


if __name__ == "__main__":
    main()
