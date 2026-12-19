"""Pydantic schemas for individual accident records, hotspots, and analytics."""

from typing import Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AccidentRecordBase(BaseModel):
    accident_id: str = Field(
        ...,
        description="Unique external identifier for idempotent imports (e.g. DEMO-0001)",
    )
    accident_datetime: str = Field(
        ...,
        description="ISO-8601 timestamp when the accident occurred",
    )
    state: str = Field(..., description="State or union territory")
    district_or_city: str = Field(..., description="District or city name")
    latitude: Optional[float] = Field(
        None,
        description="Latitude in decimal degrees (-90 to 90), nullable",
    )
    longitude: Optional[float] = Field(
        None,
        description="Longitude in decimal degrees (-180 to 180), nullable",
    )
    road_type: Optional[str] = Field(None, description="Road classification")
    accident_type: Optional[str] = Field(None, description="Type of collision/event")
    primary_cause: Optional[str] = Field(None, description="Primary contributing cause")
    weather: Optional[str] = Field(None, description="Weather condition at the time")
    severity: str = Field(..., description="Severity classification (Minor/Major/Fatal)")
    vehicles_involved: Optional[int] = Field(
        None, ge=0, description="Number of vehicles involved"
    )
    persons_injured: int = Field(0, ge=0, description="Number of persons injured")
    persons_killed: int = Field(0, ge=0, description="Number of persons killed")
    record_status: str = Field(
        "SYNTHETIC_DEMO_DATA",
        description="Provenance classification (e.g. SYNTHETIC_DEMO_DATA)",
    )
    source: str = Field(
        "SYNTHETIC_DEMO_DATA",
        description="Source label preserving provenance",
    )
    is_synthetic: bool = Field(
        True,
        description="True when the record is synthetic demonstration data",
    )

    @field_validator("latitude")
    @classmethod
    def validate_latitude(cls, v: Optional[float]) -> Optional[float]:
        if v is not None and not (-90.0 <= v <= 90.0):
            raise ValueError("Latitude must be between -90.0 and 90.0 degrees")
        return v

    @field_validator("longitude")
    @classmethod
    def validate_longitude(cls, v: Optional[float]) -> Optional[float]:
        if v is not None and not (-180.0 <= v <= 180.0):
            raise ValueError("Longitude must be between -180.0 and 180.0 degrees")
        return v


class AccidentRecordResponse(AccidentRecordBase):
    id: Optional[str] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class AccidentRecordListResponse(BaseModel):
    records: List[AccidentRecordResponse]
    total: int
    limit: int
    offset: int
    storage_mode: str
    persistent: bool
    synthetic_data_present: bool


class CategoryCount(BaseModel):
    label: str
    count: int


class StateAccidentBreakdown(BaseModel):
    state: str
    accident_count: int
    fatalities: int
    injuries: int
    vehicles_involved: int
    fatal_accidents: int
    major_accidents: int
    minor_accidents: int


class DistrictAccidentBreakdown(BaseModel):
    state: str
    district_or_city: str
    accident_count: int
    fatalities: int
    injuries: int


class MonthlyAccidentTrend(BaseModel):
    month: str
    accident_count: int
    fatalities: int
    injuries: int


class AccidentStatsResponse(BaseModel):
    total_records: int
    records_with_coordinates: int
    records_without_coordinates: int
    total_fatalities: int
    total_injuries: int
    total_vehicles_involved: int
    states_count: int
    districts_count: int
    hotspot_count: int
    states_represented: List[str]
    sources_represented: List[str]
    severity_distribution: Dict[str, int]
    state_breakdown: List[StateAccidentBreakdown]
    district_breakdown: List[DistrictAccidentBreakdown]
    accident_types: List[CategoryCount]
    primary_causes: List[CategoryCount]
    weather_distribution: List[CategoryCount]
    road_types: List[CategoryCount]
    monthly_trend: List[MonthlyAccidentTrend]
    date_range_start: Optional[str] = None
    date_range_end: Optional[str] = None
    synthetic_records_count: int
    storage_mode: str
    persistent: bool


class HotspotResponse(BaseModel):
    hotspot_id: str
    name: str
    state: str
    district: str
    latitude: float
    longitude: float
    accident_count: int
    total_fatalities: int
    total_injuries: int
    total_vehicles: int
    severity_distribution: Dict[str, int]
    dominant_severity: str
    accident_types: List[CategoryCount]
    main_causes: List[CategoryCount]
    road_types: List[CategoryCount]
    weather_distribution: List[CategoryCount]
    date_range_start: Optional[str] = None
    date_range_end: Optional[str] = None
    warning_radius: int
    cluster_radius_km: float
    source: str
    record_status: str
    is_synthetic: bool
    accident_ids: List[str]


class HotspotListResponse(BaseModel):
    hotspots: List[HotspotResponse]
    total_hotspots: int
    total_accidents_included: int
    excluded_without_coordinates: int
    cluster_radius_km: float
    storage_mode: str
    persistent: bool
    provenance_note: str
