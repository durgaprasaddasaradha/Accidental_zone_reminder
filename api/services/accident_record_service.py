"""Individual accident record CSV validation, normalization, and idempotent importer.

Stores individual records in the dedicated `accident_records` table (Supabase) or
`InMemoryAccidentRecordStore` (fallback when Supabase credentials are unavailable).
NEVER modifies or replaces the existing `accident_zones` dataset.
"""

import json
import os
import sys
import uuid
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from api.database.supabase import get_supabase_client, is_supabase_configured

REQUIRED_COLUMNS = [
    "accident_id",
    "accident_datetime",
    "state",
    "district_or_city",
    "latitude",
    "longitude",
    "road_type",
    "accident_type",
    "primary_cause",
    "weather",
    "severity",
    "vehicles_involved",
    "persons_injured",
    "persons_killed",
    "record_status",
]

VALID_SEVERITIES = {"Fatal", "Major", "Minor", "Unknown"}
DEFAULT_SYNTHETIC_STATUS = "SYNTHETIC_DEMO_DATA"


class InMemoryAccidentRecordStore:
    """Thread-safe-enough in-memory store keyed by accident_id for idempotent fallback storage.

    Strictly separate from InMemoryZoneStore so the 74 accident zones are never overwritten.
    """

    _records: Dict[str, Dict[str, Any]] = {}

    @classmethod
    def upsert_records(cls, records: List[Dict[str, Any]]) -> Tuple[int, int]:
        """Upsert records keyed by accident_id. Returns (inserted, updated)."""
        inserted = 0
        updated = 0
        for rec in records:
            aid = str(rec.get("accident_id") or "").strip()
            if not aid:
                continue
            if aid in cls._records:
                existing = cls._records[aid]
                merged = dict(existing)
                merged.update(rec)
                if existing.get("id"):
                    merged["id"] = existing["id"]
                cls._records[aid] = merged
                updated += 1
            else:
                new_rec = dict(rec)
                if not new_rec.get("id"):
                    new_rec["id"] = str(uuid.uuid4())
                cls._records[aid] = new_rec
                inserted += 1
        return inserted, updated

    @classmethod
    def get_records(cls) -> List[Dict[str, Any]]:
        """Returns records sorted by accident_id for deterministic output."""
        return [dict(cls._records[k]) for k in sorted(cls._records.keys())]

    @classmethod
    def get_by_id(cls, accident_id: str) -> Optional[Dict[str, Any]]:
        rec = cls._records.get(str(accident_id).strip())
        return dict(rec) if rec else None

    @classmethod
    def count(cls) -> int:
        return len(cls._records)

    @classmethod
    def clear(cls) -> None:
        cls._records = {}


