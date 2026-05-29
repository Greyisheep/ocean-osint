import { useCallback, useEffect, useMemo, useState } from "react";

export function useLiveMap() {
  const [snapshot, setSnapshot] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [configState, setConfigState] = useState({
    googleMapsApiKey: "",
    pollIntervalMs: 30000,
    defaultAisLookbackHours: 72,
    refreshIfStale: true,
  });

  const config = useMemo(() => configState, [configState]);

  const reload = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const params = new URLSearchParams({
        ais_lookback_hours: String(config.defaultAisLookbackHours),
        refresh_if_stale: String(config.refreshIfStale),
      });
      const response = await fetch(`/live/map?${params.toString()}`);
      if (!response.ok) {
        throw new Error(`Live map request failed with ${response.status}`);
      }
      const payload = await response.json();
      setSnapshot(payload);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load live map payload");
    } finally {
      setLoading(false);
    }
  }, [config.defaultAisLookbackHours]);

  useEffect(() => {
    let isMounted = true;
    fetch("/frontend-config")
      .then((response) => {
        if (!response.ok) {
          throw new Error(`Frontend config request failed with ${response.status}`);
        }
        return response.json();
      })
      .then((payload) => {
        if (isMounted) {
          setConfigState({
            googleMapsApiKey: payload.googleMapsApiKey ?? "",
            pollIntervalMs: payload.pollIntervalMs ?? 30000,
            defaultAisLookbackHours: payload.defaultAisLookbackHours ?? 72,
            refreshIfStale: payload.refreshIfStale ?? true,
          });
        }
      })
      .catch(() => {
        if (isMounted) {
          setConfigState((current) => current);
        }
      });
    return () => {
      isMounted = false;
    };
  }, []);

  useEffect(() => {
    let isMounted = true;
    const guardedReload = async () => {
      if (!isMounted) {
        return;
      }
      await reload();
    };
    guardedReload();
    const timer = window.setInterval(guardedReload, config.pollIntervalMs);
    return () => {
      isMounted = false;
      window.clearInterval(timer);
    };
  }, [config.pollIntervalMs, reload]);

  return { config, error, loading, reload, snapshot };
}
