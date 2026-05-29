import { useEffect, useRef, useState } from "react";

import { APIProvider, InfoWindow, Map, Marker, useMap } from "@vis.gl/react-google-maps";

import { shipIconBase64 } from "./shipIcon";
import VesselTrack from "./VesselTrack";

const DEFAULT_CENTER = { lat: 6.2, lng: 1.4 };
const STONE_ICE_MAP_STYLES = [
  {
    elementType: "geometry",
    stylers: [{ color: "#f0ece4" }],
  },
  {
    elementType: "labels.text.fill",
    stylers: [{ color: "#5e6a73" }],
  },
  {
    elementType: "labels.text.stroke",
    stylers: [{ color: "#f7f3ed" }],
  },
  {
    featureType: "administrative.land_parcel",
    stylers: [{ visibility: "off" }],
  },
  {
    featureType: "administrative.neighborhood",
    stylers: [{ visibility: "off" }],
  },
  {
    featureType: "poi",
    stylers: [{ visibility: "off" }],
  },
  {
    featureType: "poi.park",
    elementType: "geometry",
    stylers: [{ color: "#ebe5db" }],
  },
  {
    featureType: "poi.park",
    elementType: "labels.text.fill",
    stylers: [{ color: "#7b8478" }],
  },
  {
    featureType: "road",
    elementType: "geometry",
    stylers: [{ color: "#e8e0d2" }],
  },
  {
    featureType: "road",
    elementType: "labels.icon",
    stylers: [{ visibility: "off" }],
  },
  {
    featureType: "road.local",
    elementType: "geometry",
    stylers: [{ color: "#eee8de" }],
  },
  {
    featureType: "road.arterial",
    elementType: "geometry",
    stylers: [{ color: "#e7d9af" }],
  },
  {
    featureType: "road.highway",
    elementType: "geometry",
    stylers: [{ color: "#e2d2ad" }],
  },
  {
    featureType: "road.highway",
    elementType: "geometry.stroke",
    stylers: [{ color: "#d2c099" }],
  },
  {
    featureType: "road.highway",
    elementType: "labels.text.fill",
    stylers: [{ color: "#6a7076" }],
  },
  {
    featureType: "transit",
    stylers: [{ visibility: "off" }],
  },
  {
    featureType: "water",
    elementType: "geometry",
    stylers: [{ color: "#d4e4f0" }],
  },
  {
    featureType: "water",
    elementType: "labels.text.fill",
    stylers: [{ color: "#677985" }],
  },
];

function formatNumber(value, suffix = "") {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return "--";
  }
  return `${value}${suffix}`;
}

function freshnessLabel(hours) {
  if (hours === null || hours === undefined || Number.isNaN(hours)) {
    return "No recent AIS";
  }
  if (hours < 1) {
    return `${Math.round(hours * 60)}m old`;
  }
  return `${hours.toFixed(1)}h old`;
}

function formatDateTime(value) {
  if (!value) {
    return "Unknown";
  }
  return new Date(value).toLocaleString();
}

function formatCoordinates(position) {
  if (!position) {
    return "--";
  }
  return `${position.latitude.toFixed(3)}, ${position.longitude.toFixed(3)}`;
}

function routeLabel(vessel) {
  return vessel.schedule_destination_text ?? vessel.destination_text ?? vessel.nearest_port?.name ?? "Destination pending";
}

function markerColor(vessel) {
  if (vessel.anomalies?.length) {
    return "#c6554c";
  }
  if (vessel.location_mode === "live") {
    return "#1b365d";
  }
  if (vessel.location_mode === "estimated") {
    return "#a78b71";
  }
  return "#6f7c84";
}

function markerSvg(vessel, selected) {
  const color = markerColor(vessel);
  const heading = Number.isFinite(vessel.heading_degrees) ? vessel.heading_degrees : 0;
  const halo = vessel.anomalies?.length ? "#dc2626" : selected ? "#1b365d" : "#d6d0c6";
  const scale = selected ? 1.08 : 1;
  const r = selected ? 17.5 : 14.5;
  const imgR = r - 1.5;
  
  return encodeURIComponent(`
    <svg xmlns="http://www.w3.org/2000/svg" width="${56 * scale}" height="${56 * scale}" viewBox="0 0 56 56">
      <defs>
        <filter id="shadow" x="-50%" y="-50%" width="200%" height="200%">
          <feDropShadow dx="0" dy="5" stdDeviation="4" flood-color="#64748b" flood-opacity="0.22"/>
        </filter>
        <clipPath id="circle-clip">
          <circle cx="28" cy="28" r="${imgR}" />
        </clipPath>
      </defs>
      <g filter="url(#shadow)">
        <ellipse cx="28" cy="38" rx="11" ry="5.5" fill="#71808a" fill-opacity="0.18"/>
        <circle cx="28" cy="28" r="${r}" fill="#faf7f1" fill-opacity="${selected ? 0.98 : 0.92}" stroke="${halo}" stroke-width="${selected ? 1.6 : 1.1}"/>
        
        <image href="${shipIconBase64}" x="${28 - imgR}" y="${28 - imgR}" width="${imgR * 2}" height="${imgR * 2}" preserveAspectRatio="xMidYMid slice" clip-path="url(#circle-clip)" />
        
        <g transform="translate(28 28) rotate(${heading})">
          <path d="M0 -${r + 4} L4 -${r - 1} L-4 -${r - 1} Z" fill="${color}" stroke="#fffdf8" stroke-width="1" stroke-linejoin="round"/>
        </g>
        
        ${vessel.anomalies?.length ? '<circle cx="41" cy="15" r="4.5" fill="#dc2626" stroke="#faf7f1" stroke-width="1.4"/>' : ""}
      </g>
    </svg>
  `);
}