class AccidentRecordService:
    """Validates, cleans, deduplicates, and idempotently imports individual accident records."""

    def __init__(self) -> None:
        self.supabase = get_supabase_client()

    @staticmethod
    def read_csv(file_path: str) -> pd.DataFrame:
        """Reads CSV with UTF-8 / UTF-8-SIG / latin-1 fallback and stripped column headers."""
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"CSV file not found at: {file_path}")

        try:
            try:
                df = pd.read_csv(file_path, encoding="utf-8-sig")
            except UnicodeDecodeError:
                df = pd.read_csv(file_path, encoding="latin-1")
        except Exception as exc:
            raise ValueError(f"Failed to read CSV file: {exc}") from exc

        df.columns = [str(col).strip() for col in df.columns]
        return df

    @staticmethod
    def validate_columns(df: pd.DataFrame) -> List[str]:
        """Returns list of missing required columns."""
        return [col for col in REQUIRED_COLUMNS if col not in df.columns]

    @staticmethod
    def normalize_text(value: Any) -> Optional[str]:
        if value is None or pd.isna(value):
            return None
        text = str(value).strip()
        if text == "" or text.lower() in {"nan", "none", "null", "n/a", "na"}:
            return None
        return " ".join(text.split())

    @staticmethod
    def normalize_severity(value: Optional[str]) -> str:
        if not value:
            return "Unknown"
        normalized = value.strip().capitalize()
        if normalized in VALID_SEVERITIES:
            return normalized
        return value.strip()

    @staticmethod
    def is_synthetic_status(record_status: Optional[str]) -> bool:
        if not record_status:
            return True
        upper = record_status.upper()
        return "SYNTHETIC" in upper or "DEMO" in upper or "DUMMY" in upper

    @staticmethod
    def _parse_non_negative_int(value: Any) -> Tuple[Optional[int], bool]:
        """Parse a non-negative integer strictly.

        Returns (parsed_value, is_valid).
        """
        if value is None or pd.isna(value):
            return None, False
        raw = str(value).strip()
        if raw == "":
            return None, False
        try:
            num = float(raw)
            if not np.isfinite(num) or num < 0 or int(num) != num:
                return None, False
            return int(num), True
        except (TypeError, ValueError):
            return None, False

    def process_dataframe(
        self, df: pd.DataFrame
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """Validates, normalizes, deduplicates, and prepares individual accident records.

        - Does NOT invent missing coordinates, dates, or accident details.
        - Drops rows missing required identifiers, valid datetime, or valid non-negative casualties.
        - Deduplicates duplicate accident_id values (keeps first occurrence).
        - Resets out-of-range or malformed coordinates to None with a logged issue.
        - Preserves record_status/source provenance (e.g. SYNTHETIC_DEMO_DATA).
        """
        missing = self.validate_columns(df)
        if missing:
            raise ValueError(
                f"Missing required columns in accident CSV: {', '.join(missing)}"
            )

        working_df = df.copy()
        issues: List[Dict[str, Any]] = []
        clean_records: List[Dict[str, Any]] = []
        seen_ids = set()

        for idx, row in working_df.iterrows():
            row_num = int(idx) + 2  # 1-based + header row

            # 1. Validate accident_id
            accident_id = self.normalize_text(row.get("accident_id"))
            if not accident_id:
                issues.append({
                    "row": row_num,
                    "field": "accident_id",
                    "type": "MISSING_REQUIRED_FIELD",
                    "message": f"Row {row_num}: Missing accident_id; row rejected.",
                })
                continue

            if accident_id in seen_ids:
                issues.append({
                    "row": row_num,
                    "field": "accident_id",
                    "type": "DUPLICATE_ACCIDENT_ID",
                    "message": (
                        f"Row {row_num}: Duplicate accident_id '{accident_id}' "
                        f"detected and skipped."
                    ),
                })
                continue

            # 2. Validate accident_datetime
            raw_dt = self.normalize_text(row.get("accident_datetime"))
            parsed_dt = pd.to_datetime(raw_dt, errors="coerce") if raw_dt else pd.NaT
            if pd.isna(parsed_dt):
                issues.append({
                    "row": row_num,
                    "field": "accident_datetime",
                    "type": "INVALID_DATETIME",
                    "message": (
                        f"Row {row_num} ({accident_id}): Invalid or missing "
                        f"accident_datetime '{raw_dt}'; row rejected."
                    ),
                })
                continue
            dt_iso = parsed_dt.isoformat()

            # 3. Validate state & district_or_city
            state = self.normalize_text(row.get("state"))
            district = self.normalize_text(row.get("district_or_city"))
            if not state or not district:
                issues.append({
                    "row": row_num,
                    "field": "state" if not state else "district_or_city",
                    "type": "MISSING_REQUIRED_FIELD",
                    "message": (
                        f"Row {row_num} ({accident_id}): Missing state or "
                        f"district_or_city; row rejected."
                    ),
                })
                continue

            # 4. Validate latitude & longitude ranges (do NOT invent missing coordinates)
            lat_val: Optional[float] = None
            lon_val: Optional[float] = None
            raw_lat = row.get("latitude")
            raw_lon = row.get("longitude")

            if raw_lat is not None and not pd.isna(raw_lat) and str(raw_lat).strip() != "":
                try:
                    candidate_lat = float(str(raw_lat).strip())
                    if np.isfinite(candidate_lat) and -90.0 <= candidate_lat <= 90.0:
                        lat_val = round(candidate_lat, 7)
                    else:
                        issues.append({
                            "row": row_num,
                            "field": "latitude",
                            "type": "INVALID_COORDINATE_RANGE",
                            "message": (
                                f"Row {row_num} ({accident_id}): Latitude {raw_lat} "
                                f"out of range [-90, 90]. Set to NULL."
                            ),
                        })
                except (TypeError, ValueError):
                    issues.append({
                        "row": row_num,
                        "field": "latitude",
                        "type": "INVALID_COORDINATE_FORMAT",
                        "message": (
                            f"Row {row_num} ({accident_id}): Non-numeric latitude "
                            f"'{raw_lat}'. Set to NULL."
                        ),
                    })

            if raw_lon is not None and not pd.isna(raw_lon) and str(raw_lon).strip() != "":
                try:
                    candidate_lon = float(str(raw_lon).strip())
                    if np.isfinite(candidate_lon) and -180.0 <= candidate_lon <= 180.0:
                        lon_val = round(candidate_lon, 7)
                    else:
                        issues.append({
                            "row": row_num,
                            "field": "longitude",
                            "type": "INVALID_COORDINATE_RANGE",
                            "message": (
                                f"Row {row_num} ({accident_id}): Longitude {raw_lon} "
                                f"out of range [-180, 180]. Set to NULL."
                            ),
                        })
                except (TypeError, ValueError):
                    issues.append({
                        "row": row_num,
                        "field": "longitude",
                        "type": "INVALID_COORDINATE_FORMAT",
                        "message": (
                            f"Row {row_num} ({accident_id}): Non-numeric longitude "
                            f"'{raw_lon}'. Set to NULL."
                        ),
                    })

            # 5. Validate numeric fields
            vehicles, vehicles_ok = self._parse_non_negative_int(
                row.get("vehicles_involved")
            )
            if not vehicles_ok:
                raw_v = row.get("vehicles_involved")
                if raw_v is not None and not pd.isna(raw_v) and str(raw_v).strip() != "":
                    issues.append({
                        "row": row_num,
                        "field": "vehicles_involved",
                        "type": "INVALID_NUMERIC_FIELD",
                        "message": (
                            f"Row {row_num} ({accident_id}): Invalid vehicles_involved "
                            f"'{raw_v}'. Set to NULL."
                        ),
                    })
                vehicles = None

            injured, injured_ok = self._parse_non_negative_int(
                row.get("persons_injured")
            )
            if not injured_ok:
                issues.append({
                    "row": row_num,
                    "field": "persons_injured",
                    "type": "INVALID_NUMERIC_FIELD",
                    "message": (
                        f"Row {row_num} ({accident_id}): Invalid persons_injured "
                        f"'{row.get('persons_injured')}'; row rejected."
                    ),
                })
                continue

            killed, killed_ok = self._parse_non_negative_int(
                row.get("persons_killed")
            )
            if not killed_ok:
                issues.append({
                    "row": row_num,
                    "field": "persons_killed",
                    "type": "INVALID_NUMERIC_FIELD",
                    "message": (
                        f"Row {row_num} ({accident_id}): Invalid persons_killed "
                        f"'{row.get('persons_killed')}'; row rejected."
                    ),
                })
                continue

            # 6. Validate provenance / record_status
            record_status = (
                self.normalize_text(row.get("record_status"))
                or DEFAULT_SYNTHETIC_STATUS
            )
            source_label = record_status
            is_synthetic = self.is_synthetic_status(record_status)

            # 7. Clean descriptive categorical fields
            road_type = self.normalize_text(row.get("road_type"))
            accident_type = self.normalize_text(row.get("accident_type"))
            primary_cause = self.normalize_text(row.get("primary_cause")) or "Unknown"
            weather = self.normalize_text(row.get("weather"))
            severity = self.normalize_severity(self.normalize_text(row.get("severity")))

            seen_ids.add(accident_id)
            clean_records.append({
                "accident_id": accident_id,
                "accident_datetime": dt_iso,
                "state": state,
                "district_or_city": district,
                "latitude": lat_val,
                "longitude": lon_val,
                "road_type": road_type,
                "accident_type": accident_type,
                "primary_cause": primary_cause,
                "weather": weather,
                "severity": severity,
                "vehicles_involved": vehicles,
                "persons_injured": int(injured),
                "persons_killed": int(killed),
                "record_status": record_status,
                "source": source_label,
                "is_synthetic": is_synthetic,
            })

        return clean_records, issues

    def load_and_process_csv(
        self, file_path: str
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """Reads and validates an individual accident records CSV."""
        df = self.read_csv(file_path)
        return self.process_dataframe(df)

    def import_records(
        self, records: List[Dict[str, Any]], batch_size: int = 50
    ) -> Dict[str, Any]:
        """Idempotently upserts accident records into Supabase or fallback memory store.

        Never touches `accident_zones` or `InMemoryZoneStore`.
        """
        if not records:
            return {
                "inserted": 0,
                "updated": 0,
                "processed": 0,
                "target": "SUPABASE" if is_supabase_configured() else "IN_MEMORY_FALLBACK",
                "persistent": is_supabase_configured(),
                "status": "NO_RECORDS",
            }

        if is_supabase_configured() and self.supabase:
            try:
                for start in range(0, len(records), batch_size):
                    batch = records[start : start + batch_size]
                    self.supabase.table("accident_records").upsert(
                        batch, on_conflict="accident_id"
                    ).execute()
                return {
                    "processed": len(records),
                    "target": "SUPABASE",
                    "persistent": True,
                    "table": "accident_records",
                    "conflict_key": "accident_id",
                    "status": "SUCCESS",
                }
            except Exception as exc:
                raise RuntimeError(
                    f"Supabase accident_records upsert failed: {exc}"
                ) from exc

        inserted, updated = InMemoryAccidentRecordStore.upsert_records(records)
        return {
            "inserted": inserted,
            "updated": updated,
            "processed": len(records),
            "total_in_store": InMemoryAccidentRecordStore.count(),
            "target": "IN_MEMORY_FALLBACK",
            "persistent": False,
            "table": "accident_records (in-memory)",
            "conflict_key": "accident_id",
            "status": "SUCCESS",
            "note": (
                "WARNING: Supabase credentials are not configured. "
                "Records were upserted into temporary in-memory fallback storage "
                "and will NOT persist across restarts."
            ),
        }


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(
            "Usage: python -m api.services.accident_record_service <path_to_csv>"
        )
        sys.exit(1)

    csv_path = sys.argv[1]
    service = AccidentRecordService()
    print(f"Reading and validating accident records: {csv_path}")
    records, issues = service.load_and_process_csv(csv_path)

    print(
        f"Validation complete. Valid records: {len(records)}, "
        f"Issues found: {len(issues)}"
    )
    if issues:
        print("Validation Issues:")
        for issue in issues[:20]:
            print(f"  [{issue['type']}] {issue['message']}")
        if len(issues) > 20:
            print(f"  ...and {len(issues) - 20} more issues.")

    result = service.import_records(records)
    print(f"Import result:\n{json.dumps(result, indent=2)}")
