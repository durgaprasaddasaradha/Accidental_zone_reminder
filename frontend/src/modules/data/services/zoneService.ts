/**
 * Accident Zone Data Service
 * 
 * ARCHITECTURE RULE:
 * This service communicates exclusively with the FastAPI backend (/api/zones).
 * Supabase is NEVER accessed directly from the client.
 */

import { apiUrl } from '../../../config/api';
import { AccidentZone, ZoneListResponse, ZoneQueryParams, ZoneStats } from '../types/zone';

export interface DemoZone {
  id: string;
  name: string;
  state: string;
  district: string;
  highway: string;
  latitude: number;
  longitude: number;
  severity: number;
  warning_radius: number;
  is_demo: boolean;
}

export interface DemoZoneListResponse {
  demo: boolean;
  source: string;
  count: number;
  zones: DemoZone[];
}

export const zoneService = {
  /**
   * Retrieves active accident black-spot zones with optional filters.
   */
  async fetchZones(params: ZoneQueryParams = {}): Promise<ZoneListResponse> {
    const searchParams = new URLSearchParams();

    if (params.state) {
      searchParams.append('state', params.state);
    }
    if (params.district) {
      searchParams.append('district', params.district);
    }
    if (params.has_coordinates !== undefined) {
      searchParams.append('has_coordinates', String(params.has_coordinates));
    }
    if (params.limit !== undefined) {
      searchParams.append('limit', String(params.limit));
    }
    if (params.offset !== undefined) {
      searchParams.append('offset', String(params.offset));
    }

    const queryString = searchParams.toString();
    const url = apiUrl(`/api/zones${queryString ? `?${queryString}` : ''}`);

    const response = await fetch(url, {
      headers: {
        'Accept': 'application/json',
      },
    });

    if (!response.ok) {
      const errorText = await response.text();
      throw new Error(`Failed to fetch zones (${response.status}): ${errorText}`);
    }

    return response.json();
  },

  /**
   * Retrieves simulated Demo GPS zones for proximity alert demonstration.
   */
  async fetchDemoZones(): Promise<DemoZoneListResponse> {
    const url = apiUrl('/api/demo-zones');
    const response = await fetch(url, {
      headers: {
        'Accept': 'application/json',
      },
    });

    if (!response.ok) {
      throw new Error(`Demo GPS API returned ${response.status}`);
    }

    return response.json();
  },

  /**
   * Retrieves a single accident zone by its identifier.
   */
  async fetchZoneById(id: string): Promise<AccidentZone> {
    const url = apiUrl(`/api/zones/${encodeURIComponent(id)}`);
    const response = await fetch(url, {
      headers: {
        'Accept': 'application/json',
      },
    });

    if (!response.ok) {
      const errorText = await response.text();
      throw new Error(`Failed to fetch zone details (${response.status}): ${errorText}`);
    }

    return response.json();
  },

  /**
   * Retrieves aggregated summary statistics for accident black spots.
   */
  async fetchZoneStats(): Promise<ZoneStats> {
    const url = apiUrl('/api/zones/stats');
    const response = await fetch(url, {
      headers: {
        'Accept': 'application/json',
      },
    });

    if (!response.ok) {
      const errorText = await response.text();
      throw new Error(`Failed to fetch zone statistics (${response.status}): ${errorText}`);
    }

    return response.json();
  },
};
