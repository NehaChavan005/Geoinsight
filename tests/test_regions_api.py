from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_country_registry_has_national_counts():
    response = client.get("/api/v1/regions/countries")
    assert response.status_code == 200
    countries = response.json()["countries"]
    india = next(item for item in countries if item["id"] == "IND")
    assert india["state_count"] == 36
    assert india["district_count"] == 641
    assert india["dataset_version"] == "census-2011-datameet"


def test_all_states_and_ut_boundaries_are_valid():
    states = client.get("/api/v1/regions/states?limit=100").json()
    assert states["total"] == 36
    assert len(states["items"]) == 36
    for state in states["items"]:
        assert state["valid_geometry"] is True
        boundary = client.get(f"/api/v1/regions/states/{state['id']}/boundary")
        assert boundary.status_code == 200
        assert boundary.json()["type"] in {"Feature", "FeatureCollection"}


def test_assam_state_and_kamrup_relationship():
    state = client.get("/api/v1/regions/states/IN-AS")
    assert state.status_code == 200
    assert state.json()["name"] == "Assam"
    assert state.json()["district_count"] >= 27

    districts = client.get(
        "/api/v1/regions/districts",
        params={"state_id": "IN-AS", "q": "Kamrup", "limit": 100},
    )
    assert districts.status_code == 200
    items = districts.json()["items"]
    assert any(item["name"] == "Kamrup" for item in items)
    assert all(item["state_id"] == "IN-AS" for item in items)


def test_duplicate_district_names_are_disambiguated_by_state():
    response = client.get(
        "/api/v1/regions/districts",
        params={"q": "Aurangabad", "limit": 100},
    )
    assert response.status_code == 200
    items = response.json()["items"]
    assert len(items) == 2
    assert len({item["state_id"] for item in items}) == 2
    assert len({item["id"] for item in items}) == 2


def test_region_pagination_and_filtering():
    first = client.get(
        "/api/v1/regions/districts",
        params={"limit": 10, "offset": 0},
    )
    second = client.get(
        "/api/v1/regions/districts",
        params={"limit": 10, "offset": 10},
    )
    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["total"] == 641
    assert len(first.json()["items"]) == 10
    assert len(second.json()["items"]) == 10
    assert first.json()["items"][0]["id"] != second.json()["items"][0]["id"]


def test_missing_and_invalid_region_ids():
    assert client.get("/api/v1/regions/states/IN-XX").status_code == 404
    assert client.get("/api/v1/regions/districts/IN-DIST-999999").status_code == 404
    assert client.get("/api/v1/regions/districts/IN-DIST-999999/boundary").status_code == 404


def test_legacy_kamrup_alias_preserves_existing_api():
    district = client.get("/api/v1/regions/districts/kamrup")
    assert district.status_code == 200
    assert district.json()["name"] == "Kamrup"
    assert district.json()["environmental_coverage"] is True

    environment = client.get(
        "/api/v1/environment",
        params={"district": "kamrup", "month": "2026-06"},
    )
    assert environment.status_code == 200


def test_geographical_selection_is_separate_from_environmental_support():
    response = client.get(
        "/api/v1/regions/districts",
        params={"state_id": "IN-AS", "environmental": "false", "limit": 100},
    )
    assert response.status_code == 200
    # Assam keeps the only live environmental coverage in Module 1.
    assert len(response.json()["items"]) == 0
