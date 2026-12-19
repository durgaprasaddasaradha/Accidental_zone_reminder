-- ==============================================================================
-- Migration: Add accident_records table (idempotent, non-destructive)
-- Preserves existing accident_zones table and all existing rows.
-- Target: Supabase PostgreSQL
-- ==============================================================================

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- 1. Create separate table for individual accident records
CREATE TABLE IF NOT EXISTS accident_records (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    accident_id VARCHAR(100) NOT NULL UNIQUE,
    accident_datetime TIMESTAMPTZ NOT NULL,
    state VARCHAR(100) NOT NULL,
    district_or_city VARCHAR(100) NOT NULL,
    latitude NUMERIC(10, 7),
    longitude NUMERIC(10, 7),
    road_type VARCHAR(100),
    accident_type VARCHAR(150),
    primary_cause VARCHAR(150),
    weather VARCHAR(100),
    severity VARCHAR(50) NOT NULL,
    vehicles_involved INTEGER,
    persons_injured INTEGER NOT NULL DEFAULT 0,
    persons_killed INTEGER NOT NULL DEFAULT 0,
    record_status VARCHAR(100) NOT NULL DEFAULT 'SYNTHETIC_DEMO_DATA',
    source VARCHAR(150) NOT NULL DEFAULT 'SYNTHETIC_DEMO_DATA',
    is_synthetic BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    updated_at TIMESTAMPTZ DEFAULT now() NOT NULL,

    -- Constraints
    CONSTRAINT chk_accident_records_latitude_range CHECK (
        latitude IS NULL OR (latitude >= -90.0 AND latitude <= 90.0)
    ),
    CONSTRAINT chk_accident_records_longitude_range CHECK (
        longitude IS NULL OR (longitude >= -180.0 AND longitude <= 180.0)
    ),
    CONSTRAINT chk_accident_records_vehicles_non_negative CHECK (
        vehicles_involved IS NULL OR vehicles_involved >= 0
    ),
    CONSTRAINT chk_accident_records_injured_non_negative CHECK (
        persons_injured >= 0
    ),
    CONSTRAINT chk_accident_records_killed_non_negative CHECK (
        persons_killed >= 0
    )
);

-- 2. Indexes for analytics, filtering, and spatial bounding-box queries
CREATE INDEX IF NOT EXISTS idx_accident_records_coords
    ON accident_records (latitude, longitude)
    WHERE latitude IS NOT NULL AND longitude IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_accident_records_state
    ON accident_records (state);

CREATE INDEX IF NOT EXISTS idx_accident_records_district
    ON accident_records (district_or_city);

CREATE INDEX IF NOT EXISTS idx_accident_records_datetime
    ON accident_records (accident_datetime DESC);

CREATE INDEX IF NOT EXISTS idx_accident_records_severity
    ON accident_records (severity);

CREATE INDEX IF NOT EXISTS idx_accident_records_source
    ON accident_records (source);

CREATE INDEX IF NOT EXISTS idx_accident_records_record_status
    ON accident_records (record_status);

-- 3. Automatic updated_at timestamp trigger
CREATE OR REPLACE FUNCTION update_accident_records_timestamp()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_update_accident_records_timestamp ON accident_records;
CREATE TRIGGER trg_update_accident_records_timestamp
    BEFORE UPDATE ON accident_records
    FOR EACH ROW
    EXECUTE FUNCTION update_accident_records_timestamp();

-- 4. Supabase Row Level Security (RLS) Configuration
ALTER TABLE accident_records ENABLE ROW LEVEL SECURITY;

-- Public read-only access for non-sensitive analytics/map reads via backend
DROP POLICY IF EXISTS "Allow public read-only access to accident records" ON accident_records;
CREATE POLICY "Allow public read-only access to accident records"
    ON accident_records
    FOR SELECT
    USING (true);

-- Full access restricted strictly to backend service role
DROP POLICY IF EXISTS "Allow service role full access to accident records" ON accident_records;
CREATE POLICY "Allow service role full access to accident records"
    ON accident_records
    FOR ALL
    TO service_role
    USING (true)
    WITH CHECK (true);
