"""Comprehensive tests for individual accident records, idempotency, hotspots, and APIs."""

import os

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from api.index import app
from api.services.accident_record_service import (
    AccidentRecordService,
    InMemoryAccidentRecordStore,
)
from api.services.data_service import DataService, InMemoryZoneStore
from api.services.hotspot_service import aggregate_hotspots

ROOT_DIR = os.path.dirname(os.path.dirname(__file__))
ZONES_CSV = os.path.join(ROOT_DIR, "data", "raw", "accident_zones_2024_normalized.csv")
SYNTHETIC_CSV = os.path.join(
    ROOT_DIR, "data", "raw", "india_road_accidents_dummy_100_no_source.csv"
)

client = TestClient(app)


@pytest.fixture(autouse=True)
def reset_stores():
    InMemoryZoneStore.clear()
    InMemoryAccidentRecordStore.clear()
    yield
    InMemoryZoneStore.clear()
    InMemoryAccidentRecordStore.clear()


def test_real_74_zones_preserved_when_importing_synthetic_records():
    zone_service = DataService()
    zones, _ = zone_service.load_and_process_csv(ZONES_CSV)
    zone_res = zone_service.import_records(zones)
    assert zone_res["total"] == 74
    assert zone_res["persistent"] is False
    assert zone_res["target"] == "IN_MEMORY_FALLBACK"

    rec_service = AccidentRecordService()
    records, issues = rec_service.load_and_process_csv(SYNTHETIC_CSV)
    assert len(records) == 100
    assert len(issues) == 0

    import_res = rec_service.import_records(records)
    assert import_res["inserted"] == 100
    assert import_res["updated"] == 0
    assert import_res["persistent"] is False

    # Existing 74 zones remain completely untouched
    assert len(InMemoryZoneStore.get_zones()) == 74


def test_repeated_import_is_idempotent_no_duplicates():
    rec_service = AccidentRecordService()
    records, _ = rec_service.load_and_process_csv(SYNTHETIC_CSV)

    first = rec_service.import_records(records)
    second = rec_service.import_records(records)

    assert first["inserted"] == 100
    assert second["inserted"] == 0
    assert second["updated"] == 100
    assert InMemoryAccidentRecordStore.count() == 100


def test_zone_import_upsert_does_not_wipe_existing():
    zone_service = DataService()
    zones, _ = zone_service.load_and_process_csv(ZONES_CSV)
    zone_service.import_records(zones)
    assert len(InMemoryZoneStore.get_zones()) == 74

    extra_zone = [
        {
            "id": "extra-uuid-001",
            "name": "Extra Test Black Spot",
            "state": "Karnataka",
            "district": "Mysuru",
            "highway": "NH-275",
            "black_spot_code": "TEST-EXTRA-001",
            "latitude": 12.30,
            "longitude": 76.64,
            "source": "TEST_SOURCE",
            "is_active": True,
        }
    ]
    res = zone_service.import_records(extra_zone)
    assert res["inserted"] == 1
    assert res["total"] == 75


def test_invalid_rows_and_coordinates_handled_safely():
    rec_service = AccidentRecordService()
    df = pd.DataFrame(
        [
            {
                "accident_id": "T-1",
                "accident_datetime": "2025-05-01 10:00:00",
                "state": "Karnataka",
                "district_or_city": "Mysuru",
                "latitude": 12.30,
                "longitude": 76.64,
                "road_type": "Urban Road",
                "accident_type": "Collision",
                "primary_cause": "Overspeeding",
                "weather": "Clear",
                "severity": "Major",
                "vehicles_involved": 2,
                "persons_injured": 1,
                "persons_killed": 0,
                "record_status": "SYNTHETIC_DEMO_DATA",
            },
            # Duplicate accident_id
            {
                "accident_id": "T-1",
                "accident_datetime": "2025-05-01 10:00:00",
                "state": "Karnataka",
                "district_or_city": "Mysuru",
                "latitude": 12.30,
                "longitude": 76.64,
                "road_type": "Urban Road",
                "accident_type": "Collision",
                "primary_cause": "Overspeeding",
                "weather": "Clear",
                "severity": "Major",
                "vehicles_involved": 2,
                "persons_injured": 1,
                "persons_killed": 0,
                "record_status": "SYNTHETIC_DEMO_DATA",
            },
            # Invalid coordinate range
            {
                "accident_id": "T-2",
                "accident_datetime": "2025-05-02 12:00:00",
                "state": "Delhi",
                "district_or_city": "New Delhi",
                "latitude": 999.0,
                "longitude": -250.0,
                "road_type": "State Highway",
                "accident_type": "Rear-end collision",
                "primary_cause": "Road condition",
                "weather": "Fog",
                "severity": "Minor",
                "vehicles_involved": 1,
                "persons_injured": 2,
                "persons_killed": 0,
                "record_status": "SYNTHETIC_DEMO_DATA",
            },
            # Invalid datetime (should be rejected)
            {
                "accident_id": "T-3",
                "accident_datetime": "not-a-date",
                "state": "Delhi",
                "district_or_city": "New Delhi",
                "latitude": 28.61,
                "longitude": 77.20,
                "road_type": "Urban Road",
                "accident_type": "Collision",
                "primary_cause": "Unknown",
                "weather": "Clear",
                "severity": "Minor",
                "vehicles_involved": 1,
                "persons_injured": 0,
                "persons_killed": 0,
                "record_status": "SYNTHETIC_DEMO_DATA",
            },
            # Negative fatality count (should be rejected)
            {
                "accident_id": "T-4",
                "accident_datetime": "2025-05-03 14:00:00",
                "state": "Delhi",
                "district_or_city": "New Delhi",
                "latitude": 28.61,
                "longitude": 77.20,
                "road_type": "Urban Road",
                "accident_type": "Collision",
                "primary_cause": "Unknown",
                "weather": "Clear",
                "severity": "Fatal",
                "vehicles_involved": 1,
                "persons_injured": 0,
                "persons_killed": -1,
                "record_status": "SYNTHETIC_DEMO_DATA",
            },
        ]
    )

    records, issues = rec_service.process_dataframe(df)
    assert len(records) == 2
    ids = {r["accident_id"] for r in records}
    assert ids == {"T-1", "T-2"}

    t2 = next(r for r in records if r["accident_id"] == "T-2")
    assert t2["latitude"] is None
    assert t2["longitude"] is None
    assert t2["is_synthetic"] is True
    assert t2["record_status"] == "SYNTHETIC_DEMO_DATA"

    issue_types = {i["type"] for i in issues}
    assert "DUPLICATE_ACCIDENT_ID" in issue_types
    assert "INVALID_COORDINATE_RANGE" in issue_types
    assert "INVALID_DATETIME" in issue_types
    assert "INVALID_NUMERIC_FIELD" in issue_types


