/**
 * TypeScript types for individual accident records, hotspots, and analytics.
 * Matches backend Pydantic schemas in api/schemas/accident_record.py
 */

export interface AccidentRecord {
  id?: string | null;
  accident_id: string;
  accident_datetime: string;
  state: string;
  district_or_city: string;
  latitude: number | null;
  longitude: number | null;
  road_type: string | null;
  accident_type: string | null;
  primary_cause: string | null;
  weather: string | null;
  severity: string;
  vehicles_involved: number | null;
  persons_injured: number;
  persons_killed: number;
  record_status: string;
  source: string;
  is_synthetic: boolean;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface AccidentRecordListResponse {
  records: AccidentRecord[];
  total: number;
  limit: number;
  offset: number;
  storage_mode: string;
  persistent: boolean;
  synthetic_data_present: boolean;
}

export interface CategoryCount {
  label: string;
  count: number;
}

export interface StateAccidentBreakdown {
  state: string;
  accident_count: number;
  fatalities: number;
  injuries: number;
  vehicles_involved: number;
  fatal_accidents: number;
  major_accidents: number;
  minor_accidents: number;
}

export interface DistrictAccidentBreakdown {
  state: string;
  district_or_city: string;
  accident_count: number;
  fatalities: number;
  injuries: number;
}

export interface MonthlyAccidentTrend {
  month: string;
  accident_count: number;
  fatalities: number;
  injuries: number;
}

export interface AccidentStatsResponse {
  total_records: number;
  records_with_coordinates: number;
  records_without_coordinates: number;
  total_fatalities: number;
  total_injuries: number;
  total_vehicles_involved: number;
  states_count: number;
  districts_count: number;
  hotspot_count: number;
  states_represented: string[];
  sources_represented: string[];
  severity_distribution: Record<string, number>;
  state_breakdown: StateAccidentBreakdown[];
  district_breakdown: DistrictAccidentBreakdown[];
  accident_types: CategoryCount[];
  primary_causes: CategoryCount[];
  weather_distribution: CategoryCount[];
  road_types: CategoryCount[];
  monthly_trend: MonthlyAccidentTrend[];
  date_range_start: string | null;
  date_range_end: string | null;
  synthetic_records_count: number;
  storage_mode: string;
  persistent: boolean;
}

export interface AccidentHotspot {
  hotspot_id: string;
  name: string;
  state: string;
  district: string;
  latitude: number;
  longitude: number;
  accident_count: number;
  total_fatalities: number;
  total_injuries: number;
  total_vehicles: number;
  severity_distribution: Record<string, number>;
  dominant_severity: string;
  accident_types: CategoryCount[];
  main_causes: CategoryCount[];
  road_types: CategoryCount[];
  weather_distribution: CategoryCount[];
  date_range_start: string | null;
  date_range_end: string | null;
  warning_radius: number;
  cluster_radius_km: number;
  source: string;
  record_status: string;
  is_synthetic: boolean;
  accident_ids: string[];
}

export interface HotspotListResponse {
  hotspots: AccidentHotspot[];
  total_hotspots: number;
  total_accidents_included: number;
  excluded_without_coordinates: number;
  cluster_radius_km: number;
  storage_mode: string;
  persistent: boolean;
  provenance_note: string;
}

export interface AccidentQueryParams {
  state?: string;
  district?: string;
  severity?: string;
  source?: string;
  start_date?: string;
  end_date?: string;
  has_coordinates?: boolean;
  limit?: number;
  offset?: number;
  radius_km?: number;
}
