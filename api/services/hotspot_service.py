"""Geographic hotspot aggregation service for individual accident records.

Algorithm (documented & deterministic):
1. Filters out records lacking valid latitude or longitude (never fabricates coordinates).
2. Partitions records strictly by `(source, record_status, state, district_or_city)` so
   SYNTHETIC_DEMO_DATA records are NEVER mixed with official government records.
3. Sorts each partition by `accident_id` for deterministic output across runs.
4. Performs greedy Haversine centroid clustering with a configurable distance threshold
   (`DEFAULT_HOTSPOT_RADIUS_KM = 5.0` km):
   - A record joins the nearest existing cluster whose current centroid is within
     `radius_km`, updating the centroid as the arithmetic mean of its member coordinates.
   - Otherwise, it starts a new cluster.
5. Each `accident_id` is assigned to AT MOST ONE cluster (no double counting).
"""

import hashlib
import math
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

DEFAULT_HOTSPOT_RADIUS_KM = 5.0
MIN_WARNING_RADIUS_M = 500
MAX_WARNING_RADIUS_M = 5000

SEVERITY_RANK = {
    "Fatal": 3,
    "Major": 2,
    "Minor": 1,
    "Unknown": 0,
}


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance between two GPS coordinates in kilometers."""
    earth_radius_km = 6371.0
    d_lat = math.radians(lat2 - lat1)
    d_lon = math.radians(lon2 - lon1)
    a = (
        math.sin(d_lat / 2.0) ** 2
        + math.cos(math.radians(lat1))
        * math.cos(math.radians(lat2))
        * math.sin(d_lon / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return earth_radius_km * c


def _sorted_counts(counter: Counter) -> List[Dict[str, Any]]:
    return [
        {"label": label, "count": count}
        for label, count in sorted(counter.items(), key=lambda kv: (-kv[1], kv[0]))
    ]


def _make_hotspot_id(
    state: str, district: str, source: str, accident_ids: List[str]
) -> str:
    digest = hashlib.sha1(
        f"{source}|{state}|{district}|{','.join(sorted(accident_ids))}".encode("utf-8")
    ).hexdigest()[:8].upper()
    slug = "".join(ch for ch in district.upper() if ch.isalnum())[:6] or "ZONE"
    return f"HS-{slug}-{digest}"


def _dominant_severity(severity_dist: Dict[str, int]) -> str:
    if severity_dist.get("Fatal", 0) > 0:
        return "Fatal"
    if severity_dist.get("Major", 0) > 0:
        return "Major"
    if severity_dist.get("Minor", 0) > 0:
        return "Minor"
    return "Unknown"


def aggregate_hotspots(
    records: List[Dict[str, Any]],
    radius_km: float = DEFAULT_HOTSPOT_RADIUS_KM,
) -> Tuple[List[Dict[str, Any]], int]:
    """Aggregate individual accident records into non-overlapping geographic hotspots.

    Returns:
        Tuple of (hotspots_list, excluded_without_coordinates_count)
    """
    if radius_km <= 0:
        raise ValueError("radius_km must be positive")

    excluded_no_coords = 0
    seen_accident_ids = set()
    partitions: Dict[Tuple[str, str, str, str], List[Dict[str, Any]]] = {}

    for rec in records:
        aid = str(rec.get("accident_id") or "").strip()
        if aid:
            if aid in seen_accident_ids:
                continue  # Never double-count the same accident
            seen_accident_ids.add(aid)

        lat = rec.get("latitude")
        lon = rec.get("longitude")
        try:
            lat_f = float(lat) if lat is not None else None
            lon_f = float(lon) if lon is not None else None
        except (TypeError, ValueError):
            lat_f = None
            lon_f = None

        if (
            lat_f is None
            or lon_f is None
            or not math.isfinite(lat_f)
            or not math.isfinite(lon_f)
            or not (-90.0 <= lat_f <= 90.0)
            or not (-180.0 <= lon_f <= 180.0)
        ):
            excluded_no_coords += 1
            continue

        source = str(rec.get("source") or rec.get("record_status") or "UNKNOWN")
        record_status = str(rec.get("record_status") or source)
        state = str(rec.get("state") or "Unknown")
        district = str(rec.get("district_or_city") or rec.get("district") or "Unknown")

        key = (source, record_status, state, district)
        partitions.setdefault(key, []).append(
            {
                **rec,
                "_lat": lat_f,
                "_lon": lon_f,
            }
        )

    hotspots: List[Dict[str, Any]] = []

    for (source, record_status, state, district), group in sorted(partitions.items()):
        # Sort deterministically by accident_id
        group_sorted = sorted(group, key=lambda r: str(r.get("accident_id") or ""))
        clusters: List[Dict[str, Any]] = []

        for item in group_sorted:
            best_cluster: Optional[Dict[str, Any]] = None
            best_dist = float("inf")
            for cluster in clusters:
                dist = haversine_km(
                    item["_lat"],
                    item["_lon"],
                    cluster["centroid_lat"],
                    cluster["centroid_lon"],
                )
                if dist <= radius_km and dist < best_dist:
                    best_dist = dist
                    best_cluster = cluster

            if best_cluster is not None:
                best_cluster["items"].append(item)
                n = len(best_cluster["items"])
                best_cluster["centroid_lat"] = (
                    sum(i["_lat"] for i in best_cluster["items"]) / n
                )
                best_cluster["centroid_lon"] = (
                    sum(i["_lon"] for i in best_cluster["items"]) / n
                )
            else:
                clusters.append({
                    "centroid_lat": item["_lat"],
                    "centroid_lon": item["_lon"],
                    "items": [item],
                })

        total_clusters_in_district = len(clusters)
        for idx, cluster in enumerate(clusters, start=1):
            items = cluster["items"]
            accident_ids = [
                str(i.get("accident_id"))
                for i in items
                if i.get("accident_id")
            ]
            centroid_lat = round(cluster["centroid_lat"], 6)
            centroid_lon = round(cluster["centroid_lon"], 6)

            max_dist_km = max(
                (
                    haversine_km(centroid_lat, centroid_lon, i["_lat"], i["_lon"])
                    for i in items
                ),
                default=0.0,
            )
            warning_radius = int(
                max(
                    MIN_WARNING_RADIUS_M,
                    min(MAX_WARNING_RADIUS_M, round(max_dist_km * 1000) + 300),
                )
            )

            severity_counter: Counter = Counter()
            type_counter: Counter = Counter()
            cause_counter: Counter = Counter()
            road_counter: Counter = Counter()
            weather_counter: Counter = Counter()

            total_fatalities = 0
            total_injuries = 0
            total_vehicles = 0
            dates: List[str] = []
            is_synthetic = any(bool(i.get("is_synthetic", False)) for i in items)

            for i in items:
                sev = str(i.get("severity") or "Unknown")
                severity_counter[sev] += 1
                if i.get("accident_type"):
                    type_counter[str(i["accident_type"])] += 1
                if i.get("primary_cause"):
                    cause_counter[str(i["primary_cause"])] += 1
                if i.get("road_type"):
                    road_counter[str(i["road_type"])] += 1
                if i.get("weather"):
                    weather_counter[str(i["weather"])] += 1

                total_fatalities += int(i.get("persons_killed") or 0)
                total_injuries += int(i.get("persons_injured") or 0)
                total_vehicles += int(i.get("vehicles_involved") or 0)
                if i.get("accident_datetime"):
                    dates.append(str(i["accident_datetime"])[:10])

            severity_dist = {
                "Fatal": severity_counter.get("Fatal", 0),
                "Major": severity_counter.get("Major", 0),
                "Minor": severity_counter.get("Minor", 0),
            }
            if severity_counter.get("Unknown", 0) > 0:
                severity_dist["Unknown"] = severity_counter["Unknown"]

            label_suffix = (
                f" Cluster {idx}" if total_clusters_in_district > 1 else ""
            )
            prefix = "Demo Hotspot" if is_synthetic else "Accident Hotspot"
            name = f"{prefix} — {district}{label_suffix}"

            hotspots.append({
                "hotspot_id": _make_hotspot_id(state, district, source, accident_ids),
                "name": name,
                "state": state,
                "district": district,
                "latitude": centroid_lat,
                "longitude": centroid_lon,
                "accident_count": len(items),
                "total_fatalities": total_fatalities,
                "total_injuries": total_injuries,
                "total_vehicles": total_vehicles,
                "severity_distribution": severity_dist,
                "dominant_severity": _dominant_severity(severity_dist),
                "accident_types": _sorted_counts(type_counter),
                "main_causes": _sorted_counts(cause_counter),
                "road_types": _sorted_counts(road_counter),
                "weather_distribution": _sorted_counts(weather_counter),
                "date_range_start": min(dates) if dates else None,
                "date_range_end": max(dates) if dates else None,
                "warning_radius": warning_radius,
                "cluster_radius_km": radius_km,
                "source": source,
                "record_status": record_status,
                "is_synthetic": is_synthetic,
                "accident_ids": accident_ids,
            })

    hotspots.sort(
        key=lambda h: (-h["accident_count"], -h["total_fatalities"], h["state"], h["district"])
    )
    return hotspots, excluded_no_coords
