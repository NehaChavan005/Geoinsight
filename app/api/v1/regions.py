"""Country, state/UT, and district administrative region APIs."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from app.admin.region_store import (
    get_district_boundary,
    get_district,
    get_country_boundary,
    get_state,
    get_state_boundary,
    list_countries,
    list_districts,
    list_states,
    resolve_district,
)

router = APIRouter(prefix="/api/v1/regions", tags=["Regions"])


@router.get("/countries")
def countries():
    return {"countries": list_countries()}


@router.get("/countries/{country_id}/boundary")
def country_boundary(country_id: str):
    boundary = get_country_boundary(country_id)
    if boundary is None:
        raise HTTPException(status_code=404, detail={"code": "COUNTRY_NOT_FOUND", "message": f"Unknown country: {country_id}"})
    return boundary


@router.get("/states")
def states(
    q: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
):
    return list_states(q, limit, offset)


@router.get("/states/{state_id}")
def state_detail(state_id: str):
    state = get_state(state_id)
    if state is None:
        raise HTTPException(status_code=404, detail={"code": "STATE_NOT_FOUND", "message": f"Unknown state/UT: {state_id}"})
    district_summary = list_districts(state_id=state_id, limit=1)
    environmental = list_districts(state_id=state_id, environmental_coverage=True, limit=1)
    state["district_count"] = district_summary["total"]
    state["environmental_district_count"] = environmental["total"]
    return state


@router.get("/states/{state_id}/boundary")
def state_boundary(state_id: str):
    state = get_state(state_id)
    if state is None:
        raise HTTPException(status_code=404, detail={"code": "STATE_NOT_FOUND", "message": f"Unknown state/UT: {state_id}"})
    boundary = get_state_boundary(state_id)
    if boundary is None:
        raise HTTPException(status_code=503, detail={"code": "DATA_NOT_FOUND", "message": f"Boundary unavailable for {state_id}"})
    return boundary


@router.get("/districts")
def districts(
    state_id: str | None = Query(default=None),
    q: str | None = Query(default=None),
    environmental: bool | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
):
    if state_id:
        state = get_state(state_id)
        if state is None:
            raise HTTPException(status_code=404, detail={"code": "STATE_NOT_FOUND", "message": f"Unknown state/UT: {state_id}"})
    return list_districts(state_id, q, environmental, limit, offset)


@router.get("/districts/{district_id}")
def district_detail(district_id: str):
    district = resolve_district(district_id)
    if district is None:
        raise HTTPException(status_code=404, detail={"code": "DISTRICT_NOT_FOUND", "message": f"Unknown district: {district_id}"})
    return district


@router.get("/districts/{district_id}/boundary")
def district_boundary(district_id: str):
    district = resolve_district(district_id)
    if district is None:
        raise HTTPException(status_code=404, detail={"code": "DISTRICT_NOT_FOUND", "message": f"Unknown district: {district_id}"})
    boundary = get_district_boundary(district["id"])
    if boundary is None:
        raise HTTPException(status_code=503, detail={"code": "DATA_NOT_FOUND", "message": f"Boundary unavailable for {district_id}"})
    return boundary
