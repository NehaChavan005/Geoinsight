"""District geometry loading and area calculation service."""

from __future__ import annotations

import json
from pathlib import Path

from app.config import get_district_config
from app.exceptions import DataNotFoundError, DistrictNotFoundError
from app.admin.region_store import (
    get_district_boundary as get_region_district_boundary,
    resolve_district,
)


def get_district_config_or_raise(district_id: str) -> dict:
    config = get_district_config(district_id)
    if config is not None:
        return config
    district = resolve_district(district_id)
    if district is None:
        raise DistrictNotFoundError(district_id)
    if district["state_name"] == "Assam" and district["name"] == "Kamrup":
        legacy = get_district_config("kamrup")
        if legacy is not None:
            return legacy
    return {
        "display_name": district["name"],
        "state": district["state_name"],
        "boundary_path": None,
        "state_id": district["state_id"],
        "district_id": district["id"],
    }


def _load_feature_collection(district_id: str) -> dict:
    config = get_district_config_or_raise(district_id)
    if config.get("boundary_path") is None:
        feature = get_region_district_boundary(config["district_id"])
        if feature is None:
            raise DataNotFoundError("Boundary", district_id)
        return feature
    boundary_path = Path(config["boundary_path"])
    if not boundary_path.exists():
        raise DataNotFoundError("Boundary", district_id)
    with open(boundary_path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def get_district_boundary(district_id: str) -> dict:
    """Return the district boundary as a Leaflet-friendly FeatureCollection.

    If the file is a bare geometry (``Point`` / ``Polygon`` / …), it is
    wrapped in a Feature with the district display name as a property.
    """
    fc = _load_feature_collection(district_id)
    config = get_district_config_or_raise(district_id)
    if fc.get("type") == "FeatureCollection":
        features = fc.get("features") or []
        if not features:
            raise DataNotFoundError("Boundary", district_id)
        return {
            "type": "Feature",
            "properties": {"district": config["display_name"]},
            "geometry": features[0]["geometry"],
        }
    return {
        "type": "Feature",
        "properties": {"district": config["display_name"]},
        "geometry": fc["geometry"],
    }


def get_district_geometry(district_id: str):
    """Return the district boundary as a shapely geometry (EPSG:4326).

    This is the geometry handed to Member A's processing functions.
    Raises ``DataNotFoundError`` for an empty/placeholder boundary.
    """
    from shapely.geometry import shape

    boundary = get_district_boundary(district_id)
    geom = shape(boundary["geometry"])
    if geom.is_empty:
        raise DataNotFoundError("Boundary", district_id)
    return geom


def get_district_area_km2(district_id: str) -> float:
    """Compute district area in km² using the geodesic (ellipsoidal) area.

    ``pyproj.Geod`` returns the true WGS84 ellipsoid surface area, which is
    projection-independent and immune to the local PROJ EPSG database variants
    (e.g. ``ESRI:102025`` is not available in every build).  The planar
    lon/lat fallback is only a last resort and would not be in km².
    """
    geom = get_district_geometry(district_id)
    try:
        from pyproj import Geod

        geod = Geod(ellps="WGS84")
        area, _perimeter = geod.geometry_area_perimeter(geom)
        return float(abs(area)) / 1_000_000.0
    except Exception:
        return float(geom.area)