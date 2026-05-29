import { useEffect, useMemo, useState } from "react";

import ChatToggle from "./components/ChatToggle";
import FilterBar from "./components/FilterBar";
import MapView from "./components/MapView";
import StatusBar from "./components/StatusBar";
import VesselDetail from "./components/VesselDetail";
import VesselPanel from "./components/VesselPanel";
import { useLiveMap } from "./hooks/useLiveMap";

const DEFAULT_FILTERS = {
  carrier: "all",
  showLive: true,
  showEstimated: true,
  showUnmapped: true,
  anomaliesOnly: false,
  search: "",
};

function vesselMatchesFilters(vessel, filters) {
  const needle = filters.search.trim().toLowerCase();
  if (filters.carrier !== "all" && vessel.carrier_source !== filters.carrier) {
    return false;
  }
  if (needle) {
    const haystack = [
      vessel.schedule_vessel_name,
      vessel.ais_vessel_name,
      vessel.carrier,
      vessel.schedule_destination_text,
      vessel.nearest_port?.name,
    ]
      .filter(Boolean)
      .join(" ")
      .toLowerCase();
    if (!haystack.includes(needle)) {
      return false;
    }
  }
  if (!filters.showLive && vessel.location_mode === "live") {
    return false;
  }
  if (!filters.showEstimated && vessel.location_mode === "estimated") {
    return false;
  }
  if (!filters.showUnmapped && vessel.location_mode === "unmapped") {
    return false;
  }
  if (filters.anomaliesOnly && (!vessel.anomalies || vessel.anomalies.length === 0)) {
    return false;
  }
  return true;
}

export default function App() {
  const { config, error, loading, reload, snapshot } = useLiveMap();
  const [filters, setFilters] = useState(DEFAULT_FILTERS);
  const [selectedId, setSelectedId] = useState(null);
  const [chatOpen, setChatOpen] = useState(false);

  const vessels = snapshot?.vessels ?? [];
  const carriers = useMemo(
    () => Array.from(new Set(vessels.map((vessel) => vessel.carrier_source))).sort(),
    [vessels],
  );
  const filteredVessels = useMemo(
    () => vessels.filter((vessel) => vesselMatchesFilters(vessel, filters)),
    [filters, vessels],
  );
  const selectedVessel =
    filteredVessels.find((vessel) => vessel.id === selectedId) ??
    vessels.find((vessel) => vessel.id === selectedId) ??
    filteredVessels[0] ??
    vessels[0] ??
    null;

  useEffect(() => {
    if (selectedVessel && selectedVessel.id !== selectedId) {
      setSelectedId(selectedVessel.id);
    }
    if (!selectedVessel) {
      setSelectedId(null);
    }
  }, [selectedId, selectedVessel]);

  return (
    <div className="app-shell">
      <div className="grid-overlay" />
      <header className="hero">
        <div>
          <p className="eyebrow">Ocean OSINT</p>
          <h1 id="page-title">West Africa corridor — live fleet map</h1>
          <p className="hero-context">
            You are here: <strong>Home</strong> · live tracking. The map and the list show the same fleet — click a
            marker or a row to open details.
          </p>
          <p className="hero-copy">
            Grimaldi and Sallaum schedules combined with AIS positions and ports. Markers show live fixes,
            estimates when there is no recent AIS, and flags when something looks off.
          </p>
        </div>
        <StatusBar snapshot={snapshot} loading={loading} error={error} onRefresh={reload} />
      </header>

      <FilterBar carriers={carriers} filters={filters} onChange={setFilters} />

      <main className="layout" aria-labelledby="page-title">
        <section className="map-column" aria-label="Interactive map — vessel positions">
          <MapView
            apiKey={config.googleMapsApiKey}
            onSelect={setSelectedId}
            selectedId={selectedVessel?.id ?? null}
            vessels={filteredVessels}
          />
        </section>

        <aside className="sidebar" aria-label="Fleet list and vessel details">
          <VesselPanel
            selectedId={selectedVessel?.id ?? null}
            onSelect={setSelectedId}
            vessels={filteredVessels}
          />
          <VesselDetail config={config} vessel={selectedVessel} />
        </aside>
      </main>

      <ChatToggle open={chatOpen} onToggle={() => setChatOpen((value) => !value)} />
    </div>
  );
}
