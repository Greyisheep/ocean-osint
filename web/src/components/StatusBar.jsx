function stat(label, value) {
  return (
    <div className="status-pill" key={label}>
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

export default function StatusBar({ snapshot, loading, error, onRefresh }) {
  const coverage = snapshot?.coverage;
  const watcherStatus = Object.entries(snapshot?.watcher_status ?? {});
  const autoRefresh = snapshot?.auto_refresh;
  const latestWatcherUpdate = watcherStatus
    .map(([, item]) => item?.updated_at)
    .filter(Boolean)
    .sort()
    .at(-1);

  return (
    <section className="status-card panel" aria-label="Snapshot status and data sources">
      <div className="panel-header status-header">
        <div>
          <p className="eyebrow">Last update</p>
          <h2>Fleet snapshot</h2>
        </div>
        <div className="status-actions">
          <button onClick={onRefresh} type="button">
            Reload data
          </button>
          <span className={`health-dot ${loading ? "loading" : error ? "error" : "ok"}`} />
        </div>
      </div>

      {error ? <p className="error-text">{error}</p> : null}

      <div className="status-grid">
        {stat("Total vessels", coverage?.total_vessels ?? "--")}
        {stat("Live AIS", coverage?.live ?? "--")}
        {stat("Estimated only", coverage?.estimated ?? "--")}
        {stat("No coordinates", coverage?.unmapped ?? "--")}
      </div>

      <p className="generated-at">
        Snapshot time:{" "}
        {snapshot?.generated_at ? new Date(snapshot.generated_at).toLocaleString() : "Waiting for first load…"}
      </p>
      {autoRefresh?.requested ? (
        <p className="generated-at">
          Auto refresh:{" "}
          {autoRefresh.refreshed_sources?.length
            ? `updated ${autoRefresh.refreshed_sources.join(", ")}`
            : autoRefresh.busy
              ? "another refresh is already running"
              : "snapshot already fresh"}
        </p>
      ) : null}

      <div className="watcher-card">
        <div className="watcher-header">
          <span className="eyebrow">Schedule ↔ AIS match</span>
          <strong>{latestWatcherUpdate ? new Date(latestWatcherUpdate).toLocaleString() : "Waiting"}</strong>
        </div>
        <div className="watcher-grid">
          {watcherStatus.length ? (
            watcherStatus.map(([source, item]) => (
              <div className="watcher-pill" key={source}>
                <span>{source.toUpperCase()}</span>
                <strong>
                  {item.matched_live_positions}/{item.total_scheduled_vessels} live
                </strong>
                <small>
                  Round {item.round_number}
                  {item.capture_errors?.length ? ` • ${item.capture_errors.length} errors` : ""}
                </small>
              </div>
            ))
          ) : (
            <p className="generated-at">No matching runs yet — data may still be loading.</p>
          )}
        </div>
      </div>
    </section>
  );
}
