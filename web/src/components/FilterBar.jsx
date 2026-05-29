export default function FilterBar({ carriers, filters, onChange }) {
  return (
    <section className="filter-bar panel" aria-label="Filter which vessels appear on the map and in the list">
      <label className="field">
        <span className="field-label">Carrier</span>
        <select value={filters.carrier} onChange={(event) => onChange({ ...filters, carrier: event.target.value })}>
          <option value="all">All carriers</option>
          {carriers.map((carrier) => (
            <option key={carrier} value={carrier}>
              {carrier.toUpperCase()}
            </option>
          ))}
        </select>
      </label>

      <label className="field search-field">
        <span className="field-label">Search fleet</span>
        <input
          onChange={(event) => onChange({ ...filters, search: event.target.value })}
          placeholder="Vessel name, port, or destination"
          value={filters.search}
        />
      </label>

      <div className="toggle-cluster" aria-label="Show or hide vessel types">
        <label className="toggle-chip">
          <input
            checked={filters.showLive}
            onChange={(event) => onChange({ ...filters, showLive: event.target.checked })}
            type="checkbox"
          />
          <span>Live</span>
        </label>

        <label className="toggle-chip">
          <input
            checked={filters.showEstimated}
            onChange={(event) => onChange({ ...filters, showEstimated: event.target.checked })}
            type="checkbox"
          />
          <span>Estimated</span>
        </label>

        <label className="toggle-chip">
          <input
            checked={filters.showUnmapped}
            onChange={(event) => onChange({ ...filters, showUnmapped: event.target.checked })}
            type="checkbox"
          />
          <span>No coordinates</span>
        </label>

        <label className="toggle-chip">
          <input
            checked={filters.anomaliesOnly}
            onChange={(event) => onChange({ ...filters, anomaliesOnly: event.target.checked })}
            type="checkbox"
          />
          <span>Flagged only</span>
        </label>
      </div>
    </section>
  );
}
