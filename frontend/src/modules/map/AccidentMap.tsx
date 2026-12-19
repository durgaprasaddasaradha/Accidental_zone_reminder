import { useEffect, useMemo, useState } from "react";

import {
    MapContainer,
    TileLayer,
    Marker,
    Popup,
    Circle,
    useMap,
} from "react-leaflet";

import L from "leaflet";

import "leaflet/dist/leaflet.css";

import { zoneService, DemoZone } from "../data/services/zoneService";
import { accidentService } from "../data/services/accidentService";
import { AccidentHotspot } from "../data/types/accident";

interface CurrentLocation {
    latitude: number;
    longitude: number;
    accuracy: number;
}

interface AccidentZone {
    id: string;
    name: string;
    state: string;
    district: string;
    highway?: string;
    latitude: number | null;
    longitude: number | null;
    accident_count: number | null;
    fatalities: number | null;
    severity: string | number | null;
    official_priority?: string | null;
    warning_radius?: number;
    source?: string;
}

interface AccidentMapProps {
    currentLocation?: CurrentLocation | null;
}

interface ZoneWithDistance {
    zone: AccidentZone | DemoZone | AccidentHotspot;
    distance: number;
    kind: "official" | "demo" | "synthetic_hotspot";
}

const calculateDistance = (
    lat1: number,
    lon1: number,
    lat2: number,
    lon2: number
): number => {
    const earthRadiusKm = 6371;

    const dLat =
        ((lat2 - lat1) * Math.PI) / 180;

    const dLon =
        ((lon2 - lon1) * Math.PI) / 180;

    const a =
        Math.sin(dLat / 2) ** 2 +
        Math.cos((lat1 * Math.PI) / 180) *
        Math.cos((lat2 * Math.PI) / 180) *
        Math.sin(dLon / 2) ** 2;

    const c =
        2 *
        Math.atan2(
            Math.sqrt(a),
            Math.sqrt(1 - a)
        );

    return earthRadiusKm * c;
};

/*
 * Current driver location icon
 */
const currentLocationIcon = L.divIcon({
    className: "",
    html: `
        <div style="
            width: 20px;
            height: 20px;
            background: #2563eb;
            border: 4px solid white;
            border-radius: 50%;
            box-shadow: 0 0 0 4px rgba(37, 99, 235, 0.25);
        "></div>
    `,
    iconSize: [20, 20],
    iconAnchor: [10, 10],
});

/*
 * Real accident-zone icon
 */
const accidentIcon = L.divIcon({
    className: "",
    html: `
        <div style="
            width: 30px;
            height: 30px;
            background: #dc2626;
            border: 3px solid white;
            border-radius: 50%;
            color: white;
            font-weight: bold;
            font-size: 17px;
            display: flex;
            align-items: center;
            justify-content: center;
            box-shadow: 0 2px 8px rgba(0,0,0,0.3);
        ">!</div>
    `,
    iconSize: [30, 30],
    iconAnchor: [15, 15],
});

/*
 * Demo accident-zone icon
 */
const demoAccidentIcon = L.divIcon({
    className: "",
    html: `
        <div style="
            width: 30px;
            height: 30px;
            background: #9333ea;
            border: 3px solid white;
            border-radius: 50%;
            color: white;
            font-weight: bold;
            font-size: 16px;
            display: flex;
            align-items: center;
            justify-content: center;
            box-shadow: 0 2px 8px rgba(0,0,0,0.3);
        ">D</div>
    `,
    iconSize: [30, 30],
    iconAnchor: [15, 15],
});

/*
 * Synthetic demo hotspot cluster icon (shows accident count)
 */
const createHotspotIcon = (count: number, dominantSeverity: string) => {
    const bg =
        dominantSeverity === "Fatal"
            ? "#ea580c"
            : dominantSeverity === "Major"
                ? "#d97706"
                : "#ca8a04";
    return L.divIcon({
        className: "",
        html: `
            <div style="
                width: 34px;
                height: 34px;
                background: ${bg};
                border: 3px solid white;
                border-radius: 50%;
                color: white;
                font-weight: 800;
                font-size: 12px;
                display: flex;
                align-items: center;
                justify-content: center;
                box-shadow: 0 2px 10px rgba(0,0,0,0.35);
            ">${count}</div>
        `,
        iconSize: [34, 34],
        iconAnchor: [17, 17],
    });
};