function markerPosition(vessel) {
  if (!vessel || !vessel.position) {
    return null;
  }
  return {
    lat: vessel.position.latitude,
    lng: vessel.position.longitude,
  };
}

function MapCameraController({ vessel }) {
  const map = useMap();
  const lastSelectedRef = useRef(null);

  useEffect(() => {
    const position = markerPosition(vessel);
    if (!map || !vessel?.id || !position) {
      return;
    }
    if (lastSelectedRef.current === vessel.id) {
      return;
    }
    lastSelectedRef.current = vessel.id;
    map.panTo(position);
    if ((map.getZoom() ?? 0) < 4) {
      map.setZoom(5);
    }
  }, [map, vessel]);

  return null;
}

function HoverCard({ vessel, onPointerEnter, onPointerLeave }) {
  return (
    <article className="map-hover-card" onMouseEnter={onPointerEnter} onMouseLeave={onPointerLeave}>
      <div className="map-hover-head">
        <div>
          <p className="eyebrow">Vessel preview</p>
          <h3>{vessel.schedule_vessel_name}</h3>
          <p className="map-hover-subtitle">
            {vessel.carrier} · {vessel.vessel_type ?? "Type pending"}
          </p>
        </div>
        <span className={`badge ${vessel.location_mode}`}>{vessel.location_mode}</span>
      </div>

      <div className="map-hover-grid">
        <div>
          <span>Destination</span>
          <strong>{routeLabel(vessel)}</strong>
        </div>
        <div>
          <span>Freshness</span>
          <strong>{freshnessLabel(vessel.position_freshness_hours)}</strong>
        </div>
        <div>
          <span>Source</span>
          <strong>{vessel.ais_source ?? vessel.location_mode ?? "--"}</strong>
        </div>
        <div>
          <span>Observed</span>
          <strong>{formatDateTime(vessel.position_observed_at)}</strong>
        </div>
        <div>
          <span>Speed / Heading</span>
          <strong>
            {formatNumber(vessel.speed_knots, " kn")} / {formatNumber(vessel.heading_degrees, "°")}
          </strong>
        </div>
        <div>
          <span>IMO / MMSI</span>
          <strong className="map-hover-mono">
            {vessel.vessel_imo ?? "--"} / {vessel.vessel_mmsi ?? "--"}
          </strong>
        </div>
        <div>
          <span>Coordinates</span>
          <strong className="map-hover-mono">{formatCoordinates(vessel.position)}</strong>
        </div>
        <div>
          <span>Nearest port</span>
          <strong>{vessel.nearest_port?.name ?? vessel.last_known_port?.name ?? "Unknown"}</strong>
        </div>
      </div>

      <div className="map-hover-detail-row">
        <span>ETA to Lagos</span>
        <strong>{vessel.eta_to_lagos?.eta ? formatDateTime(vessel.eta_to_lagos.eta) : "Unknown"}</strong>
      </div>
      <div className="map-hover-detail-row">
        <span>Track points</span>
        <strong>{vessel.full_track?.length ?? 0}</strong>
      </div>
      <div className="map-hover-detail-row">
        <span>Match rationale</span>
        <strong>{vessel.match_rationale || "No rationale recorded"}</strong>
      </div>

      <div className="map-hover-flags">
        <span>Flags</span>
        {vessel.anomalies?.length ? (
          <ul className="map-hover-flag-list">
            {vessel.anomalies.map((anomaly) => (
              <li key={anomaly.code}>{anomaly.label}</li>
            ))}
          </ul>
        ) : (
          <strong>No active flags</strong>
        )}
      </div>
    </article>
  );
}