def test_hotspot_aggregation_no_double_counting_and_source_separation():
    rec_service = AccidentRecordService()
    records, _ = rec_service.load_and_process_csv(SYNTHETIC_CSV)
    hotspots, excluded = aggregate_hotspots(records, radius_km=5.0)

    assert excluded == 0
    total_clustered = sum(h["accident_count"] for h in hotspots)
    assert total_clustered == 100

    # Ensure unique accident IDs across all hotspots (no double counting)
    all_ids = [aid for h in hotspots for aid in h["accident_ids"]]
    assert len(all_ids) == 100
    assert len(set(all_ids)) == 100

    # Totals match raw CSV totals
    assert sum(h["total_fatalities"] for h in hotspots) == sum(
        r["persons_killed"] for r in records
    )
    assert sum(h["total_injuries"] for h in hotspots) == sum(
        r["persons_injured"] for r in records
    )
    assert all(h["is_synthetic"] is True for h in hotspots)
    assert all(h["record_status"] == "SYNTHETIC_DEMO_DATA" for h in hotspots)


def test_api_endpoints_accidents_hotspots_stats_and_demo_gps():
    rec_service = AccidentRecordService()
    records, _ = rec_service.load_and_process_csv(SYNTHETIC_CSV)
    rec_service.import_records(records)

    # Demo GPS endpoint works and returns 200 (never 404)
    demo_res = client.get("/api/demo-zones")
    assert demo_res.status_code == 200
    assert demo_res.json()["count"] == 5

    # Health endpoints
    assert client.get("/health").status_code == 200
    assert client.get("/api/health").status_code == 200

    # List individual records
    list_res = client.get("/api/accidents?limit=100")
    assert list_res.status_code == 200
    list_data = list_res.json()
    assert list_data["total"] == 100
    assert list_data["synthetic_data_present"] is True
    assert list_data["persistent"] is False

    # Filter by state & severity
    filter_res = client.get("/api/accidents?state=Karnataka&severity=Fatal")
    assert filter_res.status_code == 200
    assert all(r["state"] == "Karnataka" for r in filter_res.json()["records"])
    assert all(r["severity"] == "Fatal" for r in filter_res.json()["records"])

    # Date filter
    date_res = client.get("/api/accidents?start_date=2025-10-01&end_date=2025-12-31")
    assert date_res.status_code == 200
    assert all(
        "2025-10-01" <= r["accident_datetime"][:10] <= "2025-12-31"
        for r in date_res.json()["records"]
    )

    # Single record endpoint
    single_res = client.get("/api/accidents/DEMO-0001")
    assert single_res.status_code == 200
    assert single_res.json()["record_status"] == "SYNTHETIC_DEMO_DATA"
    assert client.get("/api/accidents/DOES-NOT-EXIST").status_code == 404

    # Hotspots endpoint
    hs_res = client.get("/api/accidents/hotspots?radius_km=5")
    assert hs_res.status_code == 200
    hs_data = hs_res.json()
    assert hs_data["total_accidents_included"] == 100
    assert hs_data["excluded_without_coordinates"] == 0
    assert hs_data["total_hotspots"] > 0

    # Stats endpoint totals consistency
    stats_res = client.get("/api/accidents/stats")
    assert stats_res.status_code == 200
    stats = stats_res.json()
    assert stats["total_records"] == 100
    assert stats["records_with_coordinates"] == 100
    assert stats["synthetic_records_count"] == 100
    assert stats["total_fatalities"] == sum(h["total_fatalities"] for h in hs_data["hotspots"])
    assert stats["total_injuries"] == sum(h["total_injuries"] for h in hs_data["hotspots"])
    assert sum(stats["severity_distribution"].values()) == 100