/*
 * Map automatically follows the current driver location.
 */
function MapController({
    currentLocation,
}: {
    currentLocation?: CurrentLocation | null;
}) {
    const map = useMap();

    useEffect(() => {
        if (currentLocation) {
            map.setView(
                [
                    currentLocation.latitude,
                    currentLocation.longitude,
                ],
                14
            );
        }
    }, [currentLocation, map]);

    return null;
}

export default function AccidentMap({
    currentLocation,
}: AccidentMapProps) {
    const [zones, setZones] =
        useState<AccidentZone[]>([]);

    const [demoZones, setDemoZones] =
        useState<DemoZone[]>([]);

    const [hotspots, setHotspots] =
        useState<AccidentHotspot[]>([]);

    const [hotspotsMeta, setHotspotsMeta] = useState<{
        totalAccidents: number;
        storageMode: string;
        persistent: boolean;
    }>({
        totalAccidents: 0,
        storageMode: "UNKNOWN",
        persistent: false,
    });

    const [sourceFilter, setSourceFilter] = useState<
        "all" | "official" | "synthetic" | "demo_gps"
    >("all");

    const [stateFilter, setStateFilter] = useState("");

    const [loading, setLoading] =
        useState(true);

    const [error, setError] =
        useState<string | null>(null);

    /*
     * Load real zones + synthetic demo hotspots + demo GPS zones via API_BASE_URL.
     */
    useEffect(() => {
        const loadZones = async () => {
            try {
                setLoading(true);
                setError(null);

                const [zonesRes, demoRes, hotspotRes] = await Promise.allSettled([
                    zoneService.fetchZones({ limit: 500, offset: 0 }),
                    zoneService.fetchDemoZones(),
                    accidentService.fetchHotspots({ radius_km: 5 }),
                ]);

                const failures: string[] = [];

                if (zonesRes.status === "fulfilled") {
                    setZones(
                        Array.isArray(zonesRes.value.zones)
                            ? (zonesRes.value.zones as AccidentZone[])
                            : []
                    );
                } else {
                    setZones([]);
                    failures.push("official accident zones");
                }

                if (demoRes.status === "fulfilled") {
                    setDemoZones(
                        Array.isArray(demoRes.value.zones)
                            ? demoRes.value.zones
                            : []
                    );
                } else {
                    setDemoZones([]);
                    failures.push("demo GPS zones");
                }

                if (hotspotRes.status === "fulfilled") {
                    setHotspots(
                        Array.isArray(hotspotRes.value.hotspots)
                            ? hotspotRes.value.hotspots
                            : []
                    );
                    setHotspotsMeta({
                        totalAccidents: hotspotRes.value.total_accidents_included || 0,
                        storageMode: hotspotRes.value.storage_mode || "UNKNOWN",
                        persistent: Boolean(hotspotRes.value.persistent),
                    });
                } else {
                    setHotspots([]);
                    failures.push("synthetic accident hotspots");
                }

                if (failures.length > 0) {
                    setError(
                        `Some datasets could not be loaded: ${failures.join(", ")}.`
                    );
                }
            } catch (err) {
                console.error(err);

                setError(
                    "Unable to load accident zones."
                );
            } finally {
                setLoading(false);
            }
        };

        loadZones();
    }, []);

    const availableStates = useMemo(() => {
        const set = new Set<string>();
        zones.forEach((z) => z.state && set.add(z.state));
        hotspots.forEach((h) => h.state && set.add(h.state));
        demoZones.forEach((d) => d.state && set.add(d.state));
        return Array.from(set).sort();
    }, [zones, hotspots, demoZones]);

    /*
     * Real zones having coordinates (deduplicated by id).
     */
    const mappedZones = useMemo(() => {
        const seen = new Set<string>();
        return zones.filter((zone) => {
            if (zone.latitude === null || zone.longitude === null) return false;
            if (stateFilter && zone.state !== stateFilter) return false;
            if (sourceFilter !== "all" && sourceFilter !== "official") return false;
            const key = String(zone.id);
            if (seen.has(key)) return false;
            seen.add(key);
            return true;
        });
    }, [zones, stateFilter, sourceFilter]);

    /*
     * Real zones without coordinates.
     */
    const pendingZones = useMemo(
        () =>
            zones.filter(
                (zone) =>
                    zone.latitude === null ||
                    zone.longitude === null
            ),
        [zones]
    );

    const visibleHotspots = useMemo(() => {
        const seen = new Set<string>();
        return hotspots.filter((h) => {
            if (!Number.isFinite(h.latitude) || !Number.isFinite(h.longitude)) {
                return false;
            }
            if (stateFilter && h.state !== stateFilter) return false;
            if (sourceFilter !== "all" && sourceFilter !== "synthetic") return false;
            if (seen.has(h.hotspot_id)) return false;
            seen.add(h.hotspot_id);
            return true;
        });
    }, [hotspots, stateFilter, sourceFilter]);

    const visibleDemoZones = useMemo(() => {
        const seen = new Set<string>();
        return demoZones.filter((d) => {
            if (stateFilter && d.state !== stateFilter) return false;
            if (sourceFilter !== "all" && sourceFilter !== "demo_gps") return false;
            if (seen.has(d.id)) return false;
            seen.add(d.id);
            return true;
        });
    }, [demoZones, stateFilter, sourceFilter]);

    /*
     * All visible zones with coordinates for distance calculation.
     */
    const zonesWithDistance =
        useMemo<ZoneWithDistance[]>(() => {
            if (!currentLocation) {
                return [];
            }

            const realResults: ZoneWithDistance[] =
                mappedZones.map((zone) => ({
                    zone,
                    distance:
                        calculateDistance(
                            currentLocation.latitude,
                            currentLocation.longitude,
                            Number(zone.latitude),
                            Number(zone.longitude)
                        ),
                    kind: "official",
                }));

            const demoResults: ZoneWithDistance[] =
                visibleDemoZones.map((zone) => ({
                    zone,
                    distance:
                        calculateDistance(
                            currentLocation.latitude,
                            currentLocation.longitude,
                            zone.latitude,
                            zone.longitude
                        ),
                    kind: "demo",
                }));

            const hotspotResults: ZoneWithDistance[] =
                visibleHotspots.map((hotspot) => ({
                    zone: hotspot,
                    distance: calculateDistance(
                        currentLocation.latitude,
                        currentLocation.longitude,
                        hotspot.latitude,
                        hotspot.longitude
                    ),
                    kind: "synthetic_hotspot",
                }));

            return [
                ...realResults,
                ...demoResults,
                ...hotspotResults,
            ].sort(
                (a, b) =>
                    a.distance -
                    b.distance
            );
        }, [
            currentLocation,
            mappedZones,
            visibleDemoZones,
            visibleHotspots,
        ]);

    /*
     * Nearest zone.
     */
    const nearestZone =
        zonesWithDistance[0] ?? null;

    /*
     * Distance to nearest zone.
     */
    const nearestDistance =
        nearestZone?.distance ?? null;

    return (
        <div className="space-y-4">

            {/* Live Safety Information */}
            {currentLocation && (
                <div className="bg-white rounded-xl border border-indigo-200 p-5">

                    <div className="flex items-center gap-3 mb-4">

                        <div className="w-10 h-10 rounded-lg bg-indigo-50 text-indigo-600 flex items-center justify-center">

                            <span className="text-xl">
                                📍
                            </span>

                        </div>

                        <div>

                            <h2 className="text-lg font-bold text-slate-900">
                                Live Safety Information
                            </h2>

                            <p className="text-sm text-slate-500">
                                Nearest known accident-prone location
                            </p>

                        </div>

                    </div>

                    {nearestZone ? (
                        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">

                            {/* Current Location */}
                            <div className="rounded-lg bg-slate-50 p-4">

                                <p className="text-sm font-semibold text-slate-500">
                                    YOUR CURRENT LOCATION
                                </p>

                                <p className="font-bold text-slate-900 mt-2">
                                    {currentLocation.latitude.toFixed(
                                        6
                                    )}
                                    ,{" "}
                                    {currentLocation.longitude.toFixed(
                                        6
                                    )}
                                </p>

                                <p className="text-sm text-slate-500 mt-1">
                                    GPS accuracy:{" "}
                                    {Math.round(
                                        currentLocation.accuracy
                                    )}{" "}
                                    m
                                </p>

                            </div>

                            {/* Nearest Zone */}
                            <div
                                className={
                                    nearestZone.kind === "demo"
                                        ? "rounded-lg bg-purple-50 border border-purple-200 p-4"
                                        : nearestZone.kind === "synthetic_hotspot"
                                            ? "rounded-lg bg-orange-50 border border-orange-200 p-4"
                                            : "rounded-lg bg-amber-50 border border-amber-200 p-4"
                                }
                            >

                                <div className="flex items-center gap-2 flex-wrap">

                                    <p
                                        className={
                                            nearestZone.kind === "demo"
                                                ? "text-sm font-semibold text-purple-700"
                                                : nearestZone.kind === "synthetic_hotspot"
                                                    ? "text-sm font-semibold text-orange-700"
                                                    : "text-sm font-semibold text-amber-700"
                                        }
                                    >
                                        NEAREST ACCIDENT ZONE
                                    </p>

                                    {nearestZone.kind === "demo" && (
                                        <span className="rounded-full bg-purple-100 px-2 py-1 text-xs font-bold text-purple-700">
                                            DEMO GPS
                                        </span>
                                    )}

                                    {nearestZone.kind === "synthetic_hotspot" && (
                                        <span className="rounded-full bg-orange-100 px-2 py-1 text-xs font-bold text-orange-700">
                                            SYNTHETIC_DEMO_DATA
                                        </span>
                                    )}

                                </div>

                                <p className="font-bold text-slate-900 mt-2">
                                    {nearestZone.zone.name}
                                </p>

                                <p className="text-sm text-slate-600 mt-1">
                                    {nearestZone.zone.district},{" "}
                                    {nearestZone.zone.state}
                                </p>

                                {nearestDistance !==
                                    null && (
                                        <p className="text-2xl font-extrabold text-indigo-700 mt-3">

                                            {nearestDistance <
                                                1
                                                ? `${Math.round(
                                                    nearestDistance *
                                                    1000
                                                )} m`
                                                : `${nearestDistance.toFixed(
                                                    2
                                                )} km`}

                                        </p>
                                    )}

                                <p className="text-xs text-slate-500">
                                    Distance from current location
                                </p>

                            </div>

                        </div>
                    ) : (
                        <div className="rounded-lg bg-amber-50 border border-amber-200 p-4">

                            <p className="font-semibold text-amber-800">
                                No mapped accident zones are available for distance calculation.
                            </p>

                        </div>
                    )}

                </div>
            )}

            {/* Statistics */}
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">

                {/* Real zones */}
                <div className="bg-white rounded-xl border border-slate-200 p-5">
                    <p className="text-sm text-slate-500">
                        Official 2024 Zones
                    </p>
                    <p className="text-2xl font-bold text-slate-900 mt-1">
                        {zones.length}
                    </p>
                </div>

                {/* Synthetic hotspots */}
                <div className="bg-white rounded-xl border border-orange-200 p-5">
                    <p className="text-sm text-orange-700">
                        Synthetic Hotspots
                    </p>
                    <p className="text-2xl font-bold text-orange-600 mt-1">
                        {visibleHotspots.length}
                    </p>
                    <p className="text-xs text-slate-400 mt-1">
                        {hotspotsMeta.totalAccidents} demo records
                    </p>
                </div>

                {/* Demo zones */}
                <div className="bg-white rounded-xl border border-purple-200 p-5">
                    <p className="text-sm text-purple-600">
                        Demo GPS Zones
                    </p>
                    <p className="text-2xl font-bold text-purple-600 mt-1">
                        {visibleDemoZones.length}
                    </p>
                </div>

                {/* Mapped */}
                <div className="bg-white rounded-xl border border-slate-200 p-5">
                    <p className="text-sm text-slate-500">
                        Mapped Official Zones
                    </p>
                    <p className="text-2xl font-bold text-green-600 mt-1">
                        {mappedZones.length}
                    </p>
                </div>

                {/* Pending */}
                <div className="bg-white rounded-xl border border-slate-200 p-5">
                    <p className="text-sm text-slate-500">
                        Coordinates Pending
                    </p>
                    <p className="text-2xl font-bold text-slate-600 mt-1">
                        {pendingZones.length}
                    </p>
                </div>

            </div>

            {!loading && !hotspotsMeta.persistent && (
                <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-800">
                    <strong>Storage mode: {hotspotsMeta.storageMode}.</strong>{" "}
                    Supabase is not configured — synthetic records and zones are loaded from temporary in-memory fallback storage.
                </div>
            )}

            {/* Legend & Filters */}
            <div className="bg-white rounded-xl border border-slate-200 p-4 flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">

                <div className="flex flex-wrap gap-5 text-sm">

                    <div className="flex items-center gap-2">
                        <span className="w-3 h-3 rounded-full bg-red-600" />
                        <span>Official Black Spot</span>
                    </div>

                    <div className="flex items-center gap-2">
                        <span className="w-3 h-3 rounded-full bg-orange-600" />
                        <span>Synthetic Demo Hotspot</span>
                    </div>

                    <div className="flex items-center gap-2">
                        <span className="w-3 h-3 rounded-full bg-purple-600" />
                        <span>Demo GPS Zone</span>
                    </div>

                    <div className="flex items-center gap-2">
                        <span className="w-3 h-3 rounded-full bg-blue-600" />
                        <span>Current Location</span>
                    </div>

                </div>

                <div className="flex flex-wrap gap-3">
                    <select
                        value={sourceFilter}
                        onChange={(e) =>
                            setSourceFilter(
                                e.target.value as "all" | "official" | "synthetic" | "demo_gps"
                            )
                        }
                        className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm bg-white"
                    >
                        <option value="all">All Sources</option>
                        <option value="official">Official 2024 Zones</option>
                        <option value="synthetic">Synthetic Demo Hotspots</option>
                        <option value="demo_gps">Demo GPS Zones</option>
                    </select>

                    <select
                        value={stateFilter}
                        onChange={(e) => setStateFilter(e.target.value)}
                        className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm bg-white"
                    >
                        <option value="">All States</option>
                        {availableStates.map((st) => (
                            <option key={st} value={st}>
                                {st}
                            </option>
                        ))}
                    </select>
                </div>

            </div>

            {/* Map */}
            <div className="bg-white rounded-xl border border-slate-200 overflow-hidden">

                <MapContainer
                    center={[
                        20.5937,
                        78.9629,
                    ]}
                    zoom={5}
                    scrollWheelZoom={true}
                    style={{
                        height: "600px",
                        width: "100%",
                    }}
                >

                    <TileLayer
                        attribution="&copy; OpenStreetMap contributors"
                        url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
                    />

                    <MapController
                        currentLocation={
                            currentLocation
                        }
                    />

                    {/* ========================= */}
                    {/* REAL ACCIDENT ZONES       */}
                    {/* ========================= */}

                    {mappedZones.map(
                        (zone) => (
                            <div
                                key={`real-${zone.id}`}
                            >

                                <Marker
                                    position={[
                                        Number(
                                            zone.latitude
                                        ),
                                        Number(
                                            zone.longitude
                                        ),
                                    ]}
                                    icon={
                                        accidentIcon
                                    }
                                >

                                    <Popup>

                                        <div className="space-y-2">

                                            <h3 className="font-bold text-red-700">
                                                {zone.name}
                                            </h3>

                                            <p>
                                                <strong>
                                                    District:
                                                </strong>{" "}
                                                {zone.district}
                                            </p>

                                            <p>
                                                <strong>
                                                    State:
                                                </strong>{" "}
                                                {zone.state}
                                            </p>

                                            {zone.highway && (
                                                <p>
                                                    <strong>
                                                        Highway:
                                                    </strong>{" "}
                                                    {zone.highway}
                                                </p>
                                            )}

                                            <p>
                                                <strong>
                                                    Severity:
                                                </strong>{" "}
                                                {zone.severity}
                                            </p>

                                            <p>
                                                <strong>
                                                    Accidents:
                                                </strong>{" "}
                                                {zone.accident_count}
                                            </p>

                                            <p>
                                                <strong>
                                                    Fatalities:
                                                </strong>{" "}
                                                {zone.fatalities}
                                            </p>

                                            {zone.official_priority && (
                                                <p>
                                                    <strong>
                                                        Priority:
                                                    </strong>{" "}
                                                    {zone.official_priority}
                                                </p>
                                            )}

                                            {zone.warning_radius && (
                                                <p>
                                                    <strong>
                                                        Warning Radius:
                                                    </strong>{" "}
                                                    {zone.warning_radius}{" "}
                                                    m
                                                </p>
                                            )}

                                            {zone.source && (
                                                <p>
                                                    <strong>
                                                        Source:
                                                    </strong>{" "}
                                                    {zone.source}
                                                </p>
                                            )}

                                        </div>

                                    </Popup>

                                </Marker>

                                <Circle
                                    center={[
                                        Number(
                                            zone.latitude
                                        ),
                                        Number(
                                            zone.longitude
                                        ),
                                    ]}
                                    radius={
                                        zone.warning_radius ||
                                        500
                                    }
                                    pathOptions={{
                                        color: "red",
                                        fillColor: "red",
                                        fillOpacity: 0.08,
                                        weight: 1,
                                    }}
                                />

                            </div>
                        )
                    )}

                    {/* ========================= */}
                    {/* DEMO GPS ZONES            */}
                    {/* ========================= */}

                    {visibleDemoZones.map(
                        (zone) => (
                            <div
                                key={`demo-${zone.id}`}
                            >

                                <Marker
                                    position={[
                                        zone.latitude,
                                        zone.longitude,
                                    ]}
                                    icon={
                                        demoAccidentIcon
                                    }
                                >

                                    <Popup>

                                        <div className="space-y-2">

                                            <div className="flex items-center gap-2">

                                                <h3 className="font-bold text-purple-700">
                                                    {zone.name}
                                                </h3>

                                                <span className="rounded-full bg-purple-100 px-2 py-1 text-xs font-bold text-purple-700">
                                                    DEMO
                                                </span>

                                            </div>

                                            <p>
                                                <strong>
                                                    District:
                                                </strong>{" "}
                                                {zone.district}
                                            </p>

                                            <p>
                                                <strong>
                                                    State:
                                                </strong>{" "}
                                                {zone.state}
                                            </p>

                                            <p>
                                                <strong>
                                                    Highway:
                                                </strong>{" "}
                                                {zone.highway}
                                            </p>

                                            <p>
                                                <strong>
                                                    Severity:
                                                </strong>{" "}
                                                {zone.severity}
                                            </p>

                                            <p>
                                                <strong>
                                                    Warning Radius:
                                                </strong>{" "}
                                                {zone.warning_radius}{" "}
                                                m
                                            </p>

                                            <p className="text-xs text-purple-600 font-semibold">
                                                DEMO ONLY — NOT OFFICIAL COORDINATES
                                            </p>

                                        </div>

                                    </Popup>

                                </Marker>

                                <Circle
                                    center={[
                                        zone.latitude,
                                        zone.longitude,
                                    ]}
                                    radius={
                                        zone.warning_radius
                                    }
                                    pathOptions={{
                                        color: "purple",
                                        fillColor: "purple",
                                        fillOpacity: 0.08,
                                        weight: 1,
                                        dashArray: "6 6",
                                    }}
                                />

                            </div>
                        )
                    )}

                    {/* ========================= */}
                    {/* SYNTHETIC DEMO HOTSPOTS   */}
                    {/* ========================= */}

                    {visibleHotspots.map((hotspot) => (
                        <div key={`hotspot-${hotspot.hotspot_id}`}>
                            <Marker
                                position={[hotspot.latitude, hotspot.longitude]}
                                icon={createHotspotIcon(
                                    hotspot.accident_count,
                                    hotspot.dominant_severity
                                )}
                            >
                                <Popup>
                                    <div className="space-y-1.5 text-xs min-w-[210px]">
                                        <div className="flex items-center gap-2 flex-wrap">
                                            <h3 className="font-bold text-sm text-orange-700">
                                                {hotspot.name}
                                            </h3>
                                            <span className="rounded-full bg-orange-100 px-2 py-0.5 text-[10px] font-bold text-orange-800">
                                                {hotspot.record_status}
                                            </span>
                                        </div>
                                        <p className="text-[11px] font-semibold text-orange-700 bg-orange-50 border border-orange-200 rounded px-2 py-1">
                                            Synthetic demo data — NOT verified government records
                                        </p>
                                        <p>
                                            <strong>Location:</strong> {hotspot.district}, {hotspot.state}
                                        </p>
                                        <p>
                                            <strong>Accidents:</strong> {hotspot.accident_count} &middot;{" "}
                                            <strong>Fatalities:</strong> {hotspot.total_fatalities} &middot;{" "}
                                            <strong>Injuries:</strong> {hotspot.total_injuries}
                                        </p>
                                        <p>
                                            <strong>Severity:</strong>{" "}
                                            Fatal {hotspot.severity_distribution.Fatal ?? 0}, Major{" "}
                                            {hotspot.severity_distribution.Major ?? 0}, Minor{" "}
                                            {hotspot.severity_distribution.Minor ?? 0}
                                        </p>
                                        {hotspot.accident_types.length > 0 && (
                                            <p>
                                                <strong>Top Types:</strong>{" "}
                                                {hotspot.accident_types
                                                    .slice(0, 2)
                                                    .map((t) => `${t.label} (${t.count})`)
                                                    .join(", ")}
                                            </p>
                                        )}
                                        {hotspot.main_causes.length > 0 && (
                                            <p>
                                                <strong>Main Causes:</strong>{" "}
                                                {hotspot.main_causes
                                                    .slice(0, 2)
                                                    .map((c) => `${c.label} (${c.count})`)
                                                    .join(", ")}
                                            </p>
                                        )}
                                        <p>
                                            <strong>Centroid:</strong>{" "}
                                            {hotspot.latitude.toFixed(5)}, {hotspot.longitude.toFixed(5)}
                                        </p>
                                        {hotspot.date_range_start && hotspot.date_range_end && (
                                            <p>
                                                <strong>Period:</strong> {hotspot.date_range_start} to{" "}
                                                {hotspot.date_range_end}
                                            </p>
                                        )}
                                    </div>
                                </Popup>
                            </Marker>

                            <Circle
                                center={[hotspot.latitude, hotspot.longitude]}
                                radius={hotspot.warning_radius || 1000}
                                pathOptions={{
                                    color: "#ea580c",
                                    fillColor: "#fb923c",
                                    fillOpacity: 0.12,
                                    weight: 1.5,
                                    dashArray: "4 4",
                                }}
                            />
                        </div>
                    ))}

                    {/* ========================= */}
                    {/* CURRENT DRIVER LOCATION   */}
                    {/* ========================= */}

                    {currentLocation && (
                        <>
                            <Marker
                                position={[
                                    currentLocation.latitude,
                                    currentLocation.longitude,
                                ]}
                                icon={
                                    currentLocationIcon
                                }
                            >

                                <Popup>

                                    <div>

                                        <h3 className="font-bold text-blue-700">
                                            📍 Your Current Location
                                        </h3>

                                        <p className="mt-2">
                                            <strong>
                                                Latitude:
                                            </strong>{" "}
                                            {currentLocation.latitude.toFixed(
                                                6
                                            )}
                                        </p>

                                        <p>
                                            <strong>
                                                Longitude:
                                            </strong>{" "}
                                            {currentLocation.longitude.toFixed(
                                                6
                                            )}
                                        </p>

                                        <p>
                                            <strong>
                                                Accuracy:
                                            </strong>{" "}
                                            {Math.round(
                                                currentLocation.accuracy
                                            )}{" "}
                                            m
                                        </p>

                                    </div>

                                </Popup>

                            </Marker>

                            <Circle
                                center={[
                                    currentLocation.latitude,
                                    currentLocation.longitude,
                                ]}
                                radius={
                                    currentLocation.accuracy
                                }
                                pathOptions={{
                                    color: "#2563eb",
                                    fillColor: "#2563eb",
                                    fillOpacity: 0.08,
                                    weight: 1,
                                }}
                            />
                        </>
                    )}

                </MapContainer>

            </div>

            {/* GPS status */}
            <div className="bg-white rounded-xl border border-slate-200 p-4">

                {currentLocation ? (
                    <div className="flex items-center gap-3">

                        <span className="w-3 h-3 rounded-full bg-blue-600 animate-pulse" />

                        <div>

                            <p className="font-semibold text-slate-900">
                                GPS Location Active
                            </p>

                            <p className="text-sm text-slate-500">

                                {currentLocation.latitude.toFixed(
                                    6
                                )}
                                ,{" "}
                                {currentLocation.longitude.toFixed(
                                    6
                                )}

                                {" • "}

                                Accuracy:{" "}
                                {Math.round(
                                    currentLocation.accuracy
                                )}{" "}
                                m

                            </p>

                        </div>

                    </div>
                ) : (
                    <div className="text-sm text-slate-500">

                        GPS location not active.
                        Start a ride from Safety Monitor.

                    </div>
                )}

            </div>

            {loading && (
                <div className="text-sm text-slate-500">
                    Loading accident zones...
                </div>
            )}

            {error && (
                <div className="rounded-lg bg-red-50 border border-red-200 p-4 text-red-700">
                    {error}
                </div>
            )}

        </div>
    );
}