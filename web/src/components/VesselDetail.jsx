function formatEta(entry) {
  if (!entry?.eta) {
    return "Unknown";
  }
  return new Date(entry.eta).toLocaleString();
}

function formatNumber(value, suffix = "") {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return "--";
  }
  return `${value}${suffix}`;
}

function formatCoordinates(position) {
  if (!position) {
    return "--";
  }
  return `${position.latitude.toFixed(3)}, ${position.longitude.toFixed(3)}`;
}

export default function VesselDetail({ config, vessel }) {
  if (!vessel) {
    return (
      <section className="panel vessel-detail" aria-label="Vessel details — empty">
        <h2>Vessel details</h2>
        <p>
          Choose a vessel from the fleet list (next to the map) or click a ship on the map. Speed, route, and schedule
          details will show here.
        </p>
      </section>
    );
  }

  return (
    <section className="panel vessel-detail" aria-label={`Details for ${vessel.schedule_vessel_name}`}>
      <div className="panel-header detail-header">
        <div>
          <p className="eyebrow">{vessel.carrier}</p>
          <h2>{vessel.schedule_vessel_name}</h2>
        </div>
        <div className="detail-header-meta">
          <span className={`badge ${vessel.location_mode}`}>{vessel.location_mode}</span>
          <span className="detail-mono detail-header-code">{vessel.vessel_imo ?? "IMO pending"}</span>
        </div>
      </div>

      <div className="detail-grid">
        <div>
          <span>Speed</span>
          <strong>{formatNumber(vessel.speed_knots, " kn")}</strong>
        </div>
        <div>
          <span>Heading</span>
          <strong>{formatNumber(vessel.heading_degrees, "°")}</strong>
        </div>
        <div>
          <span>Position age</span>
          <strong>{formatNumber(vessel.position_freshness_hours, " h")}</strong>
        </div>
        <div>
          <span>Nearest Port</span>
          <strong>{vessel.nearest_port?.name ?? "--"}</strong>
        </div>
      </div>

      <div className="detail-block detail-stack">
        <div className="detail-row">
          <span>IMO / MMSI</span>
          <strong className="detail-mono">
            {vessel.vessel_imo ?? "--"} / {vessel.vessel_mmsi ?? "--"}
          </strong>
        </div>
        <div className="detail-row">
          <span>Call sign / Flag</span>
          <strong className="detail-mono">
            {vessel.callsign ?? "--"} / {vessel.flag ?? "--"}
          </strong>
        </div>
        <div className="detail-row">
          <span>Position source</span>
          <strong>{vessel.ais_source ?? vessel.location_mode ?? "--"}</strong>
        </div>
        <div className="detail-row">
          <span>Observed at</span>
          <strong>{vessel.position_observed_at ? new Date(vessel.position_observed_at).toLocaleString() : "--"}</strong>
        </div>
        <div className="detail-row">
          <span>Scheduled destination</span>
          <strong>{vessel.schedule_destination_text ?? "--"}</strong>
        </div>
        <div className="detail-row">
          <span>Position</span>
          <strong className="detail-mono">{formatCoordinates(vessel.position)}</strong>
        </div>
        <div className="detail-row">
          <span>Last port context</span>
          <strong>{vessel.last_known_port?.name ?? "Unknown"}</strong>
        </div>
        <div className="detail-row">
          <span>Distance from last port</span>
          <strong>{formatNumber(vessel.distance_from_last_known_port_nm, " nm")}</strong>
        </div>
        <div className="detail-row">
          <span>ETA to Lagos</span>
          <strong>{formatEta(vessel.eta_to_lagos)}</strong>
        </div>
        <div className="detail-row">
          <span>ETA source</span>
          <span className={`provenance ${vessel.eta_to_lagos?.provenance ?? "unknown"}`}>
            {vessel.eta_to_lagos?.provenance ?? "unknown"}
          </span>
        </div>
        <div className="detail-row">
          <span>Map in browser</span>
          <strong>{config.googleMapsApiKey ? "Ready" : "Not configured — contact admin"}</strong>
        </div>
      </div>

      <div className="detail-block">
        <h3>Flags</h3>
        {vessel.anomalies?.length ? (
          <ul className="detail-list">
            {vessel.anomalies.map((anomaly) => (
              <li key={anomaly.code}>{anomaly.label}</li>
            ))}
          </ul>
        ) : (
          <p>No flags for this vessel.</p>
        )}
      </div>

      <div className="detail-block">
        <h3>Track History</h3>
        {vessel.full_track?.length > 0 ? (
          <p>
            {vessel.full_track.length} position{vessel.full_track.length !== 1 ? "s" : ""} recorded
            {vessel.full_track.length > 1 && (
              <>
                {" "}from{" "}
                <span className="detail-mono">
                  {new Date(vessel.full_track[0].ts).toLocaleString()}
                </span>{" "}
                to{" "}
                <span className="detail-mono">
                  {new Date(vessel.full_track[vessel.full_track.length - 1].ts).toLocaleString()}
                </span>
              </>
            )}
          </p>
        ) : (
          <p>No track history available. Positions will appear as AIS data is collected.</p>
        )}
      </div>

      <div className="detail-block">
        <h3>Port Itinerary</h3>
        <div className="itinerary-table">
          <div className="itinerary-row itinerary-head">
            <span>Port</span>
            <span>ETA</span>
            <span>Source</span>
          </div>
          {(vessel.port_itinerary ?? []).map((entry) => (
            <div className="itinerary-row" key={`${entry.port}-${entry.kind}`}>
              <span>{entry.port}</span>
              <span>{formatEta(entry)}</span>
              <span className={`provenance ${entry.provenance}`}>{entry.provenance}</span>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
