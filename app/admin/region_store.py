"""SQLite-backed administrative region store."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from app.config import DATA_DIR


DB_PATH = DATA_DIR / "regions.sqlite3"
DATASET_VERSION = "census-2011-datameet"


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def ensure_initialized() -> None:
    if not DB_PATH.exists():
        raise RuntimeError(
            "Administrative region database missing. "
            "Run: python app/admin/init_regions.py"
        )


def list_countries() -> list[dict]:
    ensure_initialized()
    with _connect() as conn:
        rows = conn.execute(
            "SELECT id, iso_code, name, source, dataset_version FROM regions_country "
            "ORDER BY name"
        ).fetchall()
    countries = [dict(row) for row in rows]
    with _connect() as conn:
        for country in countries:
            country["state_count"] = conn.execute(
                "SELECT COUNT(*) FROM regions_state WHERE country_id = ?", (country["id"],)
            ).fetchone()[0]
            country["district_count"] = conn.execute(
                "SELECT COUNT(*) FROM regions_district WHERE country_id = ?", (country["id"],)
            ).fetchone()[0]
            country["environmental_district_count"] = conn.execute(
                "SELECT COUNT(*) FROM regions_district WHERE country_id = ? AND environmental_coverage = 1",
                (country["id"],),
            ).fetchone()[0]
    return countries


def get_country_boundary(country_id: str) -> dict | None:
    ensure_initialized()
    with _connect() as conn:
        row = conn.execute(
            "SELECT geometry_json FROM regions_country WHERE id = ?", (country_id,)
        ).fetchone()
    return json.loads(row["geometry_json"]) if row and row["geometry_json"] else None


def list_states(query: str | None = None, limit: int = 100, offset: int = 0) -> dict:
    ensure_initialized()
    with _connect() as conn:
        params: list = []
        where = ""
        if query:
            where = "WHERE LOWER(name) LIKE ?"
            params.append(f"%{query.lower()}%")
        total = conn.execute(
            f"SELECT COUNT(*) FROM regions_state {where}", params
        ).fetchone()[0]
        rows = conn.execute(
            "SELECT id, iso_code, name, administrative_type, source, "
            "dataset_version, valid_geometry "
            f"FROM regions_state {where} "
            "ORDER BY name LIMIT ? OFFSET ?",
            [*params, limit, offset],
        ).fetchall()
    items = [dict(row) for row in rows]
    for item in items:
        item["valid_geometry"] = bool(item["valid_geometry"])
    return {"items": items, "total": total, "limit": limit, "offset": offset}


def get_state(state_id: str) -> dict | None:
    ensure_initialized()
    with _connect() as conn:
        row = conn.execute(
            "SELECT id, iso_code, name, administrative_type, source, "
            "dataset_version, valid_geometry FROM regions_state WHERE id = ?",
            (state_id,),
        ).fetchone()
    if row is None:
        return None
    item = dict(row)
    item["valid_geometry"] = bool(item["valid_geometry"])
    return item


def get_state_by_alias(alias: str) -> dict | None:
    ensure_initialized()
    with _connect() as conn:
        row = conn.execute(
            "SELECT r.id, r.iso_code, r.name, r.administrative_type, r.source, "
            "r.dataset_version, r.valid_geometry "
            "FROM regions_alias a JOIN regions_state r ON r.id = a.region_id "
            "WHERE a.region_type = 'state' AND a.alias = ?",
            (alias.lower().strip(),),
        ).fetchone()
    if row is None:
        return None
    item = dict(row)
    item["valid_geometry"] = bool(item["valid_geometry"])
    return item


def get_state_boundary(state_id: str) -> dict | None:
    ensure_initialized()
    with _connect() as conn:
        row = conn.execute(
            "SELECT geometry_json FROM regions_state WHERE id = ?", (state_id,)
        ).fetchone()
    return json.loads(row["geometry_json"]) if row and row["geometry_json"] else None


def list_districts(
    state_id: str | None = None,
    query: str | None = None,
    environmental_coverage: bool | None = None,
    limit: int = 100,
    offset: int = 0,
) -> dict:
    ensure_initialized()
    clauses = []
    params: list = []
    if state_id:
        clauses.append("d.state_id = ?")
        params.append(state_id)
    if query:
        clauses.append("LOWER(d.normalized_name) LIKE ?")
        params.append(f"%{query.lower().replace(' ', '-')}%")
    if environmental_coverage is not None:
        clauses.append("d.environmental_coverage = ?")
        params.append(int(environmental_coverage))
    where = "WHERE " + " AND ".join(clauses) if clauses else ""
    with _connect() as conn:
        total = conn.execute(
            f"SELECT COUNT(*) FROM regions_district d {where}", params
        ).fetchone()[0]
        rows = conn.execute(
            "SELECT d.id, d.state_id, d.census_code, d.name, d.source, "
            "d.dataset_version, d.valid_geometry, d.environmental_coverage, "
            "s.name AS state_name, s.iso_code AS state_code "
            "FROM regions_district d "
            "JOIN regions_state s ON s.id = d.state_id "
            f"{where} ORDER BY s.name, d.name LIMIT ? OFFSET ?",
            [*params, limit, offset],
        ).fetchall()
    items = [dict(row) for row in rows]
    for item in items:
        item["valid_geometry"] = bool(item["valid_geometry"])
        item["environmental_coverage"] = bool(item["environmental_coverage"])
    return {"items": items, "total": total, "limit": limit, "offset": offset}


def get_district(district_id: str) -> dict | None:
    ensure_initialized()
    with _connect() as conn:
        row = conn.execute(
            "SELECT d.id, d.state_id, d.census_code, d.name, d.source, "
            "d.dataset_version, d.valid_geometry, d.environmental_coverage, "
            "s.name AS state_name, s.iso_code AS state_code "
            "FROM regions_district d "
            "JOIN regions_state s ON s.id = d.state_id "
            "WHERE d.id = ?",
            (district_id,),
        ).fetchone()
    if row is None:
        return None
    item = dict(row)
    item["valid_geometry"] = bool(item["valid_geometry"])
    item["environmental_coverage"] = bool(item["environmental_coverage"])
    return item


def resolve_district(district_id: str) -> dict | None:
    """Resolve a stable ID or normalized/legacy alias."""
    district = get_district(district_id)
    if district:
        return district
    if district_id:
        return get_district_by_alias(district_id.lower().strip())
    return None


def get_district_by_alias(alias: str) -> dict | None:
    ensure_initialized()
    with _connect() as conn:
        row = conn.execute(
            "SELECT d.id, d.state_id, d.census_code, d.name, d.source, "
            "d.dataset_version, d.valid_geometry, d.environmental_coverage, "
            "s.name AS state_name, s.iso_code AS state_code "
            "FROM regions_alias a "
            "JOIN regions_district d ON d.id = a.region_id "
            "JOIN regions_state s ON s.id = d.state_id "
            "WHERE a.region_type = 'district' AND a.alias = ?",
            (alias.lower().strip(),),
        ).fetchone()
    if row is None:
        return None
    item = dict(row)
    item["valid_geometry"] = bool(item["valid_geometry"])
    item["environmental_coverage"] = bool(item["environmental_coverage"])
    return item


def get_district_boundary(district_id: str) -> dict | None:
    ensure_initialized()
    with _connect() as conn:
        row = conn.execute(
            "SELECT geometry_json FROM regions_district WHERE id = ?", (district_id,)
        ).fetchone()
    return json.loads(row["geometry_json"]) if row and row["geometry_json"] else None
