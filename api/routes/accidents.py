"""FastAPI router for individual accident records, hotspots, and analytics."""

from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query, status

from api.database.supabase import (
    get_storage_mode,
    get_supabase_client,
    is_persistent_storage,
    is_supabase_configured,
)
from api.schemas.accident_record import (
    AccidentRecordListResponse,
    AccidentRecordResponse,
    AccidentStatsResponse,
    HotspotListResponse,
)
from api.services.accident_record_service import InMemoryAccidentRecordStore
from api.services.hotspot_service import (
    DEFAULT_HOTSPOT_RADIUS_KM,
    aggregate_hotspots,
)

router = APIRouter(
    prefix="/api/accidents",
    tags=["Individual Accident Records & Hotspots"],
)


def _fetch_all_records_raw() -> List[Dict[str, Any]]:
    """Fetch all accident_records from Supabase (paginated) or in-memory fallback."""
    if is_supabase_configured():
        client = get_supabase_client()
        if client is None:
            raise RuntimeError("Supabase client could not be initialized.")

        rows: List[Dict[str, Any]] = []
        page_size = 1000
        start = 0
        while True:
            response = (
                client.table("accident_records")
                .select("*")
                .order("accident_id")
                .range(start, start + page_size - 1)
                .execute()
            )
            batch = response.data or []
            rows.extend(batch)
            if len(batch) < page_size:
                break
            start += page_size
        return rows

    return InMemoryAccidentRecordStore.get_records()


def _filter_records(
    records: List[Dict[str, Any]],
    state: Optional[str] = None,
    district: Optional[str] = None,
    severity: Optional[str] = None,
    source: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    has_coordinates: Optional[bool] = None,
) -> List[Dict[str, Any]]:
    filtered: List[Dict[str, Any]] = []

    state_q = state.strip().lower() if state else None
    district_q = district.strip().lower() if district else None
    severity_q = severity.strip().lower() if severity else None
    source_q = source.strip().lower() if source else None
    start_q = start_date.strip()[:10] if start_date else None
    end_q = end_date.strip()[:10] if end_date else None

    for rec in records:
        if state_q and state_q not in str(rec.get("state") or "").lower():
            continue
        if district_q and district_q not in str(rec.get("district_or_city") or "").lower():
            continue
        if severity_q and severity_q != str(rec.get("severity") or "").strip().lower():
            continue
        if source_q:
            rec_source = str(rec.get("source") or "").lower()
            rec_status = str(rec.get("record_status") or "").lower()
            if source_q not in rec_source and source_q not in rec_status:
                continue

        rec_date = str(rec.get("accident_datetime") or "")[:10]
        if start_q and (not rec_date or rec_date < start_q):
            continue
        if end_q and (not rec_date or rec_date > end_q):
            continue

        has_coords = rec.get("latitude") is not None and rec.get("longitude") is not None
        if has_coordinates is True and not has_coords:
            continue
        if has_coordinates is False and has_coords:
            continue

        filtered.append(rec)

    return filtered


def _sorted_category_counts(counter: Counter) -> List[Dict[str, Any]]:
    return [
        {"label": label, "count": count}
        for label, count in sorted(counter.items(), key=lambda kv: (-kv[1], kv[0]))
    ]


@router.get(
    "",
    response_model=AccidentRecordListResponse,
    summary="List individual accident records",
    description=(
        "Retrieve individual accident records with optional state, district, "
        "severity, source, date-range, and coordinate filters."
    ),
)
async def list_accident_records(
    state: Optional[str] = Query(None, description="Filter by state (substring)"),
    district: Optional[str] = Query(None, description="Filter by district or city (substring)"),
    severity: Optional[str] = Query(None, description="Filter by severity (Fatal/Major/Minor)"),
    source: Optional[str] = Query(None, description="Filter by source or record_status"),
    start_date: Optional[str] = Query(None, description="Start date inclusive (YYYY-MM-DD)"),
    end_date: Optional[str] = Query(None, description="End date inclusive (YYYY-MM-DD)"),
    has_coordinates: Optional[bool] = Query(None, description="Filter by coordinate availability"),
    limit: int = Query(100, ge=1, le=500, description="Maximum records to return"),
    offset: int = Query(0, ge=0, description="Pagination offset"),
):
    try:
        all_records = _fetch_all_records_raw()
        filtered = _filter_records(
            all_records,
            state=state,
            district=district,
            severity=severity,
            source=source,
            start_date=start_date,
            end_date=end_date,
            has_coordinates=has_coordinates,
        )
        total = len(filtered)
        paged = filtered[offset : offset + limit]
        synthetic_present = any(bool(r.get("is_synthetic", False)) for r in paged)

        return AccidentRecordListResponse(
            records=paged,
            total=total,
            limit=limit,
            offset=offset,
            storage_mode=get_storage_mode(),
            persistent=is_persistent_storage(),
            synthetic_data_present=synthetic_present,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to query accident records: {str(exc)}",
        ) from exc


