/**
 * Accident Records & Hotspot Analytics Service
 * Communicates strictly with the FastAPI backend (/api/accidents/*).
 */

import { apiUrl } from '../../../config/api';
import {
  AccidentQueryParams,
  AccidentRecord,
  AccidentRecordListResponse,
  AccidentStatsResponse,
  HotspotListResponse,
} from '../types/accident';

function buildQuery(params: AccidentQueryParams = {}): string {
  const sp = new URLSearchParams();
  if (params.state) sp.append('state', params.state);
  if (params.district) sp.append('district', params.district);
  if (params.severity) sp.append('severity', params.severity);
  if (params.source) sp.append('source', params.source);
  if (params.start_date) sp.append('start_date', params.start_date);
  if (params.end_date) sp.append('end_date', params.end_date);
  if (params.has_coordinates !== undefined) {
    sp.append('has_coordinates', String(params.has_coordinates));
  }
  if (params.limit !== undefined) sp.append('limit', String(params.limit));
  if (params.offset !== undefined) sp.append('offset', String(params.offset));
  if (params.radius_km !== undefined) sp.append('radius_km', String(params.radius_km));
  const qs = sp.toString();
  return qs ? `?${qs}` : '';
}

export const accidentService = {
  async fetchRecords(params: AccidentQueryParams = {}): Promise<AccidentRecordListResponse> {
    const response = await fetch(apiUrl(`/api/accidents${buildQuery(params)}`), {
      headers: { Accept: 'application/json' },
    });
    if (!response.ok) {
      const errorText = await response.text();
      throw new Error(`Failed to fetch accident records (${response.status}): ${errorText}`);
    }
    return response.json();
  },

  async fetchRecordById(accidentId: string): Promise<AccidentRecord> {
    const response = await fetch(
      apiUrl(`/api/accidents/${encodeURIComponent(accidentId)}`),
      { headers: { Accept: 'application/json' } }
    );
    if (!response.ok) {
      const errorText = await response.text();
      throw new Error(`Failed to fetch accident record (${response.status}): ${errorText}`);
    }
    return response.json();
  },

  async fetchHotspots(params: AccidentQueryParams = {}): Promise<HotspotListResponse> {
    const response = await fetch(apiUrl(`/api/accidents/hotspots${buildQuery(params)}`), {
      headers: { Accept: 'application/json' },
    });
    if (!response.ok) {
      const errorText = await response.text();
      throw new Error(`Failed to fetch accident hotspots (${response.status}): ${errorText}`);
    }
    return response.json();
  },

  async fetchStats(params: AccidentQueryParams = {}): Promise<AccidentStatsResponse> {
    const response = await fetch(apiUrl(`/api/accidents/stats${buildQuery(params)}`), {
      headers: { Accept: 'application/json' },
    });
    if (!response.ok) {
      const errorText = await response.text();
      throw new Error(`Failed to fetch accident statistics (${response.status}): ${errorText}`);
    }
    return response.json();
  },
};
