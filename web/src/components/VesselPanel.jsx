function badgeClass(vessel) {
  if (vessel.location_mode === "live") {
    return "badge live";
  }
  if (vessel.location_mode === "estimated") {
    return "badge estimated";
  }
  return "badge unmapped";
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

function routeLabel(vessel) {
  return vessel.schedule_destination_text ?? vessel.nearest_port?.name ?? "Destination pending";
}

export default function VesselPanel({ onSelect, selectedId, vessels }) {
  return (
    <section className="panel vessel-list" aria-label="Fleet list">
      <div className="panel-header">
        <h2>Tracked vessels</h2>
        <span>
          {vessels.length} {vessels.length === 1 ? "vessel" : "vessels"} match filters
        </span>
      </div>

      <div className="vessel-scroll">
        {vessels.map((vessel) => (
          <button
            className={`vessel-row ${vessel.id === selectedId ? "active" : ""}`}
            key={vessel.id}
            onClick={() => onSelect(vessel.id)}
            type="button"
          >
            <div>
              <p className="vessel-row-kicker">{vessel.carrier}</p>
              <strong>{vessel.schedule_vessel_name}</strong>
              <p>{routeLabel(vessel)}</p>
            </div>
            <div className="vessel-row-meta">
              <span className={badgeClass(vessel)}>{vessel.location_mode}</span>
              <span className="vessel-row-freshness">{freshnessLabel(vessel.position_freshness_hours)}</span>
              {vessel.anomalies?.length ? <span className="alert-count">{vessel.anomalies.length}</span> : null}
            </div>
          </button>
        ))}
      </div>
    </section>
  );
}