@router.get(
    "/hotspots",
    response_model=HotspotListResponse,
    summary="Aggregated accident hotspots",
    description=(
        "Aggregates individual accident records into non-overlapping geographic "
        "hotspots using Haversine centroid clustering while keeping synthetic "
        "and official sources strictly separated."
    ),
)
async def list_accident_hotspots(
    state: Optional[str] = Query(None, description="Filter by state (substring)"),
    district: Optional[str] = Query(None, description="Filter by district or city (substring)"),
    severity: Optional[str] = Query(None, description="Filter source records by severity"),
    source: Optional[str] = Query(None, description="Filter source records by source/record_status"),
    start_date: Optional[str] = Query(None, description="Start date inclusive (YYYY-MM-DD)"),
    end_date: Optional[str] = Query(None, description="End date inclusive (YYYY-MM-DD)"),
    radius_km: float = Query(
        DEFAULT_HOTSPOT_RADIUS_KM,
        ge=0.5,
        le=50.0,
        description="Clustering radius threshold in kilometers",
    ),
):
    try:
        all_records = _fetch_all_records_raw()
        filtered = _filter_records(
            all_records,
            state=state,
            district=district,
            severity=severity,
            source=source,
            start_date=start_date,
            end_date=end_date,
        )
        hotspots, excluded_no_coords = aggregate_hotspots(
            filtered, radius_km=radius_km
        )
        total_accidents_included = sum(h["accident_count"] for h in hotspots)

        return HotspotListResponse(
            hotspots=hotspots,
            total_hotspots=len(hotspots),
            total_accidents_included=total_accidents_included,
            excluded_without_coordinates=excluded_no_coords,
            cluster_radius_km=radius_km,
            storage_mode=get_storage_mode(),
            persistent=is_persistent_storage(),
            provenance_note=(
                "Synthetic demonstration hotspots (SYNTHETIC_DEMO_DATA) are grouped "
                "separately from verified government black spots and are NOT official records."
            ),
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to aggregate accident hotspots: {str(exc)}",
        ) from exc


