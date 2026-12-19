"""Internal domain model for individual accident records."""

from dataclasses import dataclass
from datetime import datetime
from typing import Optional


@dataclass
class AccidentRecord:
    accident_id: str = ""
    accident_datetime: Optional[datetime] = None
    state: str = ""
    district_or_city: str = ""
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    road_type: Optional[str] = None
    accident_type: Optional[str] = None
    primary_cause: Optional[str] = None
    weather: Optional[str] = None
    severity: str = "Unknown"
    vehicles_involved: Optional[int] = None
    persons_injured: int = 0
    persons_killed: int = 0
    record_status: str = "SYNTHETIC_DEMO_DATA"
    source: str = "SYNTHETIC_DEMO_DATA"
    is_synthetic: bool = True
    id: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
