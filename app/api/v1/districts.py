"""District listing and boundary endpoints."""

from __future__ import annotations

from fastapi import APIRouter

from app.config import SUPPORTED_DISTRICTS
from app.models.schemas import DistrictListResponse
from app.services.boundary_service import get_district_boundary
from app.admin.region_store import list_districts as region_list_districts

router = APIRouter(prefix="/api/v1", tags=["Districts"])


@router.get(
    "/districts",
    response_model=DistrictListResponse,
    summary="List supported districts",
    description="Returns every district registered in the configuration registry.",
)
def list_districts() -> DistrictListResponse:
    result = region_list_districts(limit=1000)
    districts = [
        {
            "id": row["id"],
            "display_name": row["name"],
            "state": row["state_name"],
        }
        for row in result["items"]
    ]
    if "kamrup" not in {district["id"] for district in districts}:
        kamrup = next(
            (district for district in districts if district["display_name"] == "Kamrup" and district["state"] == "Assam"),
            None,
        )
        if kamrup is not None:
            districts.append({
                "id": "kamrup",
                "display_name": "Kamrup",
                "state": "Assam",
            })
    return DistrictListResponse(districts=districts)


@router.get(
    "/districts/{district_id}/boundary",
    summary="Get district boundary GeoJSON",
    description="Raw GeoJSON Feature for the district, suitable for a Leaflet GeoJSON layer.",
)
def district_boundary(district_id: str) -> dict:
    return get_district_boundary(district_id)