@router.get(
    "/stats",
    response_model=AccidentStatsResponse,
    summary="Individual accident records analytics and statistics",
    description=(
        "Computes totals, state/district breakdowns, severity distribution, "
        "causes, accident types, weather, road types, and monthly trends."
    ),
)
async def get_accident_stats(
    state: Optional[str] = Query(None, description="Filter by state (substring)"),
    district: Optional[str] = Query(None, description="Filter by district or city (substring)"),
    severity: Optional[str] = Query(None, description="Filter by severity"),
    source: Optional[str] = Query(None, description="Filter by source or record_status"),
    start_date: Optional[str] = Query(None, description="Start date inclusive (YYYY-MM-DD)"),
    end_date: Optional[str] = Query(None, description="End date inclusive (YYYY-MM-DD)"),
    radius_km: float = Query(
        DEFAULT_HOTSPOT_RADIUS_KM,
        ge=0.5,
        le=50.0,
        description="Hotspot clustering radius in km",
    ),
):
    try:
        all_records = _fetch_all_records_raw()
        filtered = _filter_records(
            all_records,
            state=state,
            district=district,
            severity=severity,
            source=source,
            start_date=start_date,
            end_date=end_date,
        )

        hotspots, _ = aggregate_hotspots(filtered, radius_km=radius_km)

        total_records = len(filtered)
        records_with_coords = sum(
            1
            for r in filtered
            if r.get("latitude") is not None and r.get("longitude") is not None
        )
        records_without_coords = total_records - records_with_coords
        total_fatalities = sum(int(r.get("persons_killed") or 0) for r in filtered)
        total_injuries = sum(int(r.get("persons_injured") or 0) for r in filtered)
        total_vehicles = sum(int(r.get("vehicles_involved") or 0) for r in filtered)
        synthetic_count = sum(1 for r in filtered if bool(r.get("is_synthetic", False)))

        severity_counter: Counter = Counter()
        type_counter: Counter = Counter()
        cause_counter: Counter = Counter()
        weather_counter: Counter = Counter()
        road_counter: Counter = Counter()
        sources_set = set()
        dates: List[str] = []

        state_map: Dict[str, Dict[str, Any]] = defaultdict(
            lambda: {
                "accident_count": 0,
                "fatalities": 0,
                "injuries": 0,
                "vehicles_involved": 0,
                "fatal_accidents": 0,
                "major_accidents": 0,
                "minor_accidents": 0,
            }
        )
        district_map: Dict[tuple, Dict[str, Any]] = defaultdict(
            lambda: {
                "accident_count": 0,
                "fatalities": 0,
                "injuries": 0,
            }
        )
        monthly_map: Dict[str, Dict[str, int]] = defaultdict(
            lambda: {"accident_count": 0, "fatalities": 0, "injuries": 0}
        )

        for r in filtered:
            st = str(r.get("state") or "Unknown")
            dist = str(r.get("district_or_city") or "Unknown")
            sev = str(r.get("severity") or "Unknown")
            killed = int(r.get("persons_killed") or 0)
            injured = int(r.get("persons_injured") or 0)
            vehicles = int(r.get("vehicles_involved") or 0)

            severity_counter[sev] += 1
            if r.get("accident_type"):
                type_counter[str(r["accident_type"])] += 1
            if r.get("primary_cause"):
                cause_counter[str(r["primary_cause"])] += 1
            if r.get("weather"):
                weather_counter[str(r["weather"])] += 1
            if r.get("road_type"):
                road_counter[str(r["road_type"])] += 1
            if r.get("source"):
                sources_set.add(str(r["source"]))

            dt_str = str(r.get("accident_datetime") or "")
            if len(dt_str) >= 10:
                dates.append(dt_str[:10])
            if len(dt_str) >= 7:
                month_key = dt_str[:7]
                monthly_map[month_key]["accident_count"] += 1
                monthly_map[month_key]["fatalities"] += killed
                monthly_map[month_key]["injuries"] += injured

            s_entry = state_map[st]
            s_entry["accident_count"] += 1
            s_entry["fatalities"] += killed
            s_entry["injuries"] += injured
            s_entry["vehicles_involved"] += vehicles
            if sev == "Fatal":
                s_entry["fatal_accidents"] += 1
            elif sev == "Major":
                s_entry["major_accidents"] += 1
            elif sev == "Minor":
                s_entry["minor_accidents"] += 1

            d_entry = district_map[(st, dist)]
            d_entry["accident_count"] += 1
            d_entry["fatalities"] += killed
            d_entry["injuries"] += injured

        state_breakdown = [
            {"state": st, **vals}
            for st, vals in sorted(
                state_map.items(),
                key=lambda kv: (-kv[1]["accident_count"], -kv[1]["fatalities"], kv[0]),
            )
        ]
        district_breakdown = [
            {"state": st, "district_or_city": dist, **vals}
            for (st, dist), vals in sorted(
                district_map.items(),
                key=lambda kv: (-kv[1]["accident_count"], -kv[1]["fatalities"], kv[0][0], kv[0][1]),
            )
        ]
        monthly_trend = [
            {"month": m, **vals}
            for m, vals in sorted(monthly_map.items(), key=lambda kv: kv[0])
        ]

        distinct_states = sorted(state_map.keys())
        severity_dist = {
            "Fatal": severity_counter.get("Fatal", 0),
            "Major": severity_counter.get("Major", 0),
            "Minor": severity_counter.get("Minor", 0),
        }
        if severity_counter.get("Unknown", 0) > 0:
            severity_dist["Unknown"] = severity_counter["Unknown"]

        return AccidentStatsResponse(
            total_records=total_records,
            records_with_coordinates=records_with_coords,
            records_without_coordinates=records_without_coords,
            total_fatalities=total_fatalities,
            total_injuries=total_injuries,
            total_vehicles_involved=total_vehicles,
            states_count=len(distinct_states),
            districts_count=len(district_map),
            hotspot_count=len(hotspots),
            states_represented=distinct_states,
            sources_represented=sorted(sources_set),
            severity_distribution=severity_dist,
            state_breakdown=state_breakdown,
            district_breakdown=district_breakdown,
            accident_types=_sorted_category_counts(type_counter),
            primary_causes=_sorted_category_counts(cause_counter),
            weather_distribution=_sorted_category_counts(weather_counter),
            road_types=_sorted_category_counts(road_counter),
            monthly_trend=monthly_trend,
            date_range_start=min(dates) if dates else None,
            date_range_end=max(dates) if dates else None,
            synthetic_records_count=synthetic_count,
            storage_mode=get_storage_mode(),
            persistent=is_persistent_storage(),
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to compute accident statistics: {str(exc)}",
        ) from exc


@router.get(
    "/{accident_id}",
    response_model=AccidentRecordResponse,
    summary="Get a single accident record by accident_id",
)
async def get_accident_record_by_id(accident_id: str):
    try:
        if is_supabase_configured():
            client = get_supabase_client()
            res = (
                client.table("accident_records")
                .select("*")
                .eq("accident_id", accident_id)
                .execute()
            )
            if not res.data:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Accident record '{accident_id}' not found.",
                )
            return res.data[0]

        rec = InMemoryAccidentRecordStore.get_by_id(accident_id)
        if not rec:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Accident record '{accident_id}' not found.",
            )
        return rec
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error retrieving accident record '{accident_id}': {str(exc)}",
        ) from exc