export default function MapView({ apiKey, onSelect, selectedId, vessels }) {
  const [apiError, setApiError] = useState("");
  const [tilesLoaded, setTilesLoaded] = useState(false);
  const [hoveredId, setHoveredId] = useState(null);
  const markerRefs = useRef(new globalThis.Map());
  const hoverCloseTimerRef = useRef(null);
  const mappableVessels = vessels.filter((vessel) => vessel.position);
  const vesselsWithTrack = mappableVessels.filter((vessel) => (vessel.full_track?.length ?? 0) > 1);
  const selectedVessel = mappableVessels.find((vessel) => vessel.id === selectedId) ?? mappableVessels[0] ?? null;
  const hoveredVessel = mappableVessels.find((vessel) => vessel.id === hoveredId) ?? null;
  const hoveredMarker = hoveredVessel ? markerRefs.current.get(hoveredVessel.id) ?? null : null;

  useEffect(() => {
    if (hoveredId && !mappableVessels.some((vessel) => vessel.id === hoveredId)) {
      setHoveredId(null);
    }
  }, [hoveredId, mappableVessels]);

  useEffect(
    () => () => {
      if (hoverCloseTimerRef.current) {
        window.clearTimeout(hoverCloseTimerRef.current);
      }
    },
    [],
  );

  function cancelHoverClose() {
    if (hoverCloseTimerRef.current) {
      window.clearTimeout(hoverCloseTimerRef.current);
      hoverCloseTimerRef.current = null;
    }
  }

  function openHover(vesselId) {
    cancelHoverClose();
    setHoveredId(vesselId);
  }

  function scheduleHoverClose(vesselId) {
    cancelHoverClose();
    hoverCloseTimerRef.current = window.setTimeout(() => {
      setHoveredId((current) => (current === vesselId ? null : current));
      hoverCloseTimerRef.current = null;
    }, 180);
  }

  function closeHover() {
    cancelHoverClose();
    setHoveredId(null);
  }

  if (!apiKey) {
    return (
      <section className="map-card fallback-card" aria-label="Map unavailable">
        <div className="map-message">
          <p className="eyebrow">Map not available</p>
          <h2>Set up Google Maps to see the chart</h2>
          <p>
            The fleet list and API still work. To show the map, your server needs a valid{" "}
            <code>GOOGLE_MAPS_API_KEY</code> (passed through to this app).
          </p>
        </div>
      </section>
    );
  }

  return (
    <section className="map-card" aria-label="West Africa corridor map">
      <div className="map-chrome">
        <div className="map-legend">
          <span className="map-legend-item">
            <i className="legend-swatch live" />
            Live
          </span>
          <span className="map-legend-item">
            <i className="legend-swatch estimated" />
            Estimated
          </span>
          <span className="map-legend-item">
            <i className="legend-swatch anomaly" />
            Anomaly
          </span>
          <span className="map-legend-item">
            <i className="legend-swatch live" />
            Trails
          </span>
        </div>
        <div className="map-compass" aria-hidden="true">
          <span>N</span>
          <small>North</small>
        </div>
      </div>
      {apiError ? <div className="map-status error">{apiError}</div> : null}
      {!apiError && !tilesLoaded ? <div className="map-status">Loading map…</div> : null}
      <div className="map-surface">
        <APIProvider
          apiKey={apiKey}
          onError={(error) => setApiError(error instanceof Error ? error.message : "Google Maps failed to load")}
          onLoad={() => {
            setApiError("");
          }}
          region="NG"
        >
          <Map
            backgroundColor="#d4e4f0"
            clickableIcons={false}
            defaultCenter={DEFAULT_CENTER}
            defaultZoom={5}
            disableDefaultUI={true}
            fullscreenControl={true}
            gestureHandling="greedy"
            mapTypeId="roadmap"
            minZoom={2}
            onClick={closeHover}
            onTilesLoaded={() => setTilesLoaded(true)}
            styles={STONE_ICE_MAP_STYLES}
            style={{ width: "100%", height: "100%" }}
            zoomControl={true}
          >
            <MapCameraController vessel={selectedVessel} />
            {vesselsWithTrack.map((vessel) => (
              <VesselTrack
                key={`${vessel.id}:track`}
                vessel={vessel}
                visible={true}
                highlighted={vessel.id === selectedVessel?.id}
              />
            ))}
            {mappableVessels.map((vessel) => (
              <Marker
                key={vessel.id}
                icon={`data:image/svg+xml;charset=UTF-8,${markerSvg(vessel, vessel.id === selectedId)}`}
                onClick={() => {
                  closeHover();
                  onSelect(vessel.id);
                }}
                onMouseOut={() => scheduleHoverClose(vessel.id)}
                onMouseOver={() => openHover(vessel.id)}
                position={markerPosition(vessel)}
                ref={(marker) => {
                  if (marker) {
                    markerRefs.current.set(vessel.id, marker);
                  } else {
                    markerRefs.current.delete(vessel.id);
                  }
                }}
                title={`${vessel.schedule_vessel_name} — ${vessel.location_mode} position. Click to select.`}
              />
            ))}
            {hoveredVessel && hoveredMarker ? (
              <InfoWindow anchor={hoveredMarker} onClose={closeHover} pixelOffset={[0, -24]}>
                <HoverCard
                  vessel={hoveredVessel}
                  onPointerEnter={cancelHoverClose}
                  onPointerLeave={() => scheduleHoverClose(hoveredVessel.id)}
                />
              </InfoWindow>
            ) : null}
          </Map>
        </APIProvider>
      </div>
    </section>
  );
}
